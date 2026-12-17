#!/usr/bin/env python3
"""A fake Telegram server: just enough MTProto 2.0 for Kurigram to upload and download files.

It listens on 127.0.0.1 only and never creates auth keys: the client and the server
share a made-up key given on the command line, so no login and no Telegram account is
involved. Messages are read and written with Kurigram's own TL classes, so the server
speaks exactly the layer of the installed Kurigram.

    python -I fake_server.py --crypto MODULE|null --auth-key HEX [--seed N]

MODULE is the AES library the server itself uses (tgcrypto or kuricrypt); `null` swaps
every cipher for a copy, to measure everything but the encryption.

Prints "READY <mtproto port> <control port>" once it is listening. The control port
takes one command per line and answers one line:

    cpu          CPU seconds this process has used so far
    check ID N   "ok" if upload ID was the N-byte pattern file, every part present and
                 byte-identical (see pattern.py); otherwise what is wrong
    digest ID    "<sha256> <size>" of uploaded random file ID, its parts joined in order
    stats        JSON: connections, requests by type, errors
    quit         stop the server

Supported: the abridged transport, plain and obfuscated (AES-256-CTR over the whole
stream); ping, ping_delay_disconnect, msgs_ack, msg_container, invokeWithLayer,
initConnection, invokeWithoutUpdates, help.getConfig, get_future_salts,
upload.saveFilePart, upload.saveBigFilePart and upload.getFile. Anything else is
answered with an RPC error and counted as an error.

Uploads of the pattern file (pattern.py) are compared part by part as they arrive and
only their part numbers are kept, so a 4 GB upload costs no memory. Any other upload
(the random files of the correctness checks) is stored and can be downloaded back.
A download of location id N serves the N-byte pattern file, unless N is the id of a
stored upload.
"""

import argparse
import asyncio
import hashlib
import importlib
import inspect
import json
import os
import random
import struct
import sys
import time
import traceback
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # for pattern.py under -I

import pattern
from pyrogram import raw
from pyrogram.raw.core import FutureSalt, FutureSalts, MsgContainer, TLObject

HOST = "127.0.0.1"
DC_ID = 2
OBFUSCATED_TAG = b"\xef\xef\xef\xef"

RPC_RESULT = struct.pack("<I", raw.types.RpcResult.ID)
BOOL_TRUE = struct.pack("<I", 0x997275B5)
UPLOAD_FILE_HEAD = struct.pack("<III", raw.types.upload.File.ID, raw.types.storage.FilePartial.ID, 0)
SAVE_FILE_PART = raw.functions.upload.SaveFilePart.ID
SAVE_BIG_FILE_PART = raw.functions.upload.SaveBigFilePart.ID
WRAPPERS = (
    raw.functions.InvokeWithLayer,
    raw.functions.InitConnection,
    raw.functions.InvokeWithoutUpdates,
)


class Crypto:
    """The server's AES-256 IGE and CTR, from the chosen library or the null stand-in."""

    def __init__(self, name):
        self.name = name
        if name == "null":
            self.ige_encrypt = self.ige_decrypt = lambda data, key, iv: bytes(data)
            self.ctr = lambda data, key, iv, state: bytes(data)
        else:
            lib = importlib.import_module(name)
            self.ige_encrypt = lib.ige256_encrypt
            self.ige_decrypt = lib.ige256_decrypt
            self.ctr = lib.ctr256_encrypt  # CTR encryption and decryption are the same operation


def tl_bytes(data):
    """TL encoding of a bytes field: (length prefix, data, padding)."""
    n = len(data)
    if n <= 253:
        return bytes([n]), data, bytes(-(n + 1) % 4)
    return b"\xfe" + n.to_bytes(3, "little"), data, bytes(-n % 4)


def read_tl_bytes(view, offset):
    n = view[offset]
    if n == 254:
        n = int.from_bytes(view[offset + 1:offset + 4], "little")
        start = offset + 4
    else:
        start = offset + 1
    return bytes(view[start:start + n])


def abridged_length(n):
    n //= 4
    return bytes([n]) if n <= 126 else b"\x7f" + n.to_bytes(3, "little")


def build_config(port):
    """help.getConfig answer that points every DC 2 connection back at this server."""
    now = int(time.time())
    known = {
        "date": now,
        "expires": now + 3600,
        "test_mode": False,
        "this_dc": DC_ID,
        "dc_options": [
            raw.types.DcOption(id=DC_ID, ip_address=HOST, port=port),
            raw.types.DcOption(id=DC_ID, ip_address=HOST, port=port, media_only=True),
        ],
        "dc_txt_domain_name": "localhost",
        "me_url_prefix": "https://t.me/",
        "webfile_dc_id": DC_ID,
    }
    kwargs = {}
    for name, param in inspect.signature(raw.types.Config.__init__).parameters.items():
        if name == "self" or param.default is not inspect.Parameter.empty:
            continue
        if name in known:
            kwargs[name] = known[name]
            continue
        kind = str(param.annotation)
        if "bool" in kind:
            kwargs[name] = False
        elif "str" in kind:
            kwargs[name] = ""
        elif "list" in kind or "List" in kind:
            kwargs[name] = []
        else:
            kwargs[name] = 1
    return raw.types.Config(**kwargs).write()


