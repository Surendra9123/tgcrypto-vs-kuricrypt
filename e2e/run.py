#!/usr/bin/env python3
"""Kurigram upload and download speed between client and server libraries.

For each library in contenders.json, one virtualenv holds Kurigram and that library
only (no uvloop, so every pair runs on the same asyncio event loop). Each round starts
one fake server per library, then runs one client process for every pair (client
library, server library), plus a pair without encryption on either side as a
reference. The order of the pairs rotates from round to round, and the reported
figure is the mean over the rounds.

    python e2e/run.py [--profile local] [--size BYTES] [--rounds N] [--label NAME] [--out DIR]

--profile picks the network between client and server (see PROFILES):
  local    no limits; every client library against every server library, both
           connection types
  near-dc, home, far-dc
           a round-trip delay and a bandwidth limit on the loopback interface (Linux
           netem, needs sudo), and an internet-sized MTU of 1500; every client library
           against one server library (--server-lib), normal connection only.
           The limits are removed when the run ends.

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
MIB = 1024 * 1024

# rtt_ms is the round trip; netem delays each direction by half of it.
PROFILES = {
    "local": {"title": "Same machine, no network limits", "rtt_ms": None, "rate_mbit": None,
              "rounds": 2, "pairs": "all", "transports": "abridged,obfuscated"},
    "near-dc": {"title": "Near data centre: 20 ms round trip, 1 Gbit/s", "rtt_ms": 20, "rate_mbit": 1000,
                "rounds": 1, "pairs": "client", "transports": "abridged"},
    "home": {"title": "Home broadband: 50 ms round trip, 200 Mbit/s", "rtt_ms": 50, "rate_mbit": 200,
             "rounds": 1, "pairs": "client", "transports": "abridged"},
    "far-dc": {"title": "Far data centre: 200 ms round trip, 1 Gbit/s", "rtt_ms": 200, "rate_mbit": 1000,
               "rounds": 1, "pairs": "client", "transports": "abridged"},
}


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


def parse_size(text):
    """Bytes, or a size such as 100MiB or 4GiB."""
    m = re.fullmatch(r"(\d+)\s*(KiB|MiB|GiB)?", text.strip(), re.IGNORECASE)
    if not m:
        raise argparse.ArgumentTypeError("expected a number of bytes or a size such as 100MiB")
    unit = (m.group(2) or "").lower()
    return int(m.group(1)) * {"": 1, "kib": 1024, "mib": MIB, "gib": 1024 * MIB}[unit]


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


class Network:
    """The profile's delay and rate limit on the loopback interface, for the duration of
    a with block. Linux only; uses sudo."""

    def __init__(self, profile):
        self.profile = profile
        self.active = profile["rtt_ms"] is not None
        self.measured_rtt_ms = None
        self.qdisc = None

    @staticmethod
    def sudo(*cmd, check=True):
        print("$ sudo " + " ".join(cmd), flush=True)
        return subprocess.run(["sudo", "-n", *cmd], capture_output=True, text=True, check=check)

    def __enter__(self):
        if not self.active:
            return self
        if platform.system() != "Linux":
            raise SystemExit("network profiles need Linux (tc netem on the loopback interface)")
        p = self.profile
        try:
            self.sudo("tc", "qdisc", "replace", "dev", "lo", "root", "netem",
                      "delay", "%gms" % (p["rtt_ms"] / 2), "rate", "%dmbit" % p["rate_mbit"],
                      "limit", "1000000")
            self.sudo("ip", "link", "set", "dev", "lo", "mtu", "1500")
        except subprocess.CalledProcessError as e:
            self.__exit__()
            raise SystemExit("could not set up the network profile: %s" % (e.stderr or e))
        self.qdisc = self.sudo("tc", "qdisc", "show", "dev", "lo").stdout.strip()
        ping = subprocess.run(["ping", "-c", "5", "-i", "0.2", "-q", "127.0.0.1"],
                              capture_output=True, text=True).stdout
        m = re.search(r"= [\d.]+/([\d.]+)/", ping)
        self.measured_rtt_ms = float(m.group(1)) if m else None
        print("netem: %s; ping round trip %s ms" % (self.qdisc, self.measured_rtt_ms), flush=True)
        if self.measured_rtt_ms is None or not (0.9 * p["rtt_ms"] <= self.measured_rtt_ms <= 1.5 * p["rtt_ms"] + 5):
            self.__exit__()
            raise SystemExit("the network delay is not in effect (ping: %r)" % ping)
        return self

    def __exit__(self, *exc):
        if self.active:
            self.sudo("tc", "qdisc", "del", "dev", "lo", "root", check=False)
            self.sudo("ip", "link", "set", "dev", "lo", "mtu", "65536", check=False)

    def describe(self):
        p = self.profile
        return {"title": p["title"], "rtt_ms": p["rtt_ms"], "rate_mbit": p["rate_mbit"],
                "mtu": 1500 if self.active else None, "measured_rtt_ms": self.measured_rtt_ms,
                "qdisc": self.qdisc}


class FakeServer:
    def __init__(self, py, crypto, auth_key):
        self.errors = tempfile.TemporaryFile(mode="w+")
        self.proc = subprocess.Popen(
            [py, "-I", SERVER, "--crypto", crypto, "--auth-key", auth_key],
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
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=4 * 3600)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        raise SystemExit("client %s failed with status %d" % (contender["name"], proc.returncode))
    return json.loads(proc.stdout)


def main():
    ap = argparse.ArgumentParser(description="Kurigram upload/download benchmark against a fake server.")
    ap.add_argument("--contenders", default=os.path.join(ROOT, "contenders.json"))
    ap.add_argument("--kurigram", default="kurigram==2.2.28", help="pip requirement for Kurigram")
    ap.add_argument("--profile", choices=sorted(PROFILES), default="local", help="network between client and server")
    ap.add_argument("--rounds", type=int, default=None, help="default: 2 for local, 1 for the network profiles")
    ap.add_argument("--repeats", type=int, default=1, help="timed transfers per pair and round")
    ap.add_argument("--size", type=parse_size, default=4000 * MIB,
                    help="bytes per timed transfer, or a size such as 100MiB (default 4000MiB)")
    ap.add_argument("--transports", default=None, help="default: abridged,obfuscated for local, abridged otherwise")
    ap.add_argument("--pairs", choices=["all", "client"], default=None,
                    help="all: every client library against every server library; client: every client "
                         "library against --server-lib. Default: all for local, client otherwise")
    ap.add_argument("--server-lib", default=None, help="server library for --pairs client "
                                                       "(default: the last one in contenders.json)")
    ap.add_argument("--no-null", action="store_true", help="skip the no-encryption reference pair")
    ap.add_argument("--label", default=None, help="name for this machine in the tables")
    ap.add_argument("--out", default=None, help="default: results-e2e/<profile>")
    ap.add_argument("--venvs", default=os.path.join(ROOT, ".venvs"))
    ap.add_argument("--allow-source-builds", action="store_true",
                    help="let pip build a library from source when no wheel fits this Python")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    profile = PROFILES[args.profile]
    for key in ("rounds", "transports", "pairs"):
        if getattr(args, key) is None:
            setattr(args, key, profile[key])
    if args.rounds < 1 or args.repeats < 1:
        ap.error("--rounds and --repeats must be at least 1")
    if args.size < 11 * MIB:
        ap.error("--size must be at least 11 MiB, so that Kurigram uses its big-file upload")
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
    if args.pairs == "all":
        servers_for = list(contenders)
    else:
        name = args.server_lib or contenders[-1]["name"]
        servers_for = [c for c in contenders if name in (c["name"], c["short"])]
        if not servers_for:
            ap.error("--server-lib %r is not in %s" % (name, args.contenders))
    pairs = [(c, s) for c in contenders for s in servers_for]
    if not args.no_null:
        pythons[NULL["name"]] = pythons[contenders[0]["name"]]
        servers_for.append(NULL)
        pairs.append((NULL, NULL))

    auth_key = secrets.token_hex(256)
    runs = {(c["name"], s["name"]): [] for c, s in pairs}
    network = Network(profile)
    started = time.perf_counter()
    with network:
        for r in range(args.rounds):
            servers = {}
            try:
                for s in servers_for:
                    servers[s["name"]] = FakeServer(pythons[s["name"]], s["module"], auth_key)
                k = (r * (4 if len(pairs) > 4 else 1)) % len(pairs)
                for c, s in pairs[k:] + pairs[:k]:
                    t0 = time.perf_counter()
                    out = run_client(pythons[c["name"]], c, servers[s["name"]], args, auth_key)
                    runs[(c["name"], s["name"])].append(out)
                    speeds = "  ".join("%s %s %.0f/%.0f MB/s" % (
                        t, "up/down", args.size / 1e6 / out["results"][t]["upload"][-1]["seconds"],
                        args.size / 1e6 / out["results"][t]["download"][-1]["seconds"]) for t in transports)
                    print("round %d/%d  client %-16s server %-16s %6.0f s  %s"
                          % (r + 1, args.rounds, c["name"], s["name"], time.perf_counter() - t0, speeds),
                          flush=True)
            finally:
                for name, server in servers.items():
                    errors = server.stop()
                    if errors.strip():
                        sys.stderr.write(errors)
                        raise SystemExit("fake server %s reported errors" % name)
    print("all transfers took %.0f s" % (time.perf_counter() - started), flush=True)

    mb = args.size / 1e6
    results = {}
    for (c_name, s_name), outs in runs.items():
        cell = results.setdefault(c_name, {}).setdefault(s_name, {})
        for t in transports:
            cell[t] = {}
            for d in ("upload", "download"):
                samples = [x for out in outs for x in out["results"][t][d]]
                speeds = [mb / x["seconds"] for x in samples]
                fifths = [[b / 1e6 / sec for b, sec in x["segments"]] for x in samples]
                cell[t][d] = {
                    "mbps": statistics.fmean(speeds),
                    "median": statistics.median(speeds),
                    "min": min(speeds),
                    "max": max(speeds),
                    "samples": speeds,
                    "seconds": statistics.fmean(x["seconds"] for x in samples),
                    "segments": [statistics.fmean(col) for col in zip(*fifths)],
                    "client_ms_per_mb": statistics.fmean(x["client_cpu"] * 1000 / mb for x in samples),
                    "server_ms_per_mb": statistics.fmean(x["server_cpu"] * 1000 / mb for x in samples),
                }
    first = {c["name"]: runs[(c["name"], servers_for[0]["name"])][0] for c in contenders}
    for c in contenders:
        c["version"] = first[c["name"]]["backend_version"]

    res = {
        "label": label,
        "date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "machine": machine,
        "profile": dict(name=args.profile, **network.describe()),
        "settings": {"rounds": args.rounds, "repeats": args.repeats, "size": args.size,
                     "transports": transports, "pairs": args.pairs,
                     "servers": [s["name"] for s in servers_for],
                     "kurigram": first[contenders[0]["name"]]["kurigram"]},
        "contenders": contenders,
        "null": not args.no_null,
        "results": results,
    }
    args.out = args.out or os.path.join(ROOT, "results-e2e", args.profile)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    legend = tables.legend(res) if tables.is_local(res) else tables.network_legend(res)
    md = tables.runner_section(res) + "\n\n" + legend + "\n"
    with open(os.path.join(args.out, "results.md"), "w", encoding="utf-8") as f:
        f.write(md)
    print()
    print(md)


if __name__ == "__main__":
    main()
