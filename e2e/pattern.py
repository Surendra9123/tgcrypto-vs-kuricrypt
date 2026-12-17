"""Test data that both sides can build and check without holding a whole file.

A file of any size is made of blocks taken in turn from a pool of 64 random blocks:
block i of the file is pool[i % 64]. Client and server build the same pool from a seed,
so either side can compare every upload part or download chunk byte for byte as it
arrives (one memcmp, no copy), and memory use stays the same whatever the file size.
Upload parts are 512 KiB and download chunks 1 MiB, Kurigram's own sizes, so in the
normal case a part or chunk *is* a pool block.
"""

import io
import random

PART = 512 * 1024     # Kurigram's upload part size
CHUNK = 1024 * 1024   # Kurigram's download chunk size
POOL = 64


def _pool(seed, block):
    rng = random.Random(seed)
    return [rng.randbytes(block) for _ in range(POOL)]


def upload_pool(seed):
    return _pool(seed * 2 + 1, PART)


def download_pool(seed):
    return _pool(seed * 2 + 2, CHUNK)


def expected(pool, block, index, total):
    """Block `index` of a `total`-byte file: a pool block, cut short at the end of the file."""
    data = pool[index % POOL]
    rest = total - index * block
    return data if rest >= block else data[:max(rest, 0)]


def piece(pool, block, offset, length, total):
    """Bytes [offset, offset + length) of a `total`-byte file, for unaligned requests."""
    end = min(offset + length, total)
    out = []
    while offset < end:
        index, start = divmod(offset, block)
        take = min(block - start, end - offset)
        out.append(pool[index % POOL][start:start + take])
        offset += take
    return b"".join(out)


class PatternFile(io.RawIOBase):
    """A read-only file of `size` bytes made of pool blocks; reads of one whole aligned
    block return the pool block itself, without copying."""

    def __init__(self, pool, block, size, name="pattern.bin"):
        super().__init__()
        self.pool, self.block, self.size, self.name = pool, block, size, name
        self.pos = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=io.SEEK_SET):
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self.pos, io.SEEK_END: self.size}[whence]
        self.pos = max(0, base + offset)
        return self.pos

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        if n <= 0:
            return b""
        index, start = divmod(self.pos, self.block)
        if start == 0 and n == self.block:
            data = self.pool[index % POOL]
        else:
            data = piece(self.pool, self.block, self.pos, n, self.size)
        self.pos += n
        return data