class Server:
    def __init__(self, crypto, auth_key, seed):
        self.crypto = crypto
        self.auth_key = auth_key
        self.auth_key_id = hashlib.sha1(auth_key).digest()[-8:]
        self.upload_pool = pattern.upload_pool(seed)
        self.download_pool = pattern.download_pool(seed)
        self.salt = os.urandom(8)
        self.config = b""
        self.uploads = OrderedDict()  # file_id -> {part number: bytes}, the last few random uploads
        self.pattern_uploads = OrderedDict()  # file_id -> [set of part numbers, bytes received]
        self.last_msg_id = 0
        self.connections = 0
        self.requests = Counter()
        self.errors = []
        self.stopped = asyncio.Event()

    def error(self, text):
        self.errors.append(text)
        print("fake_server: " + text, file=sys.stderr, flush=True)

    def next_msg_id(self):
        # Server messages: time-based, strictly increasing, msg_id % 4 == 1.
        msg_id = (int(time.time() * 2**32) & ~3) | 1
        if msg_id <= self.last_msg_id:
            msg_id = self.last_msg_id + 4
        self.last_msg_id = msg_id
        return msg_id

    def kdf(self, msg_key, x):
        # https://core.telegram.org/mtproto/description#defining-aes-key-and-initialization-vector
        a = hashlib.sha256(msg_key + self.auth_key[x:x + 36]).digest()
        b = hashlib.sha256(self.auth_key[x + 40:x + 76] + msg_key).digest()
        return a[:8] + b[8:24] + a[24:32], b[:8] + a[8:24] + b[24:32]

    def unpack(self, packet):
        """Decrypt a client message (x = 0) and check its msg_key. Runs in the crypto thread."""
        if packet[:8] != self.auth_key_id:
            raise ValueError("unknown auth_key_id")
        msg_key = packet[8:24]
        key, iv = self.kdf(msg_key, 0)
        plain = self.crypto.ige_decrypt(memoryview(packet)[24:], key, iv)
        check = hashlib.sha256(self.auth_key[88:120])
        check.update(plain)
        if check.digest()[8:24] != msg_key:
            raise ValueError("msg_key mismatch")
        return plain

    def pack(self, session_id, msg_id, seq_no, parts):
        """Encrypt a server message (x = 8) whose body is the concatenation of parts."""
        length = sum(len(p) for p in parts)
        data = b"".join([self.salt, session_id, struct.pack("<qii", msg_id, seq_no, length), *parts])
        padding = os.urandom(12 + (-(len(data) + 12) % 16))
        check = hashlib.sha256(self.auth_key[96:128])
        check.update(data)
        check.update(padding)
        msg_key = check.digest()[8:24]
        key, iv = self.kdf(msg_key, 8)
        return b"".join([self.auth_key_id, msg_key, self.crypto.ige_encrypt(data + padding, key, iv)])

    def receive_part(self, file_id, part, data):
        expected = self.upload_pool[part % pattern.POOL]
        if data == expected or (len(data) < pattern.PART and data == expected[:len(data)]):
            seen = self.pattern_uploads.get(file_id)
            if seen is None:
                seen = self.pattern_uploads[file_id] = [set(), 0]
                while len(self.pattern_uploads) > 4:
                    self.pattern_uploads.popitem(last=False)
            seen[0].add(part)
            seen[1] += len(data)
        else:
            self.store_part(file_id, part, data)

    def check_pattern(self, file_id, size):
        seen = self.pattern_uploads.get(file_id)
        if seen is None:
            return "no pattern parts received for this file"
        parts = -(-size // pattern.PART)
        if seen[0] != set(range(parts)):
            return "%d of %d parts are pattern parts" % (len(seen[0] & set(range(parts))), parts)
        if seen[1] != size:
            return "received %d bytes, expected %d" % (seen[1], size)
        return "ok"

    def store_part(self, file_id, part, data):
        parts = self.uploads.get(file_id)
        if parts is None:
            parts = self.uploads[file_id] = {}
            while len(self.uploads) > 3:
                self.uploads.popitem(last=False)
        parts[part] = data

    def uploaded(self, file_id):
        parts = self.uploads.get(file_id)
        if not parts or sorted(parts) != list(range(len(parts))):
            return None
        return b"".join(parts[i] for i in range(len(parts)))

    async def handle_control(self, reader, writer):
        loop = asyncio.get_running_loop()
        while True:
            line = await reader.readline()
            if not line:
                break
            cmd = line.decode().split()
            if not cmd:
                continue
            if cmd[0] == "cpu":
                answer = repr(time.process_time())
            elif cmd[0] == "check":
                answer = self.check_pattern(int(cmd[1]), int(cmd[2]))
            elif cmd[0] == "digest":
                data = await loop.run_in_executor(None, self.uploaded, int(cmd[1]))
                answer = "missing" if data is None else "%s %d" % (hashlib.sha256(data).hexdigest(), len(data))
            elif cmd[0] == "stats":
                answer = json.dumps({"connections": self.connections, "requests": self.requests,
                                     "error_count": len(self.errors), "errors": self.errors[:10]})
            elif cmd[0] == "quit":
                answer = "bye"
                self.stopped.set()
            else:
                answer = "unknown command"
            writer.write(answer.encode() + b"\n")
            await writer.drain()
        writer.close()

    async def handle_connection(self, reader, writer):
        self.connections += 1
        conn = Connection(self, reader, writer)
        try:
            await conn.run()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass  # the client closed the connection
        except Exception:
            self.error("connection failed:\n" + traceback.format_exc())
        finally:
            conn.close()


class Connection:
    """One client TCP connection, which carries one MTProto session."""

    def __init__(self, server, reader, writer):
        self.server = server
        self.crypto = server.crypto
        self.reader = reader
        self.writer = writer
        self.executor = ThreadPoolExecutor(1, thread_name_prefix="CryptoWorker")
        self.loop = asyncio.get_running_loop()
        self.ctr_in = self.ctr_out = None
        self.session_id = None
        self.content_messages = 0
        self.send_lock = asyncio.Lock()

    def close(self):
        self.writer.close()
        self.executor.shutdown(wait=False)

    def in_thread(self, fn, *args):
        return self.loop.run_in_executor(self.executor, fn, *args)

    async def run(self):
        first = await self.reader.readexactly(1)
        if first != b"\xef":
            # Obfuscated abridged: a 64-byte header, then AES-256-CTR over everything.
            # The keys mirror Kurigram's TCPAbridgedO.connect().
            nonce = first + await self.reader.readexactly(63)
            reverse = nonce[55:7:-1]
            self.ctr_in = (nonce[8:40], bytearray(nonce[40:56]), bytearray(1))
            self.ctr_out = (reverse[0:32], bytearray(reverse[32:48]), bytearray(1))
            if self.crypto.ctr(nonce, *self.ctr_in)[56:60] != OBFUSCATED_TAG:
                raise ValueError("not an obfuscated abridged connection")

        # Read the next packets while one is being handled, as Kurigram does. Whichever
        # task ends first (the client hung up, or a packet was bad) ends the connection.
        queue = asyncio.Queue(8)
        tasks = [asyncio.create_task(self.read_packets(queue)),
                 asyncio.create_task(self.handle_packets(queue))]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            task.result()

    async def read_packets(self, queue):
        while True:
            await queue.put(await self.read_packet())

    async def read_packet(self):
        head = await self.reader.readexactly(1)
        if self.ctr_in:
            head = self.crypto.ctr(head, *self.ctr_in)
        if head == b"\x7f":
            head = await self.reader.readexactly(3)
            if self.ctr_in:
                head = self.crypto.ctr(head, *self.ctr_in)
        data = await self.reader.readexactly(int.from_bytes(head, "little") * 4)
        if self.ctr_in:
            data = await self.in_thread(self.crypto.ctr, data, *self.ctr_in)
        return data

    async def handle_packets(self, queue):
        while True:
            packet = await queue.get()
            if len(packet) <= 4:
                continue  # transport-level error code or quick ack: nothing to answer
            plain = await self.in_thread(self.server.unpack, packet)
            session_id = plain[8:16]
            if self.session_id is None:
                self.session_id = session_id
            elif session_id != self.session_id:
                raise ValueError("session_id changed within one connection")
            msg_id, _seq_no, length = struct.unpack_from("<qii", plain, 16)
            if not 12 <= len(plain) - 32 - length <= 1024:
                raise ValueError("bad padding length")
            await self.handle_message(msg_id, memoryview(plain)[32:32 + length])

    async def handle_message(self, msg_id, body):
        constructor = struct.unpack_from("<I", body)[0]
        requests = self.server.requests

        if constructor == MsgContainer.ID:
            count = struct.unpack_from("<i", body, 4)[0]
            offset = 8
            for _ in range(count):
                inner_id, _seq, length = struct.unpack_from("<qii", body, offset)
                offset += 16
                await self.handle_message(inner_id, body[offset:offset + length])
                offset += length
            return

        # Hot paths, parsed by hand: an upload part is up to 512 KB.
        if constructor in (SAVE_FILE_PART, SAVE_BIG_FILE_PART):
            big = constructor == SAVE_BIG_FILE_PART
            requests["upload.saveBigFilePart" if big else "upload.saveFilePart"] += 1
            file_id, part = struct.unpack_from("<qi", body, 4)
            data = read_tl_bytes(body, 20 if big else 16)
            self.server.receive_part(file_id, part, data)
            await self.send(msg_id, [RPC_RESULT, struct.pack("<q", msg_id), BOOL_TRUE])
            return

        query = TLObject.read(BytesIO(bytes(body)))
        while isinstance(query, WRAPPERS):
            query = query.query
        name = type(query).__name__
        requests[name] += 1

        if isinstance(query, raw.types.MsgsAck):
            return
        if isinstance(query, (raw.functions.Ping, raw.functions.PingDelayDisconnect)):
            await self.send(msg_id, [raw.types.Pong(msg_id=msg_id, ping_id=query.ping_id).write()])
        elif isinstance(query, raw.functions.help.GetConfig):
            await self.send(msg_id, [RPC_RESULT, struct.pack("<q", msg_id), self.server.config])
        elif isinstance(query, raw.functions.GetFutureSalts):
            now = int(time.time())
            salts = [FutureSalt(valid_since=now - 60 + i * 1800, valid_until=now + (i + 1) * 1800,
                                salt=random.getrandbits(63)) for i in range(query.num)]
            await self.send(msg_id, [FutureSalts(req_msg_id=msg_id, now=now, salts=salts).write()])
        elif isinstance(query, raw.functions.upload.GetFile):
            await self.send(msg_id, [RPC_RESULT, struct.pack("<q", msg_id), *self.get_file(query)])
        else:
            self.server.error("unsupported request: %s" % name)
            error = raw.types.RpcError(error_code=400, error_message="FAKE_SERVER_UNSUPPORTED")
            await self.send(msg_id, [RPC_RESULT, struct.pack("<q", msg_id), error.write()])

    def get_file(self, query):
        """upload.File parts for a download.

        The location id selects the data: an uploaded random file's id serves that file
        back; any other id N serves the N-byte pattern file.
        """
        file_id, offset, limit = query.location.id, query.offset, query.limit
        data = self.server.uploaded(file_id)
        if data is not None:
            chunk = data[offset:offset + limit]
        elif file_id <= 0:
            raise ValueError("download of a file of %d bytes" % file_id)
        elif offset % pattern.CHUNK == 0 and limit == pattern.CHUNK:
            chunk = pattern.expected(self.server.download_pool, pattern.CHUNK, offset // pattern.CHUNK, file_id)
        else:
            chunk = pattern.piece(self.server.download_pool, pattern.CHUNK, offset, limit, file_id)
        return [UPLOAD_FILE_HEAD, *tl_bytes(chunk)]

    async def send(self, req_msg_id, parts):
        async with self.send_lock:
            msg_id = self.server.next_msg_id()
            seq_no = self.content_messages * 2 + 1  # every answer here is content-related
            self.content_messages += 1
            payload = await self.in_thread(self.server.pack, self.session_id, msg_id, seq_no, parts)
            frame = abridged_length(len(payload)) + payload
            if self.ctr_out:
                frame = await self.in_thread(self.crypto.ctr, frame, *self.ctr_out)
            self.writer.write(frame)
            await self.writer.drain()


async def main():
    ap = argparse.ArgumentParser(description="Fake Telegram server for upload/download benchmarks.")
    ap.add_argument("--crypto", required=True, help="tgcrypto, kuricrypt or null")
    ap.add_argument("--auth-key", required=True, help="the shared 256-byte auth key, in hex")
    ap.add_argument("--seed", type=int, default=1, help="seed of the pattern file (pattern.py)")
    args = ap.parse_args()

    auth_key = bytes.fromhex(args.auth_key)
    if len(auth_key) != 256:
        ap.error("--auth-key must be 256 bytes")
    server = Server(Crypto(args.crypto), auth_key, args.seed)

    mtproto = await asyncio.start_server(server.handle_connection, HOST, 0, limit=4 * 1024 * 1024)
    control = await asyncio.start_server(server.handle_control, HOST, 0)
    port = mtproto.sockets[0].getsockname()[1]
    server.config = build_config(port)
    print("READY %d %d" % (port, control.sockets[0].getsockname()[1]), flush=True)

    await server.stopped.wait()
    mtproto.close()
    control.close()


if __name__ == "__main__":
    asyncio.run(main())
