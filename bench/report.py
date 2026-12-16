#!/usr/bin/env python3
"""Combine the results.json of every runner into one markdown report.

    python bench/report.py RESULTS_DIR [--out RESULTS.md]

Finds every results.json under RESULTS_DIR, writes the report to --out, prints
it, and appends it to the GitHub Actions job summary when run in Actions.
Exits with status 1 if any runner saw the libraries disagree on ciphertext.
"""

import argparse
import json
import os
import sys

import tables


def main():
    ap = argparse.ArgumentParser(description="Combine per-runner benchmark results.")
    ap.add_argument("results_dir")
    ap.add_argument("--out", default="RESULTS.md")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    found = []
    for dirpath, _dirs, files in os.walk(args.results_dir):
        if "results.json" in files:
            with open(os.path.join(dirpath, "results.json"), encoding="utf-8") as f:
                found.append(json.load(f))
    if not found:
        raise SystemExit("no results.json under %s" % args.results_dir)
    order = {"Linux": 0, "Darwin": 1, "Windows": 2}
    found.sort(key=lambda r: (order.get(r["machine"]["os"], 9), r["label"]))

    versions = ", ".join("%s (%s %s)" % (c["name"], c["dist"], c["version"]) for c in found[0]["contenders"])
    parts = [
        "# Benchmark results",
        "Run on %s. Libraries: %s." % (found[0]["date"], versions),
        tables.legend(found[0]),
        "## Summary",
        "Geometric mean of the speed ratio over the six operations (IGE, CTR and CBC, "
        "encrypt and decrypt), per payload size and over all sizes.",
        tables.summary_table(found),
    ]
    parts += [tables.machine_section(res) for res in found]
    md = "\n\n".join(parts) + "\n"

    with open(args.out, "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md)

    if not all(r["kat_match"] for r in found):
        raise SystemExit("at least one runner saw the libraries produce different ciphertext")


if __name__ == "__main__":
    main()
