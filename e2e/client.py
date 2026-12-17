#!/usr/bin/env python3
"""Upload and download through Kurigram against fake_server.py; print the timings as JSON.

    python -I client.py --port P --control-port C --auth-key HEX --crypto MODULE|null
                        [--size BYTES] [--seed N] [--transports abridged,obfuscated]
                        [--repeats N]

The client uses Kurigram's own save_file() and get_file(). The file is the pattern file
of pattern.py, built from a 32 MiB pool in memory, so a 4000 MiB transfer needs no disk
and no 4000 MiB buffer. It can only connect to 127.0.0.1: any other address raises an
error before a socket is opened, so it never reaches Telegram's servers. It does not
log in: the session holds the made-up auth key the fake server was started with. It
tells Kurigram the account is Premium, which lifts Kurigram's own 2000 MiB upload limit
to 4000 MiB; nothing else depends on it.

For each connection type it first checks correctness, untimed: a small and a big file
of random bytes are uploaded, downloaded back and compared. In the timed transfers the
server compares every upload part with the pattern as it arrives, and the client every
download chunk; an upload counts only if the server then confirms it holds every part.
The time at which each 20% of the file has passed is recorded, to show whether the
speed holds over a long session. --crypto null swaps the ciphers for a copy, to measure
everything but the encryption (the server must run with --crypto null too).
"""

import argparse
import asyncio
import base64
import hashlib
import importlib.metadata
import io
import json
import logging
import math
import os
import platform
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # for pattern.py under -I

import pattern
import pyrogram
from pyrogram import Client, types
from pyrogram.connection import Connection
from pyrogram.connection.transport import TCPAbridged, TCPAbridgedO
from pyrogram.crypto import aes
from pyrogram.file_id import FileId, FileType

HOST = "127.0.0.1"
DC_ID = 2
CHUNK = pattern.CHUNK  # Kurigram's download chunk size
SEGMENTS = 5           # the transfer is timed in fifths
TRANSPORTS = {"abridged": TCPAbridged, "obfuscated": TCPAbridgedO}

problems = []


class ProblemLog(logging.Handler):
    """Collects Kurigram log records that mean the transfer did not run cleanly."""

    SIGNS = ("Restarting session", "Discarding packet", "Retrying", "Unable to connect",
             "Connection failed", "timed out", "Timed out")

    def emit(self, record):
        text = record.getMessage()
        if record.levelno >= logging.WARNING or any(s in text for s in self.SIGNS):
            problems.append("%s %s: %s" % (record.levelname, record.name, text))


def lock_to_loopback():
    """Refuse any connection that is not to this machine."""
    original = Connection.__init__

    def guarded(self, *args, **kwargs):
        address = kwargs.get("server_address", args[1] if len(args) > 1 else None)
        if address != HOST:
            raise RuntimeError("benchmark client refused to connect to %r: only %s is allowed"
                               % (address, HOST))
        original(self, *args, **kwargs)

    Connection.__init__ = guarded


def use_null_crypto():
    aes.ige256_encrypt = lambda data, key, iv: bytes(data)
    aes.ige256_decrypt = lambda data, key, iv: bytes(data)
    aes.ctr256_encrypt = lambda data, key, iv, state=None: bytes(data)
    aes.ctr256_decrypt = lambda data, key, iv, state=None: bytes(data)


def session_string(auth_key):
    # Kurigram's format: dc_id, api_id, test_mode, auth_key, user_id, is_bot
    packed = struct.pack(">BI?256sQ?", DC_ID, 1, False, auth_key, 1, False)
    return base64.urlsafe_b64encode(packed).decode().rstrip("=")


class BenchClient(Client):
    def __init__(self, port, **kwargs):
        super().__init__(**kwargs)
        self.bench_port = port

    async def load_session(self):
        # The session string implies Telegram's address for DC 2: point it here instead.
        await super().load_session()
        await self.storage.server_address(HOST)
        await self.storage.port(self.bench_port)


class Control:
    def __init__(self, port):
        self.port = port

    async def ask(self, command):
        reader, writer = await asyncio.open_connection(HOST, self.port)
        writer.write(command.encode() + b"\n")
        await writer.drain()
        answer = (await reader.readline()).decode().strip()
        writer.close()
        await writer.wait_closed()
        return answer

    async def cpu(self):
        return float(await self.ask("cpu"))


def file_location(location_id):
    return FileId(file_type=FileType.DOCUMENT, dc_id=DC_ID, media_id=location_id,
                  access_hash=0, file_reference=b"")


async def download(client, location_id, size):
    chunks = []
    async for chunk in client.get_file(file_location(location_id), file_size=size,
                                       limit=math.ceil(size / CHUNK)):
        chunks.append(chunk)
    return b"".join(chunks)


def segments(events, start, end, size):
    """[bytes, seconds] for each fifth of a transfer, from (time, bytes done) events."""
    marks = [(start, 0)]
    pending = iter(events)
    for k in range(1, SEGMENTS):
        target = size * k / SEGMENTS
        for when, done in pending:
            if done >= target:
                marks.append((when, done))
                break
    marks.append((end, size))
    return [[b1 - b0, t1 - t0] for (t0, b0), (t1, b1) in zip(marks, marks[1:])]


