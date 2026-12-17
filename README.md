# tgcrypto vs kuricrypt

How fast are the AES-256 libraries that Python Telegram clients use? Two tests, both run on
GitHub Actions (Ubuntu 24.04, Ubuntu 26.04 and Windows, all x86_64):

- **Encryption speed:** the libraries called directly, for every mode Telegram uses.
- **Kurigram upload and download:** real file transfers through Kurigram to a fake Telegram
  server on the same machine, with every combination of library on the client and on the
  server.

Libraries: [tgcrypto](https://pypi.org/project/TgCrypto/) 1.2.5 (C, used by Pyrogram),
[kuricrypt](https://pypi.org/project/kuricrypt/) 0.1.1 and 0.1.2 (Rust, used by Kurigram).

## Summary

<!-- bench-summary:start -->
No results yet: they appear here when the Benchmark workflow finishes.
<!-- bench-summary:end -->

<!-- e2e-summary:start -->
No results yet: they appear here when the Kurigram workflow finishes.
<!-- e2e-summary:end -->

All tables are written by the workflows after every successful run on `main`. GitHub-hosted
runners are shared virtual machines and their CPU can change from run to run, so compare
libraries within one run, not numbers across runs.

## Detailed results

### Encryption speed

<!-- bench-details:start -->
No results yet.
<!-- bench-details:end -->

### Kurigram upload and download

<!-- e2e-details:start -->
No results yet.
<!-- e2e-details:end -->

## What is measured

### Encryption speed

- **Operations:** IGE, CTR and CBC, each encrypt and decrypt, AES-256, through the six-call
  API all three libraries share (`ige256_*`, `ctr256_*`, `cbc256_*`).
- **Payload sizes:** 64 B (a small MTProto message), 1 KiB (a typical RPC call) and 8 MiB
  (bulk file transfer).
- **Method:** each library is installed from its published wheel into its own virtualenv
  on Python 3.11. Each runner does 5 rounds; in each round every library runs in a fresh
  process, in a rotating order. Within a round each figure is the best of 5 timed loops of
  at least 0.05 s, and the report gives the median over the rounds.
- **Correctness first:** before timing, every library must round-trip all three modes, give
  the same CTR output in chunks as in one call, and produce byte-identical ciphertext for
  fixed inputs. If they differ, the run fails.

### Kurigram upload and download

- **What runs:** [Kurigram](https://pypi.org/project/kurigram/) 2.2.28 uploads with
  `save_file()` and downloads with `get_file()`, 100 MiB per transfer, with the data in
  memory so the disk plays no part.
- **The fake server** ([`e2e/fake_server.py`](e2e/fake_server.py)) speaks just enough
  MTProto 2.0 for that, with real encryption and integrity checks in both directions. It
  uses Kurigram's own TL classes, so it speaks exactly the layer of the installed Kurigram.
  It runs on 127.0.0.1 only, and the client refuses any other address, so nothing ever
  reaches Telegram. There is no login: client and server share a made-up auth key.
- **Every pair:** each of the 3 libraries on the client against each of the 3 on the
  server, 9 pairs, plus one pair without encryption on either side. That pair shows
  Kurigram's own speed limit: how fast it would be if encryption were free.
- **Both connection types:** normal (`TCPAbridged`, AES-256-IGE on every message) and
  obfuscated (`TCPAbridgedO`, which adds AES-256-CTR over every byte).
- **Method:** each library gets its own virtualenv with Kurigram and that library only, and
  no uvloop, so every pair runs on the same event loop. Each runner does 5 rounds; each
  round starts one fake server per library and runs every pair in a fresh client process,
  in a rotating order. The report gives the median over the rounds, plus the CPU time
  that client and server used per MB.
- **Correctness:** before timing, a small and a big upload are downloaded back and
  compared. Every timed upload is checked against the server's SHA-256 of what it
  received, and every timed download against the expected bytes. Any mismatch, or any
  retry, reconnect or error in Kurigram's log, fails the run.
- **How to read it:** everything runs on one machine with no real network. The numbers
  show how fast Kurigram can go with each library, and how much CPU each one costs; on
  real Telegram, the network and Telegram's servers usually limit the speed first. The
  fake server is Python, slower than Telegram's servers, so the summary shows each
  client library against the fastest server library of the run.

## Run it

**On GitHub:** Actions → **Benchmark** (encryption speed) or **Kurigram upload and
download** → Run workflow. Each also runs when its own files change on `main`, and every
successful run on `main` commits its results to this README.

**Locally** (Python 3.10+; nothing else to install, the scripts create their virtualenvs):

```bash
python bench/run.py      # encryption speed: writes results/local/results.{json,md}
python e2e/run.py        # Kurigram upload/download: writes results-e2e/local/results.{json,md}
```

On Python versions that tgcrypto 1.2.5 has no wheel for (3.12 and later), add
`--allow-source-builds` so pip can compile it; you need a C compiler for that.

## Add a library or version

Add an entry to [`contenders.json`](contenders.json); both tests use it. `pip` is what goes
after `pip install`, and `module` is the name to import:

```json
{"name": "kuricrypt 0.1.3", "short": "kuri 0.1.3", "module": "kuricrypt", "pip": "kuricrypt==0.1.3"}
```

The first entry is the baseline that every other library is compared with. A version that
follows another version of the same module is also compared with that version.

## Files

| File | Purpose |
|---|---|
| `contenders.json` | libraries and versions to compare |
| `bench/run.py` | encryption speed: installs each library, runs the rounds, checks correctness, writes results |
| `bench/worker.py` | encryption speed: benchmarks one library in one process |
| `bench/report.py`, `bench/tables.py` | encryption speed: combines all runners and writes the README sections |
| `e2e/fake_server.py` | fake Telegram server for upload and download |
| `e2e/client.py` | Kurigram client: correctness checks and timed transfers |
| `e2e/run.py` | Kurigram test: virtualenvs, fake servers, every pair, rounds, results |
| `e2e/report.py`, `e2e/tables.py` | Kurigram test: combines all runners and writes the README sections |
| `.github/workflows/benchmark.yml` | runs the encryption speed test |
| `.github/workflows/e2e.yml` | runs the Kurigram upload and download test |
