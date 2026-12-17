#!/usr/bin/env python3
"""Combine the upload/download results.json of every runner into one markdown report.

    python e2e/report.py RESULTS_DIR [--out RESULTS-e2e.md] [--readme README.md]

Finds every results.json under RESULTS_DIR, writes the report to --out, prints it, and
appends it to the GitHub Actions job summary when run in Actions. With --readme, also
writes the summary and the details into that file, between the lines
<!-- e2e-summary:start/end --> and <!-- e2e-details:start/end -->.
"""

import argparse
import json
import os
import sys

import tables


def run_url():
    parts = [os.environ.get(k) for k in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")]
    return "%s/%s/actions/runs/%s" % tuple(parts) if all(parts) else None


def when(found):
    url = run_url()
    return "Run on %s%s." % (found[0]["date"], " ([workflow run](%s))" % url if url else "")


def split(found):
    return ([r for r in found if tables.is_local(r)], [r for r in found if not tables.is_local(r)])


def build_summary(found):
    local, net = split(found)
    base = found[0]["contenders"][0]
    parts = []
    if local:
        s = local[0]["settings"]
        parts += [
            "**Kurigram upload and download, no network limits**: average speed of one %s "
            "transfer through Kurigram %s to a fake Telegram server on the same machine, in MB/s. "
            "Each client library runs against the server library that was fastest in that run, so "
            "the client library decides the speed, as it does against Telegram's real servers. In "
            "brackets: times faster than %s."
            % (tables.fmt_size(s["size"]), s["kurigram"], base["name"]),
            tables.summary_table(local),
        ]
    if net:
        s = net[0]["settings"]
        parts += [
            "**Kurigram over realistic networks**: the same %s transfers with a round-trip delay "
            "and a bandwidth cap on the connection (%s, normal connection, %s server). Average "
            "MB/s; client CPU is the client's CPU time in ms per MB moved, upload and download "
            "averaged, lower is better."
            % (tables.fmt_size(s["size"]), ", ".join(sorted({r["label"] for r in net})),
               tables.servers(net[0])[0]["name"]),
            tables.network_summary_table(net),
        ]
    parts.append(when(found))
    return "\n\n".join(parts)


def build_details(found, level):
    local, net = split(found)
    sub = level + "#"
    versions = ", ".join("%s (%s)" % (c["name"], c["version"]) for c in found[0]["contenders"])
    parts = ["%s Libraries: %s." % (when(found), versions)]
    if local:
        parts += ["%s No network limits" % level, tables.legend(local[0])]
        parts += [tables.runner_section(res, level=sub) for res in local]
    if net:
        parts += ["%s Realistic networks" % level, tables.network_legend(net[0])]
        parts += [tables.runner_section(res, level=sub) for res in net]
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
    ap = argparse.ArgumentParser(description="Combine per-runner upload/download results.")
    ap.add_argument("results_dir")
    ap.add_argument("--out", default="RESULTS-e2e.md")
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
    found.sort(key=lambda r: (tables.profile_key(r), order.get(r["machine"]["os"], 9), r["label"]))

    md = "\n\n".join([
        "# Kurigram upload and download results",
        "## Summary",
        build_summary(found),
        "## Details",
        build_details(found, "###"),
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
            "e2e-summary": build_summary(found),
            "e2e-details": build_details(found, "####"),
        })


if __name__ == "__main__":
    main()