async def timed_upload(client, control, seed, size):
    """Upload the pattern file; the server checks every part."""
    events = []

    async def progress(current, total):
        events.append((time.perf_counter(), current))

    source = pattern.PatternFile(pattern.upload_pool(seed), pattern.PART, size)
    c0, s0, t0 = time.process_time(), await control.cpu(), time.perf_counter()
    uploaded = await client.save_file(source, progress=progress)
    t1, c1, s1 = time.perf_counter(), time.process_time(), await control.cpu()
    answer = await control.ask("check %d %d" % (uploaded.id, size))
    if answer != "ok":
        raise AssertionError("timed upload arrived incomplete or corrupted: " + answer)
    return {"seconds": t1 - t0, "client_cpu": c1 - c0, "server_cpu": s1 - s0,
            "segments": segments(events, t0, t1, size)}


async def timed_download(client, control, pool, size):
    """Download the pattern file of `size` bytes, checking every chunk as it arrives."""
    events = []
    done = 0
    c0, s0, t0 = time.process_time(), await control.cpu(), time.perf_counter()
    async for chunk in client.get_file(file_location(size), file_size=size,
                                       limit=math.ceil(size / CHUNK)):
        if chunk != pattern.expected(pool, CHUNK, done // CHUNK, size):
            raise AssertionError("timed download: chunk at offset %d arrived corrupted" % done)
        done += len(chunk)
        events.append((time.perf_counter(), done))
    t1, c1, s1 = time.perf_counter(), time.process_time(), await control.cpu()
    if done != size:
        raise AssertionError("timed download stopped after %d of %d bytes" % (done, size))
    return {"seconds": t1 - t0, "client_cpu": c1 - c0, "server_cpu": s1 - s0,
            "segments": segments(events, t0, t1, size)}


async def round_trip(client, control, size):
    """Upload random bytes, check the server got them, download them back and compare."""
    data = os.urandom(size)
    uploaded = await client.save_file(io.BytesIO(data))
    expected = "%s %d" % (hashlib.sha256(data).hexdigest(), size)
    if await control.ask("digest %d" % uploaded.id) != expected:
        raise AssertionError("upload of %d bytes arrived corrupted" % size)
    if await download(client, uploaded.id, size) != data:
        raise AssertionError("download of %d bytes arrived corrupted" % size)


async def run_transport(args, transport, auth_key, control, download_pool):
    client = BenchClient(args.port, name="bench-" + transport, session_string=session_string(auth_key),
                         in_memory=True, protocol_factory=TRANSPORTS[transport])
    await client.connect()
    # connect() does not log in, so there is no account: say it is a Premium one, the
    # only way to make Kurigram accept uploads over 2000 MiB.
    client.me = types.User(id=1, is_premium=True)
    try:
        # Correctness, untimed: the small-file path (saveFilePart) and the big-file
        # path (saveBigFilePart, 4 workers) with a partial last part.
        await round_trip(client, control, 1024 * 1024 + 7)
        await round_trip(client, control, 12 * 1024 * 1024 + 4099)

        out = {"upload": [], "download": []}
        for _ in range(args.repeats):
            out["upload"].append(await timed_upload(client, control, args.seed, args.size))
            out["download"].append(await timed_download(client, control, download_pool, args.size))
        return out
    finally:
        for session in list(client.media_sessions.values()):
            await session.stop()
        await client.disconnect()


async def main():
    ap = argparse.ArgumentParser(description="Kurigram upload/download against fake_server.py.")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--control-port", type=int, required=True)
    ap.add_argument("--auth-key", required=True)
    ap.add_argument("--crypto", required=True, help="the module Kurigram must use, or null")
    ap.add_argument("--size", type=int, default=4000 * 1024 * 1024)
    ap.add_argument("--seed", type=int, default=1, help="seed of the pattern file (pattern.py)")
    ap.add_argument("--transports", default="abridged,obfuscated")
    ap.add_argument("--repeats", type=int, default=1)
    args = ap.parse_args()

    log = logging.getLogger("pyrogram")
    log.setLevel(logging.INFO)
    log.addHandler(ProblemLog())
    log.propagate = False

    lock_to_loopback()
    backend = getattr(aes, "_crypto_backend", None)
    backend_name = backend.__name__.lower() if backend else "pyaes"
    if args.crypto == "null":
        use_null_crypto()
    elif backend_name != args.crypto:
        raise SystemExit("Kurigram uses %s, expected %s" % (backend_name, args.crypto))

    auth_key = bytes.fromhex(args.auth_key)
    control = Control(args.control_port)
    download_pool = pattern.download_pool(args.seed)

    results = {}
    for transport in args.transports.split(","):
        results[transport] = await run_transport(args, transport, auth_key, control, download_pool)

    stats = json.loads(await control.ask("stats"))
    if stats["error_count"]:
        problems.append("fake server errors: %s" % stats["errors"])

    try:
        backend_version = importlib.metadata.version(backend_name)
    except importlib.metadata.PackageNotFoundError:
        backend_version = None
    json.dump({
        "crypto": args.crypto,
        "backend": backend_name,
        "backend_version": backend_version,
        "kurigram": pyrogram.__version__,
        "python": platform.python_version(),
        "size": args.size,
        "results": results,
        "problems": problems,
    }, sys.stdout)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
