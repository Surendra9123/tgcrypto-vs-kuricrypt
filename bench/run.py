#!/usr/bin/env python3
"""Benchmark every library listed in contenders.json on this machine.

Each library is installed into its own virtualenv (two versions of one package
cannot share a process). The libraries then run in interleaved rounds, each
round in a fresh process and in a rotated order, so a noisy moment on a shared
CI runner hits all of them rather than one. The reported figure is the median
over rounds.

Before any timing, every library must pass round-trip and CTR streaming
checks and produce byte-identical ciphertext for fixed inputs; if they do not,
the results are still written but the script exits with status 1.

    python bench/run.py [--rounds 5] [--label NAME] [--out results/local]

Writes results.json (raw numbers and machine details) and results.md to --out.
Only the standard library is used.
"""

import argparse
import datetime
import json
import os
import platform
import re
import statistics
import subprocess
import sys
import time

import tables

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WORKER = os.path.join(HERE, "worker.py")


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


def machine_info():
    image = " ".join(filter(None, [os.environ.get("ImageOS"), os.environ.get("ImageVersion")]))
    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "machine": platform.machine(),
        "cpu": cpu_name(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "runner_image": image or None,
    }


def venv_python(venv):
    if os.name == "nt":
        return os.path.join(venv, "Scripts", "python.exe")
    return os.path.join(venv, "bin", "python")


def slug(name):
    return re.sub(r"[^a-z0-9.]+", "-", name.lower()).strip("-")


def install(contender, venv_root, allow_source):
    venv = os.path.join(venv_root, slug(contender["name"]))
    py = venv_python(venv)
    if not os.path.exists(py):
        subprocess.run([sys.executable, "-m", "venv", venv], check=True)
    spec = contender["pip"]
    spec = [spec] if isinstance(spec, str) else list(spec)
    cmd = [py, "-m", "pip", "install", "--disable-pip-version-check", "--quiet"]
    if not allow_source:
        # Benchmark the published wheels, the files users actually get.
        cmd.append("--only-binary=:all:")
    print("$ " + " ".join(cmd + spec), flush=True)
    subprocess.run(cmd + spec, check=True)
    return py


def run_worker(py, contender, args):
    cmd = [py, "-I", WORKER, contender["module"],
           "--sizes", args.sizes, "--min-time", str(args.min_time), "--samples", str(args.samples)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr)
        raise SystemExit("%s: worker failed with status %d" % (contender["name"], proc.returncode))
    return json.loads(proc.stdout)


def main():
    ap = argparse.ArgumentParser(description="Benchmark the libraries in contenders.json.")
    ap.add_argument("--contenders", default=os.path.join(ROOT, "contenders.json"))
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--samples", type=int, default=5)
    ap.add_argument("--min-time", type=float, default=0.05)
    ap.add_argument("--sizes", default="64,1024,8388608",
                    help="comma-separated payload sizes in bytes, multiples of 16")
    ap.add_argument("--label", default=None, help="name for this machine in the tables")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "local"))
    ap.add_argument("--venvs", default=os.path.join(ROOT, ".venvs"))
    ap.add_argument("--allow-source-builds", action="store_true",
                    help="let pip build from source when no wheel fits this Python")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows consoles default to cp1252
    if args.rounds < 1 or args.samples < 1:
        ap.error("--rounds and --samples must be at least 1")

    with open(args.contenders, encoding="utf-8") as f:
        contenders = json.load(f)
    names = [c["name"] for c in contenders]
    if len(set(names)) != len(names):
        raise SystemExit("contender names must be unique")
    for c in contenders:
        c.setdefault("short", c["name"])

    machine = machine_info()
    label = args.label or "%s %s" % (machine["os"], machine["machine"])
    print("Machine: %s | %s | Python %s" % (label, machine["cpu"], machine["python"]), flush=True)

    pythons = {c["name"]: install(c, args.venvs, args.allow_source_builds) for c in contenders}

    runs = {c["name"]: [] for c in contenders}
    for r in range(args.rounds):
        k = r % len(contenders)
        for c in contenders[k:] + contenders[:k]:
            t0 = time.perf_counter()
            runs[c["name"]].append(run_worker(pythons[c["name"]], c, args))
            print("round %d/%d  %-20s %5.1f s" % (r + 1, args.rounds, c["name"], time.perf_counter() - t0),
                  flush=True)

    sizes = [int(s) for s in args.sizes.split(",")]
    first = runs[names[0]][0]
    ops = list(first["results"])

    results = {}
    for c in contenders:
        per_op = results[c["name"]] = {}
        for op in ops:
            per_op[op] = {}
            for size in sizes:
                vals = [run["results"][op][str(size)]["mbps"] for run in runs[c["name"]]]
                per_op[op][str(size)] = {
                    "mbps": statistics.median(vals),
                    "min": min(vals),
                    "max": max(vals),
                    "rounds": vals,
                }
        last = runs[c["name"]][-1]
        c["dist"], c["version"], c["kat"] = last["dist"], last["version"], last["kat"]

    kats = {json.dumps(run["kat"], sort_keys=True) for c in contenders for run in runs[c["name"]]}
    kat_match = len(kats) == 1

    res = {
        "label": label,
        "date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "machine": machine,
        "settings": {"rounds": args.rounds, "samples": args.samples, "min_time": args.min_time},
        "contenders": contenders,
        "ops": ops,
        "sizes": sizes,
        "kat_match": kat_match,
        "results": results,
    }

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "results.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, indent=2)
    md = tables.machine_section(res) + "\n\n" + tables.legend(res) + "\n"
    with open(os.path.join(args.out, "results.md"), "w", encoding="utf-8") as f:
        f.write(md)

    print()
    for c in contenders:
        print("%-20s %s %s" % (c["name"], c["dist"], c["version"]))
    print()
    print(md)

    if not kat_match:
        for c in contenders:
            print("%-20s %s" % (c["name"], c["kat"]), file=sys.stderr)
        raise SystemExit("ciphertext differs between libraries: not a like-for-like comparison")


if __name__ == "__main__":
    main()
