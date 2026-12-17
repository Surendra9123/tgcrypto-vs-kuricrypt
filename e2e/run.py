#!/usr/bin/env python3
"""Kurigram upload and download speed: every client library against every server library.

For each library in contenders.json, one virtualenv holds Kurigram and that library
only (no uvloop, so every pair runs on the same asyncio event loop). Each round starts
one fake server per library, then runs one client process for every pair (client
library, server library), plus a pair without encryption on either side as a
reference. The order of the pairs rotates from round to round, and the reported
figure is the median over the rounds.

    python e2e/run.py [--rounds 5] [--size BYTES] [--label NAME] [--out results-e2e/local]

Writes results.json (raw numbers and machine details) and results.md to --out.
Only the standard library is used.
"""

import argparse
import datetime
import json
import os
import platform
import re
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import time

import tables

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(HERE, "fake_server.py")
CLIENT = os.path.join(HERE, "client.py")
NULL = {"name": "no encryption", "short": "none", "module": "null"}


def cpu_name():
    system = platform.system()
    try:
        if system == "Linux":
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        elif system == "Darwin":
            out = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                 capture_output=True, text=True).stdout.strip()
            if out:
                return out
        elif system == "Windows":
            import winreg
            key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                 r"HARDWARE\DESCRIPTION\System\CentralProcessor\0")
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    except Exception:
        pass
    return platform.processor() or platform.machine()


def venv_python(venv):
    if os.name == "nt":
        return os.path.join(venv, "Scripts", "python.exe")
    return os.path.join(venv, "bin", "python")


def slug(name):
    return re.sub(r"[^a-z0-9.]+", "-", name.lower()).strip("-")


def install(contender, venv_root, kurigram, allow_source):
    venv = os.path.join(venv_root, "e2e-" + slug(contender["name"]))
    py = venv_python(venv)
    if not os.path.exists(py):
        subprocess.run([sys.executable, "-m", "venv", venv], check=True)
    pip = [py, "-m", "pip", "install", "--disable-pip-version-check", "--quiet"]
    spec = contender["pip"]
    spec = [spec] if isinstance(spec, str) else list(spec)
    for cmd in (pip + [kurigram], pip + ([] if allow_source else ["--only-binary=:all:"]) + spec):
        print("$ " + " ".join(cmd), flush=True)
        subprocess.run(cmd, check=True)
    # Kurigram takes kuricrypt, then tgcrypto, then pure-Python pyaes: make sure it takes
    # this contender's library, and that uvloop is absent.
    probe = ("import importlib.util, pyrogram.crypto.aes as a; "
             "b = a._crypto_backend; "
             "print(b.__name__.lower() if b else 'pyaes', importlib.util.find_spec('uvloop') is not None)")
    backend, uvloop = subprocess.run([py, "-I", "-c", probe], capture_output=True, text=True,
                                     check=True).stdout.split()
    if backend != contender["module"]:
        raise SystemExit("%s: Kurigram uses %s, not %s" % (contender["name"], backend, contender["module"]))
    if uvloop == "True":
        raise SystemExit("%s: uvloop is installed; remove it so every pair uses the same event loop"
                         % contender["name"])
    return py


