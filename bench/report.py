#!/usr/bin/env python3
"""Combine the results.json of every runner into one markdown report.

    python bench/report.py RESULTS_DIR [--out RESULTS.md] [--readme README.md]

Finds every results.json under RESULTS_DIR, writes the report to --out, prints
it, and appends it to the GitHub Actions job summary when run in Actions.
With --readme, also puts the report in that file, between the lines
<!-- results:start --> and <!-- results:end -->.
Exits with status 1 if any runner saw the libraries disagree on ciphertext.
"""

import argparse
import json
import os
import sys

import tables

START = "<!-- results:start -->"
END = "<!-- results:end -->"


def run_url():
    parts = [os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")]
    if all(parts):
        return "%s/%s/actions/runs/%s" % tuple(parts)
    return None


def build(found, level):
    """Report body; `level` is the heading level of its sections."""
    h = "#" * level
    url = run_url()
    versions = ", ".join("%s (%s %s)" % (c["name"], c["dist"], c["version"]) for c in found[0]["contenders"])
    parts = [
        "Run on %s%s. Libraries: %s." % (found[0]["date"], " ([workflow run](%s))" % url if url else "", versions),
        tables.legend(found[0]),
        h + " Summary",
        "Geometric mean of the speed ratio over the six operations (IGE, CTR and CBC, "
        "encrypt and decrypt), per payload size and over all sizes.",
        tables.summary_table(found),
    ]
    parts += [tables.machine_section(res, level=h) for res in found]
    return "\n\n".join(parts)


def update_readme(path, body):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    i, j = text.find(START), text.find(END)
    if i < 0 or j < i:
        raise SystemExit("%s has no %s ... %s section" % (path, START, END))
    new = text[:i + len(START)] + "\n" + body + "\n" + text[j:]
    if new != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)


def main():
    ap = argparse.ArgumentParser(description="Combine per-runner benchmark results.")
    ap.add_argument("results_dir")
    ap.add_argument("--out", default="RESULTS.md")
    ap.add_argument("--readme", help="also write the report into this file, between the markers")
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

    md = "# Benchmark results\n\n" + build(found, 2) + "\n"
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md)
    if args.readme:
        update_readme(args.readme, build(found, 3))

    if not all(r["kat_match"] for r in found):
        raise SystemExit("at least one runner saw the libraries produce different ciphertext")


if __name__ == "__main__":
    main()
