"""Markdown rendering for the Kurigram upload/download results (one run or many)."""

import math

DIRECTIONS = ("upload", "download")
DIRECTION_LABELS = {"upload": "Upload", "download": "Download"}
TRANSPORT_LABELS = {"abridged": "normal", "obfuscated": "obfuscated"}
TRANSPORT_TITLES = {
    "abridged": "Normal connection (TCPAbridged: AES-256-IGE)",
    "obfuscated": "Obfuscated connection (TCPAbridgedO: AES-256-IGE plus AES-256-CTR on every byte)",
}
PROFILE_ORDER = ("local", "near-dc", "home", "far-dc")
SEGMENT_LABELS = ("0–20%", "20–40%", "40–60%", "60–80%", "80–100%")
CORRECT = "Correctness: ✅ every upload and download, timed or not, arrived byte-identical."


def fmt_mbps(v):
    return "%.0f" % v if v >= 100 else "%.1f" % v


def fmt_ratio(r):
    return "%.2f×" % r


def fmt_size(n):
    return "%d MiB" % (n >> 20) if n % (1 << 20) == 0 else "%d bytes" % n


def fmt_time(seconds):
    if seconds < 60:
        return "%.1f s" % seconds
    m, s = divmod(round(seconds), 60)
    return "%d:%02d" % (m, s)


def fmt_rate(mbit):
    return "%g Gbit/s" % (mbit / 1000) if mbit >= 1000 else "%d Mbit/s" % mbit


def geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def is_local(res):
    return res["profile"]["name"] == "local"


def profile_key(res):
    name = res["profile"]["name"]
    return PROFILE_ORDER.index(name) if name in PROFILE_ORDER else len(PROFILE_ORDER)


def network_name(res):
    """'Home broadband, 50 ms, 200 Mbit/s'"""
    p = res["profile"]
    return "%s, %d ms, %s" % (p["title"].split(":")[0], p["rtt_ms"], fmt_rate(p["rate_mbit"]))


def main_transport(res):
    """The connection type the segment, CPU and network tables show."""
    ts = res["settings"]["transports"]
    return "abridged" if "abridged" in ts else ts[0]


def cell(res, client, server, transport, direction, key="mbps"):
    return res["results"][client["name"]][server["name"]][transport][direction][key]


def servers(res):
    names = res["settings"]["servers"]
    return [c for c in res["contenders"] if c["name"] in names]


def fastest_server(res, transport):
    """The server library that gives the highest speeds overall, for the 'client view'."""
    cs = res["contenders"]
    return max(servers(res), key=lambda s: geomean([cell(res, c, s, transport, d) for c in cs for d in DIRECTIONS]))


def null_contender(res):
    return {"name": "no encryption"} if res.get("null") else None


def runner_title(res):
    m = res["machine"]
    return "%s: %s (%s), Python %s" % (res["label"], m["cpu"], m["machine"], m["python"])


def view_rows(res):
    """(label, client, server) per row: the same library on both sides when every pair was
    run, otherwise every client library against the one server library; then no encryption."""
    if res["settings"]["pairs"] == "all":
        rows = [(c["name"], c, c) for c in res["contenders"]]
    else:
        s = servers(res)[0]
        rows = [(c["name"], c, s) for c in res["contenders"]]
    n = null_contender(res)
    if n:
        rows.append(("no encryption", n, n))
    return rows


def view_header(res):
    if res["settings"]["pairs"] == "all":
        return "Library on both sides"
    return "Client library (server: %s)" % servers(res)[0]["name"]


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


def cpu_table(res, transport):
    """CPU milliseconds per MB moved, client and server."""
    lines = [
        "| %s | Client: upload | Client: download | Server: upload | Server: download |" % view_header(res),
        "|---|---:|---:|---:|---:|",
    ]
    for label, c, s in view_rows(res):
        cells = [label]
        for key in ("client_ms_per_mb", "server_ms_per_mb"):
            for d in DIRECTIONS:
                cells.append("%.2f" % cell(res, c, s, transport, d, key))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def segment_table(res, transport):
    """Speed in each fifth of the file, to show whether it holds over the whole transfer."""
    header = [view_header(res), "Direction"] + list(SEGMENT_LABELS) + ["Whole file"]
    lines = ["| " + " | ".join(header) + " |", "|---|---|" + "---:|" * (len(SEGMENT_LABELS) + 1)]
    for label, c, s in view_rows(res):
        for d in DIRECTIONS:
            cells = [label, DIRECTION_LABELS[d]]
            cells += [fmt_mbps(v) for v in cell(res, c, s, transport, d, "segments")]
            cells.append("**%s**" % fmt_mbps(cell(res, c, s, transport, d)))
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def transfer_table(res, transport):
    """Average speed, time and CPU per row, when every client ran against one server."""
    header = [view_header(res), "Upload MB/s", "Download MB/s", "Upload time", "Download time",
              "Client CPU ms/MB: up", "down", "Server CPU ms/MB: up", "down"]
    lines = ["| " + " | ".join(header) + " |", "|---|" + "---:|" * (len(header) - 1)]
    rows = view_rows(res)
    libs = [(c, s) for label, c, s in rows if label != "no encryption"]
    best = {d: max(cell(res, c, s, transport, d) for c, s in libs) for d in DIRECTIONS}
    for label, c, s in rows:
        cells = [label]
        for d in DIRECTIONS:
            v = cell(res, c, s, transport, d)
            cells.append("**%s**" % fmt_mbps(v) if v == best[d] else fmt_mbps(v))
        cells += [fmt_time(cell(res, c, s, transport, d, "seconds")) for d in DIRECTIONS]
        for key in ("client_ms_per_mb", "server_ms_per_mb"):
            cells += ["%.2f" % cell(res, c, s, transport, d, key) for d in DIRECTIONS]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def local_section(res, level):
    """Every pair was run: a client x server matrix per connection type."""
    t = main_transport(res)
    parts = ["%s %s" % (level, runner_title(res))]
    for tr in res["settings"]["transports"]:
        parts += ["**%s**, average MB/s" % TRANSPORT_TITLES[tr], matrix_table(res, tr)]
        line = null_line(res, tr)
        if line:
            parts.append(line)
    parts += ["**Speed through the transfer**, %s connection: MB/s in each fifth of the file"
              % TRANSPORT_LABELS[t], segment_table(res, t)]
    parts += ["**CPU time in ms per MB**, %s connection (lower is better)" % TRANSPORT_LABELS[t],
              cpu_table(res, t)]
    parts.append(CORRECT)
    return "\n\n".join(parts)


