"""Markdown rendering shared by run.py (one machine) and report.py (all machines)."""

import math

OP_LABELS = {
    "ige_encrypt": "IGE encrypt",
    "ige_decrypt": "IGE decrypt",
    "ctr_encrypt": "CTR encrypt",
    "ctr_decrypt": "CTR decrypt",
    "cbc_encrypt": "CBC encrypt",
    "cbc_decrypt": "CBC decrypt",
}


def size_label(n):
    for unit, factor in (("MiB", 1 << 20), ("KiB", 1 << 10)):
        if n >= factor and n % factor == 0:
            return "%d %s" % (n // factor, unit)
    return "%d B" % n


def fmt_mbps(v):
    return "%.0f" % v if v >= 100 else "%.1f" % v


def fmt_ratio(r):
    return "%.2f×" % r


def ratio_pairs(contenders):
    """Pairs (a, b) shown as "a vs b" columns.

    Every library is compared with the first one (the baseline), and each
    version is also compared with the previous version of the same module,
    e.g. kuricrypt 0.1.2 vs kuricrypt 0.1.1.
    """
    base = contenders[0]
    pairs = [(c, base) for c in contenders[1:]]
    for prev, cur in zip(contenders, contenders[1:]):
        if prev is not base and cur["module"] == prev["module"]:
            pairs.append((cur, prev))
    return pairs


def pair_label(a, b):
    return "%s vs %s" % (a["short"], b["short"])


def mbps(res, contender, op, size):
    return res["results"][contender["name"]][op][str(size)]["mbps"]


def geomean(values):
    return math.exp(sum(math.log(v) for v in values) / len(values))


def machine_title(res):
    m = res["machine"]
    return "%s: %s (%s), Python %s" % (res["label"], m["cpu"], m["machine"], m["python"])


def machine_table(res):
    """Markdown table: one row per operation and size, MB/s and speed ratios."""
    cs = res["contenders"]
    pairs = ratio_pairs(cs)
    header = ["Operation", "Size"] + [c["name"] for c in cs] + [pair_label(a, b) for a, b in pairs]
    lines = [
        "| " + " | ".join(header) + " |",
        "|---|---:|" + "---:|" * (len(cs) + len(pairs)),
    ]
    for op in res["ops"]:
        for size in res["sizes"]:
            vals = [mbps(res, c, op, size) for c in cs]
            best = max(vals)
            cells = [OP_LABELS.get(op, op), size_label(size)]
            cells += ["**%s**" % fmt_mbps(v) if v == best else fmt_mbps(v) for v in vals]
            cells += [fmt_ratio(mbps(res, a, op, size) / mbps(res, b, op, size)) for a, b in pairs]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def kat_line(res):
    if res["kat_match"]:
        return ("Correctness: ✅ every library passed the round-trip and CTR streaming checks "
                "and produced identical IGE, CBC and CTR ciphertext.")
    return "Correctness: ❌ **the libraries produced different ciphertext**; see results.json (`kat`)."


def summary_table(all_res):
    """One row per machine: geometric mean of each pair's ratio, per size and overall."""
    cs = all_res[0]["contenders"]
    pairs = ratio_pairs(cs)
    sizes = all_res[0]["sizes"]
    header = ["Runner", "Comparison"] + [size_label(s) for s in sizes] + ["All sizes"]
    lines = [
        "| " + " | ".join(header) + " |",
        "|---|---|" + "---:|" * (len(sizes) + 1),
    ]
    for res in all_res:
        for a, b in pairs:
            per_size = []
            every = []
            for size in sizes:
                rs = [mbps(res, a, op, size) / mbps(res, b, op, size) for op in res["ops"]]
                per_size.append(geomean(rs))
                every += rs
            cells = [res["label"], pair_label(a, b)] + [fmt_ratio(r) for r in per_size] + [fmt_ratio(geomean(every))]
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def compact_summary_table(all_res):
    """One row per machine: geometric mean of each pair's ratio over all operations and sizes."""
    pairs = ratio_pairs(all_res[0]["contenders"])
    header = ["Runner", "CPU"] + [pair_label(a, b) for a, b in pairs]
    lines = [
        "| " + " | ".join(header) + " |",
        "|---|---|" + "---:|" * len(pairs),
    ]
    for res in all_res:
        cells = [res["label"], res["machine"]["cpu"]]
        for a, b in pairs:
            ratios = [mbps(res, a, op, size) / mbps(res, b, op, size)
                      for op in res["ops"] for size in res["sizes"]]
            cells.append(fmt_ratio(geomean(ratios)))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def legend(res):
    s = res["settings"]
    return (
        "Throughput in MB/s (10⁶ bytes per second); higher is better, and **bold** marks the fastest "
        "library in each row. An \"A vs B\" column shows how many times faster A is than B: above "
        "1.00× A is faster, below 1.00× A is slower. Each number is the median of %d interleaved "
        "rounds; each round takes the best of %d timed loops of at least %g s."
        % (s["rounds"], s["samples"], s["min_time"])
    )


def machine_section(res, level="##"):
    return "\n\n".join([
        "%s %s" % (level, machine_title(res)),
        machine_table(res),
        kat_line(res),
    ])
