#!/usr/bin/env python3
"""Benchmark one tgcrypto-compatible module and print the result as JSON.

run.py starts this script once per library per round, each time with the
Python of that library's own virtualenv, so two versions of the same package
never share a process. Only the standard library is used.

    python -I worker.py MODULE [--sizes 64,1024,8388608] [--min-time 0.05] [--samples 5]

The module must expose the six-call tgcrypto API:
ige256_{en,de}crypt, ctr256_{en,de}crypt and cbc256_{en,de}crypt.
"""

import argparse
import gc
import hashlib
import importlib
import importlib.metadata
import itertools
import json
import os
import platform
import sys
import time

OPS = ["ige_encrypt", "ige_decrypt", "ctr_encrypt", "ctr_decrypt", "cbc_encrypt", "cbc_decrypt"]

# Fixed inputs for the known-answer check. run.py compares these digests
# across libraries: every library must produce byte-identical ciphertext.
KAT_KEY = bytes(range(32))
KAT_IV16 = bytes(range(16))
KAT_IV32 = bytes(range(32))
KAT_DATA = bytes((i * 7 + 3) % 256 for i in range(4096))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def check(mod):
    """Round-trip every mode and return ciphertext digests for the KAT inputs."""
    kat = {}

    ct = mod.ige256_encrypt(KAT_DATA, KAT_KEY, KAT_IV32)
    assert mod.ige256_decrypt(ct, KAT_KEY, KAT_IV32) == KAT_DATA, "IGE round trip failed"
    kat["ige"] = sha256(ct)

    ct = mod.cbc256_encrypt(KAT_DATA, KAT_KEY, bytearray(KAT_IV16))
    assert mod.cbc256_decrypt(ct, KAT_KEY, bytearray(KAT_IV16)) == KAT_DATA, "CBC round trip failed"
    kat["cbc"] = sha256(ct)

    ct = mod.ctr256_encrypt(KAT_DATA, KAT_KEY, bytearray(KAT_IV16), bytearray(1))
    assert mod.ctr256_decrypt(ct, KAT_KEY, bytearray(KAT_IV16), bytearray(1)) == KAT_DATA, "CTR round trip failed"
    kat["ctr"] = sha256(ct)

    # CTR used as a stream (odd-sized chunks, iv and state carried from call
    # to call) must give the same bytes as one call over the whole buffer.
    iv, state = bytearray(KAT_IV16), bytearray(1)
    stream = b"".join(
        mod.ctr256_encrypt(KAT_DATA[i:i + 100], KAT_KEY, iv, state)
        for i in range(0, len(KAT_DATA), 100)
    )
    assert stream == ct, "CTR in chunks differs from CTR in one call"

    return kat


def operations(mod, size):
    """Return {op: (function, args)} for one payload size.

    IVs and the CTR state are passed as bytearrays and reused from call to
    call. Both libraries update them in place (that is how CTR streaming
    works), so the loop never pays for copying them.
    """
    data = os.urandom(size)
    key = os.urandom(32)
    iv16 = os.urandom(16)
    iv32 = os.urandom(32)

    ige_ct = mod.ige256_encrypt(data, key, iv32)
    ctr_ct = mod.ctr256_encrypt(data, key, bytearray(iv16), bytearray(1))
    cbc_ct = mod.cbc256_encrypt(data, key, bytearray(iv16))

    return {
        "ige_encrypt": (mod.ige256_encrypt, (data, key, iv32)),
        "ige_decrypt": (mod.ige256_decrypt, (ige_ct, key, iv32)),
        "ctr_encrypt": (mod.ctr256_encrypt, (data, key, bytearray(iv16), bytearray(1))),
        "ctr_decrypt": (mod.ctr256_decrypt, (ctr_ct, key, bytearray(iv16), bytearray(1))),
        "cbc_encrypt": (mod.cbc256_encrypt, (data, key, bytearray(iv16))),
        "cbc_decrypt": (mod.cbc256_decrypt, (cbc_ct, key, bytearray(iv16))),
    }


def time_calls(fn, args, n):
    loop = itertools.repeat(None, n)
    t0 = time.perf_counter()
    for _ in loop:
        fn(*args)
    return time.perf_counter() - t0


def measure(fn, args, min_time, samples):
    """Best seconds per call, over `samples` loops that each last >= min_time."""
    fn(*args)  # warm-up
    n = 1
    while True:
        t = time_calls(fn, args, n)
        if t >= min_time:
            break
        n = max(n * 2, int(n * min_time * 1.2 / max(t, 1e-9)))
    best = t / n
    for _ in range(samples - 1):
        best = min(best, time_calls(fn, args, n) / n)
    return best, n


def dist_info(module_name):
    """(distribution name, version) of the installed package providing the module."""
    try:
        names = importlib.metadata.packages_distributions().get(module_name) or []
    except AttributeError:  # Python < 3.10
        names = []
    for name in list(names) + [module_name]:
        try:
            return name, importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("module")
    ap.add_argument("--sizes", default="64,1024,8388608")
    ap.add_argument("--min-time", type=float, default=0.05)
    ap.add_argument("--samples", type=int, default=5)
    args = ap.parse_args()

    sizes = [int(s) for s in args.sizes.split(",")]
    bad = [s for s in sizes if s <= 0 or s % 16]
    if bad:
        ap.error("sizes must be positive multiples of 16 (IGE/CBC block size): %s" % bad)

    mod = importlib.import_module(args.module)
    dist, version = dist_info(args.module)
    kat = check(mod)

    results = {op: {} for op in OPS}
    gc.disable()
    try:
        for size in sizes:
            for op, (fn, fn_args) in operations(mod, size).items():
                sec, calls = measure(fn, fn_args, args.min_time, args.samples)
                results[op][str(size)] = {
                    "sec_per_call": sec,
                    "calls_per_sample": calls,
                    "mbps": size / sec / 1e6,
                }
    finally:
        gc.enable()

    json.dump({
        "module": args.module,
        "dist": dist,
        "version": version,
        "file": getattr(mod, "__file__", None),
        "python": platform.python_version(),
        "kat": kat,
        "results": results,
    }, sys.stdout)


if __name__ == "__main__":
    main()
