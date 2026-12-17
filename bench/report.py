#!/usr/bin/env python3
"""Combine the results.json of every runner into one markdown report.

    python bench/report.py RESULTS_DIR [--out RESULTS.md] [--readme README.md]

Finds every results.json under RESULTS_DIR, writes the report to --out, prints it, and
appends it to the GitHub Actions job summary when run in Actions. With --readme, also
writes the summary and the details into that file, between the lines
<!-- bench-summary:start/end --> and <!-- bench-details:start/end -->.
Exits with status 1 if any runner saw the libraries disagree on ciphertext.
"""

import argparse
import json
import os
import sys

import tables


def run_url():
    parts = [os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")]
    if all(parts):
        return "%s/%s/actions/runs/%s" % tuple(parts)
    return None


def when(found):
    url = run_url()
    return "Run on %s%s." % (found[0]["date"], " ([workflow run](%s))" % url if url else "")


def build_summary(found):
    return "\n\n".join([
        "**Encryption speed** (the libraries called directly): how many times faster, as the "
        "geometric mean over IGE, CTR and CBC, encrypt and decrypt, at 64 B, 1 KiB and 8 MiB. "
        + when(found),
        tables.compact_summary_table(found),
    ])


def build_details(found, level):
    """Detailed report; `level` is the heading level of its sections."""
    h = "#" * level
    versions = ", ".join("%s (%s %s)" % (c["name"], c["dist"], c["version"]) for c in found[0]["contenders"])
    parts = [
        "%s Libraries: %s." % (when(found), versions),
        tables.legend(found[0]),
        h + " By payload size",
        "Geometric mean of the speed ratio over the six operations (IGE, CTR and CBC, "
        "encrypt and decrypt), per payload size and over all sizes.",
        tables.summary_table(found),
    ]
    parts += [tables.machine_section(res, level=h) for res in found]
    return "\n\n".join(parts)


def write_blocks(path, blocks):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for name, body in blocks.items():
        start, end = "<!-- %s:start -->" % name, "<!-- %s:end -->" % name
        i, j = text.find(start), text.find(end)
        if i < 0 or j < i:
            raise SystemExit("%s has no %s ... %s section" % (path, start, end))
        text = text[:i + len(start)] + "\n" + body + "\n" + text[j:]
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def main():
    ap = argparse.ArgumentParser(description="Combine per-runner benchmark results.")
    ap.add_argument("results_dir")
    ap.add_argument("--out", default="RESULTS.md")
    ap.add_argument("--readme", help="also write the summary and details into this file")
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

    md = "\n\n".join([
        "# Encryption speed results",
        "## Summary",
        build_summary(found),
        "## Details",
        build_details(found, 3),
    ]) + "\n"
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(md)
    print(md)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md)
    if args.readme:
        write_blocks(args.readme, {
            "bench-summary": build_summary(found),
            "bench-details": build_details(found, 4),
        })

    if not all(r["kat_match"] for r in found):
        raise SystemExit("at least one runner saw the libraries produce different ciphertext")


if __name__ == "__main__":
    main()
