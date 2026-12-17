#!/usr/bin/env python3
"""Upload and download through Kurigram against fake_server.py; print the timings as JSON.

    python -I client.py --port P --control-port C --auth-key HEX --crypto MODULE|null
                        [--size BYTES] [--blob-seed N] [--transports abridged,obfuscated]
                        [--repeats N]

The client uses Kurigram's own save_file() and get_file(), with the data in memory so
the disk plays no part. It can only connect to 127.0.0.1: any other address raises an
error before a socket is opened, so it never reaches Telegram's servers. It does not
log in: the session holds the made-up auth key the fake server was started with.

For each connection type it first checks correctness, untimed: a small and a big
upload are downloaded back and compared. Every timed upload is then checked against
the server's digest, and every timed download against the expected bytes, after the
clock has stopped. --crypto null swaps the ciphers for a copy, to measure everything
but the encryption (the server must run with --crypto null too).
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
import random
import struct
import sys
import time

import pyrogram
from pyrogram import Client
from pyrogram.connection import Connection
from pyrogram.connection.transport import TCPAbridged, TCPAbridgedO
from pyrogram.crypto import aes
from pyrogram.file_id import FileId, FileType

HOST = "127.0.0.1"
DC_ID = 2
CHUNK = 1024 * 1024  # Kurigram's download chunk size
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


async def download(client, location_id, size):
    file_id = FileId(file_type=FileType.DOCUMENT, dc_id=DC_ID, media_id=location_id,
                     access_hash=0, file_reference=b"")
    chunks = []
    async for chunk in client.get_file(file_id, file_size=size, limit=math.ceil(size / CHUNK)):
        chunks.append(chunk)
    return b"".join(chunks)


async def round_trip(client, control, size):
    """Upload random bytes, check the server got them, download them back and compare."""
    data = os.urandom(size)
    uploaded = await client.save_file(io.BytesIO(data))
    expected = "%s %d" % (hashlib.sha256(data).hexdigest(), size)
    if await control.ask("digest %d" % uploaded.id) != expected:
        raise AssertionError("upload of %d bytes arrived corrupted" % size)
    if await download(client, uploaded.id, size) != data:
        raise AssertionError("download of %d bytes arrived corrupted" % size)


async def measure(control, action):
    c0, s0, t0 = time.process_time(), await control.cpu(), time.perf_counter()
    result = await action()
    t1, c1, s1 = time.perf_counter(), time.process_time(), await control.cpu()
    return result, {"seconds": t1 - t0, "client_cpu": c1 - c0, "server_cpu": s1 - s0}


async def run_transport(args, transport, auth_key, control, upload_data, upload_digest, blob_digest):
    client = BenchClient(args.port, name="bench-" + transport, session_string=session_string(auth_key),
                         in_memory=True, protocol_factory=TRANSPORTS[transport])
    await client.connect()
    try:
        # Correctness, untimed: the small-file path (saveFilePart) and the big-file
        # path (saveBigFilePart, 4 workers) with a partial last part.
        await round_trip(client, control, 1024 * 1024 + 7)
        await round_trip(client, control, 12 * 1024 * 1024 + 4099)

        out = {"upload": [], "download": []}
        for _ in range(args.repeats):
            uploaded, sample = await measure(control, lambda: client.save_file(io.BytesIO(upload_data)))
            if await control.ask("digest %d" % uploaded.id) != upload_digest:
                raise AssertionError("timed upload arrived corrupted")
            out["upload"].append(sample)

            data, sample = await measure(control, lambda: download(client, args.size, args.size))
            if hashlib.sha256(data).hexdigest() != blob_digest:
                raise AssertionError("timed download arrived corrupted")
            out["download"].append(sample)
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
    ap.add_argument("--size", type=int, default=100 * 1024 * 1024)
    ap.add_argument("--blob-seed", type=int, default=1)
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
    upload_data = os.urandom(args.size)
    upload_digest = "%s %d" % (hashlib.sha256(upload_data).hexdigest(), args.size)
    blob_digest = hashlib.sha256(random.Random(args.blob_seed).randbytes(args.size)).hexdigest()

    results = {}
    for transport in args.transports.split(","):
        results[transport] = await run_transport(args, transport, auth_key, control,
                                                 upload_data, upload_digest, blob_digest)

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
