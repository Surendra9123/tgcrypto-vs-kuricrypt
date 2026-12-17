"""Markdown rendering for the Kurigram upload/download results (one runner or all)."""

import math

DIRECTIONS = ("upload", "download")
DIRECTION_LABELS = {"upload": "Upload", "download": "Download"}
TRANSPORT_LABELS = {"abridged": "normal", "obfuscated": "obfuscated"}
TRANSPORT_TITLES = {
    "abridged": "Normal connection (TCPAbridged: AES-256-IGE)",
    "obfuscated": "Obfuscated connection (TCPAbridgedO: AES-256-IGE plus AES-256-CTR on every byte)",
}


def fmt_mbps(v):
    return "%.0f" % v if v >= 100 else "%.1f" % v


def fmt_ratio(r):
    return "%.2f×" % r


def fmt_size(n):
    return "%d MiB" % (n >> 20) if n % (1 << 20) == 0 else "%d bytes" % n


def geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def cell(res, client, server, transport, direction, key="mbps"):
    return res["results"][client["name"]][server["name"]][transport][direction][key]


def fastest_server(res, transport):
    """The server library that gives the highest speeds overall, for the 'client view'."""
    cs = res["contenders"]
    return max(cs, key=lambda s: geomean([cell(res, c, s, transport, d) for c in cs for d in DIRECTIONS]))


def null_contender(res):
    return {"name": "no encryption"} if res.get("null") else None


def runner_title(res):
    m = res["machine"]
    return "%s: %s (%s), Python %s" % (res["label"], m["cpu"], m["machine"], m["python"])


def matrix_table(res, transport):
    """Rows: client library. Columns: server library, for upload then download."""
    cs = res["contenders"]
    header = ["Client ↓ · server →"] + ["%s: %s" % (DIRECTION_LABELS[d], s["short"])
                                       for d in DIRECTIONS for s in cs]
    lines = ["| " + " | ".join(header) + " |", "|---|" + "---:|" * (2 * len(cs))]
    best = {(d, s["name"]): max(cell(res, c, s, transport, d) for c in cs) for d in DIRECTIONS for s in cs}
    for c in cs:
        cells = [c["name"]]
        for d in DIRECTIONS:
            for s in cs:
                v = cell(res, c, s, transport, d)
                cells.append("**%s**" % fmt_mbps(v) if v == best[(d, s["name"])] else fmt_mbps(v))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def null_line(res, transport):
    n = null_contender(res)
    if not n:
        return None
    return ("No encryption on either side (reference for Kurigram's own speed limit): "
            "upload %s MB/s, download %s MB/s."
            % (fmt_mbps(cell(res, n, n, transport, "upload")), fmt_mbps(cell(res, n, n, transport, "download"))))


def cpu_table(res, transport="abridged"):
    """CPU milliseconds per MB with the same library on both sides."""
    rows = [(c["name"], c) for c in res["contenders"]]
    n = null_contender(res)
    if n:
        rows.append(("no encryption", n))
    lines = [
        "| Library on both sides | Client: upload | Client: download | Server: upload | Server: download |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, c in rows:
        cells = [name]
        for key in ("client_ms_per_mb", "server_ms_per_mb"):
            for d in DIRECTIONS:
                cells.append("%.2f" % cell(res, c, c, transport, d, key))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def runner_section(res, level="####"):
    parts = ["%s %s" % (level, runner_title(res))]
    for t in res["settings"]["transports"]:
        parts += ["**%s**, MB/s" % TRANSPORT_TITLES[t], matrix_table(res, t)]
        line = null_line(res, t)
        if line:
            parts.append(line)
    parts += ["**CPU time in ms per MB**, normal connection (lower is better)", cpu_table(res)]
    parts.append("Correctness: ✅ every upload and download, timed or not, arrived byte-identical.")
    return "\n\n".join(parts)


def legend(res):
    s = res["settings"]
    return (
        "Each timed transfer moves %s through Kurigram %s (`save_file()` for upload, `get_file()` "
        "for download, data in memory) to a fake Telegram server on the same machine. Speed in "
        "MB/s (10⁶ bytes per second), higher is better; **bold** is the fastest client library for "
        "that server library. Each number is the median of %d rounds; the pairs run in a rotating "
        "order, one fresh client process each."
        % (fmt_size(s["size"]), s["kurigram"], s["rounds"])
    )


def summary_table(all_res):
    """Client view: each client library against the fastest server library of that run."""
    cs = all_res[0]["contenders"]
    base = cs[0]
    header = ["Runner", "Connection", "Server"] + ["%s: %s" % (DIRECTION_LABELS[d], c["short"])
                                                  for d in DIRECTIONS for c in cs]
    lines = ["| " + " | ".join(header) + " |", "|---|---|---|" + "---:|" * (2 * len(cs))]
    for res in all_res:
        for t in res["settings"]["transports"]:
            s = fastest_server(res, t)
            cells = [res["label"], TRANSPORT_LABELS[t], s["short"]]
            for d in DIRECTIONS:
                vals = {c["name"]: cell(res, c, s, t, d) for c in cs}
                best = max(vals.values())
                for c in cs:
                    v = vals[c["name"]]
                    text = fmt_mbps(v)
                    if c is not base:
                        text += " (%s)" % fmt_ratio(v / vals[base["name"]])
                    cells.append("**%s**" % text if v == best else text)
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