def client_view_section(res, level):
    """Every client library against one server library: one row per client library."""
    p = res["profile"]
    t = main_transport(res)
    measured = ("; ping measured %.1f ms" % p["measured_rtt_ms"]) if p.get("measured_rtt_ms") else ""
    if is_local(res):
        title, where = runner_title(res), ""
    else:
        title, where = p["title"], "%s%s. " % (runner_title(res), measured)
    rounds = res["settings"]["rounds"]
    parts = ["%s %s" % (level, title),
             "%s%s connection, %s %s transfer each way per client library; time in "
             "minutes:seconds. **Bold** is the fastest library." % (where, TRANSPORT_LABELS[t].capitalize(),
                                   "one" if rounds == 1 else "the average of %d rounds of one" % rounds,
                                   fmt_size(res["settings"]["size"])),
             transfer_table(res, t),
             "**Speed through the transfer**: MB/s in each fifth of the file", segment_table(res, t),
             CORRECT]
    return "\n\n".join(parts)


def runner_section(res, level="####"):
    return local_section(res, level) if res["settings"]["pairs"] == "all" else client_view_section(res, level)


def legend(res):
    s = res["settings"]
    rounds = ("the average of %d rounds" % s["rounds"]) if s["rounds"] > 1 else "one transfer"
    return (
        "Each timed transfer moves %s through Kurigram %s (`save_file()` for upload, `get_file()` "
        "for download) to a fake Telegram server on the same machine. Speed in MB/s (10⁶ bytes per "
        "second), averaged over the whole transfer; higher is better. **Bold** is the fastest client "
        "library for that server library. Each number is %s; the pairs run in a rotating order, "
        "one fresh client process each."
        % (fmt_size(s["size"]), s["kurigram"], rounds)
    )


def network_legend(res):
    s = res["settings"]
    return (
        "The same %s transfers through Kurigram %s, with the connection slowed down like a real "
        "one: the loopback interface gets a fixed round-trip delay and a bandwidth cap (Linux "
        "netem), and an MTU of 1500 bytes. Every client library runs against the %s server, so "
        "the client library is the only change between rows; the row without encryption shows the "
        "fastest Kurigram can go on that network. Speed is the average over the whole transfer."
        % (fmt_size(s["size"]), s["kurigram"], servers(res)[0]["name"])
    )


def summary_table(local_results):
    """Client view: each client library against the fastest server library of that run."""
    cs = local_results[0]["contenders"]
    base = cs[0]
    header = ["Runner", "Connection", "Server"] + ["%s: %s" % (DIRECTION_LABELS[d], c["short"])
                                                  for d in DIRECTIONS for c in cs]
    lines = ["| " + " | ".join(header) + " |", "|---|---|---|" + "---:|" * (2 * len(cs))]
    for res in local_results:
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


def network_summary_table(net_results):
    """One row per network profile: speed and client CPU per client library."""
    cs = net_results[0]["contenders"]
    base = cs[0]
    several = len({r["label"] for r in net_results}) > 1
    header = (["Network"] + ["%s: %s" % (DIRECTION_LABELS[d], c["short"]) for d in DIRECTIONS for c in cs]
              + ["Client CPU: %s" % c["short"] for c in cs])
    lines = ["| " + " | ".join(header) + " |", "|---|" + "---:|" * (3 * len(cs))]
    for res in net_results:
        s, transport = servers(res)[0], main_transport(res)
        cells = [network_name(res) + (" (%s)" % res["label"] if several else "")]
        for d in DIRECTIONS:
            vals = {c["name"]: cell(res, c, s, transport, d) for c in cs}
            best = max(vals.values())
            for c in cs:
                v = vals[c["name"]]
                text = fmt_mbps(v)
                if c is not base:
                    text += " (%s)" % fmt_ratio(v / vals[base["name"]])
                cells.append("**%s**" % text if v == best else text)
        cpu = {c["name"]: sum(cell(res, c, s, transport, d, "client_ms_per_mb") for d in DIRECTIONS) / 2
               for c in cs}
        low = min(cpu.values())
        cells += ["**%.2f**" % cpu[c["name"]] if cpu[c["name"]] == low else "%.2f" % cpu[c["name"]] for c in cs]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)
