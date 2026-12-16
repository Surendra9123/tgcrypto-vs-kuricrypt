# tgcrypto vs kuricrypt

Encryption and decryption speed of the AES-256 libraries used by Telegram MTProto
clients in Python, measured on GitHub Actions runners:

| Library | Version | Implementation |
|---|---|---|
| [tgcrypto](https://pypi.org/project/TgCrypto/) | 1.2.5 | C, software AES (Pyrogram) |
| [kuricrypt](https://pypi.org/project/kuricrypt/) | 0.1.1 | Rust (Kurigram) |
| [kuricrypt](https://pypi.org/project/kuricrypt/) | 0.1.2 | Rust (Kurigram) |

All three expose the same six functions (`ige256_*`, `ctr256_*` and `cbc256_*`,
each with encrypt and decrypt), so one harness benchmarks all of them.

## Results

The **Benchmark** workflow writes the results below after every successful run on
`main`, on Ubuntu 24.04, Ubuntu 26.04 and Windows (all x86_64). The same report is on
each run's page (Actions → Benchmark → Summary) and in its `RESULTS` artifact.

GitHub-hosted runners are shared virtual machines and their CPU model can change
between runs; the CPU used is printed with each table. Compare libraries within one
run, not numbers across runs.

<!-- results:start -->
No results yet: they appear here when the first run of the Benchmark workflow finishes.
<!-- results:end -->

## What is measured

- **Operations:** IGE, CTR and CBC, each encrypt and decrypt, AES-256.
- **Payload sizes:** 64 B (a small MTProto message), 1 KiB (a typical RPC call) and
  8 MiB (bulk file transfer).
- **Metric:** throughput in MB/s (10⁶ bytes per second) through the Python API, so
  per-call overhead counts, as it does for a real client.
- **Method:** each library is installed from its published wheel into its own
  virtualenv on Python 3.11. Each runner does 5 rounds; in each round every library
  runs in a fresh process, and the order rotates from round to round. Within a round
  each measurement is the best of 5 timed loops of at least 0.05 s, and the report
  gives the median over the rounds.
- **Correctness first:** before timing, every library must round-trip all three
  modes, give the same result for CTR in chunks as in one call, and produce
  byte-identical ciphertext for fixed inputs. If they differ, the run fails.

## Run it

**On GitHub:** Actions → Benchmark → Run workflow (you can change the number of
rounds). It also runs on every push to `main` that changes more than Markdown files.
Every successful run on `main` commits its results to this README.

**Locally** (needs only Python 3.10+; no other packages):

```bash
python bench/run.py                     # writes results/local/results.{json,md}
python bench/report.py results          # combines every results.json under results/
```

On Python versions that tgcrypto 1.2.5 has no wheel for (3.12 and later), add
`--allow-source-builds` so pip can compile it; you need a C compiler for that.

## Add a library or version

Add an entry to [`contenders.json`](contenders.json). `pip` is what goes after
`pip install`, and `module` is the name to import:

```json
{"name": "kuricrypt 0.1.3", "short": "kuri 0.1.3", "module": "kuricrypt", "pip": "kuricrypt==0.1.3"}
```

The first entry is the baseline that every other library is compared with. A
version that follows another version of the same module is also compared with
that version.

## Files

| File | Purpose |
|---|---|
| `contenders.json` | libraries and versions to compare |
| `bench/run.py` | installs each library in its own virtualenv, runs the rounds, checks correctness, and writes results |
| `bench/worker.py` | benchmarks one library in one process |
| `bench/report.py` | combines the results of all runners into one report and writes it into the README |
| `bench/tables.py` | markdown tables |
| `.github/workflows/benchmark.yml` | runs it on Ubuntu 24.04, Ubuntu 26.04 and Windows |