class FakeServer:
    def __init__(self, py, crypto, auth_key, blob_size):
        self.errors = tempfile.TemporaryFile(mode="w+")
        self.proc = subprocess.Popen(
            [py, "-I", SERVER, "--crypto", crypto, "--auth-key", auth_key, "--blob-size", str(blob_size)],
            stdout=subprocess.PIPE, stderr=self.errors, text=True)
        line = self.proc.stdout.readline().split()
        if len(line) != 3 or line[0] != "READY":
            self.proc.kill()
            raise SystemExit("fake server (%s) did not start: %s" % (crypto, self.stderr()))
        self.port, self.control_port = line[1], line[2]

    def stderr(self):
        self.errors.seek(0)
        return self.errors.read()

    def stop(self):
        try:
            with socket.create_connection(("127.0.0.1", int(self.control_port)), timeout=5) as s:
                s.sendall(b"quit\n")
                s.recv(16)
            self.proc.wait(timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
            self.proc.wait()
        return self.stderr()


def run_client(py, contender, server, args, auth_key):
    cmd = [py, "-I", CLIENT, "--port", server.port, "--control-port", server.control_port,
           "--auth-key", auth_key, "--crypto", contender["module"], "--size", str(args.size),
           "--transports", args.transports, "--repeats", str(args.repeats)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        raise SystemExit("client %s failed with status %d" % (contender["name"], proc.returncode))
    return json.loads(proc.stdout)


def main():
    ap = argparse.ArgumentParser(description="Kurigram upload/download benchmark against a fake server.")
    ap.add_argument("--contenders", default=os.path.join(ROOT, "contenders.json"))
    ap.add_argument("--kurigram", default="kurigram==2.2.28", help="pip requirement for Kurigram")
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--repeats", type=int, default=1, help="timed transfers per pair and round")
    ap.add_argument("--size", type=int, default=100 * 1024 * 1024, help="bytes per timed transfer")
    ap.add_argument("--transports", default="abridged,obfuscated")
    ap.add_argument("--no-null", action="store_true", help="skip the no-encryption reference pair")
    ap.add_argument("--label", default=None, help="name for this machine in the tables")
    ap.add_argument("--out", default=os.path.join(ROOT, "results-e2e", "local"))
    ap.add_argument("--venvs", default=os.path.join(ROOT, ".venvs"))
    ap.add_argument("--allow-source-builds", action="store_true",
                    help="let pip build a library from source when no wheel fits this Python")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.rounds < 1 or args.repeats < 1:
        ap.error("--rounds and --repeats must be at least 1")
    transports = args.transports.split(",")

    with open(args.contenders, encoding="utf-8") as f:
        contenders = json.load(f)
    for c in contenders:
        c.setdefault("short", c["name"])
    machine = {
        "os": platform.system(), "machine": platform.machine(), "cpu": cpu_name(),
        "cpu_count": os.cpu_count(), "python": platform.python_version(),
    }
    label = args.label or "%s %s" % (machine["os"], machine["machine"])
    print("Machine: %s | %s | Python %s" % (label, machine["cpu"], machine["python"]), flush=True)

    pythons = {c["name"]: install(c, args.venvs, args.kurigram, args.allow_source_builds) for c in contenders}
    servers_for = list(contenders)
    pairs = [(c, s) for c in contenders for s in contenders]
    if not args.no_null:
        pythons[NULL["name"]] = pythons[contenders[0]["name"]]
        servers_for.append(NULL)
        pairs.append((NULL, NULL))

    auth_key = secrets.token_hex(256)
    runs = {(c["name"], s["name"]): [] for c, s in pairs}
    for r in range(args.rounds):
        servers = {}
        try:
            for s in servers_for:
                servers[s["name"]] = FakeServer(pythons[s["name"]], s["module"], auth_key, args.size)
            k = (r * 4) % len(pairs)
            for c, s in pairs[k:] + pairs[:k]:
                t0 = time.perf_counter()
                out = run_client(pythons[c["name"]], c, servers[s["name"]], args, auth_key)
                runs[(c["name"], s["name"])].append(out)
                print("round %d/%d  client %-16s server %-16s %5.1f s"
                      % (r + 1, args.rounds, c["name"], s["name"], time.perf_counter() - t0), flush=True)
        finally:
            for name, server in servers.items():
                errors = server.stop()
                if errors.strip():
                    sys.stderr.write(errors)
                    raise SystemExit("fake server %s reported errors" % name)

    mb = args.size / 1e6
    results = {}
    for (c_name, s_name), outs in runs.items():
        cell = results.setdefault(c_name, {}).setdefault(s_name, {})
        for t in transports:
            cell[t] = {}
            for d in ("upload", "download"):
                samples = [x for out in outs for x in out["results"][t][d]]
                speeds = [mb / x["seconds"] for x in samples]
                cell[t][d] = {
                    "mbps": statistics.median(speeds),
                    "min": min(speeds),
                    "max": max(speeds),
                    "samples": speeds,
                    "client_ms_per_mb": statistics.median(x["client_cpu"] * 1000 / mb for x in samples),
                    "server_ms_per_mb": statistics.median(x["server_cpu"] * 1000 / mb for x in samples),
                }
    first = {c["name"]: runs[(c["name"], c["name"])][0] for c in contenders}
    for c in contenders:
        c["version"] = first[c["name"]]["backend_version"]

    res = {
        "label": label,
        "date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "machine": machine,
        "settings": {"rounds": args.rounds, "repeats": args.repeats, "size": args.size,
                     "transports": transports, "kurigram": first[contenders[0]["name"]]["kurigram"]},
        "contenders": contenders,
        "null": not args.no_null,
        "results": results,
    }
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    md = tables.runner_section(res) + "\n\n" + tables.legend(res) + "\n"
    with open(os.path.join(args.out, "results.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print()
    print(md)


if __name__ == "__main__":
    main()
