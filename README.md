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
Run on 2026-12-16 18:23 UTC ([workflow run](https://github.com/Surendra9123/tgcrypto-vs-kuricrypt/actions/runs/49870692156)). Libraries: tgcrypto 1.2.5 (TgCrypto 1.2.5), kuricrypt 0.1.1 (kuricrypt 0.1.1), kuricrypt 0.1.2 (kuricrypt 0.1.2).

Throughput in MB/s (10⁶ bytes per second); higher is better, and **bold** marks the fastest library in each row. An "A vs B" column shows how many times faster A is than B: above 1.00× A is faster, below 1.00× A is slower. Each number is the median of 5 interleaved rounds; each round takes the best of 5 timed loops of at least 0.05 s.

### Summary

Geometric mean of the speed ratio over the six operations (IGE, CTR and CBC, encrypt and decrypt), per payload size and over all sizes.

| Runner | Comparison | 64 B | 1 KiB | 8 MiB | All sizes |
|---|---|---:|---:|---:|---:|
| ubuntu-24.04 | kuri 0.1.1 vs tg 1.2.5 | 2.62× | 6.30× | 7.25× | 4.93× |
| ubuntu-24.04 | kuri 0.1.2 vs tg 1.2.5 | 3.26× | 8.56× | 10.93× | 6.73× |
| ubuntu-24.04 | kuri 0.1.2 vs kuri 0.1.1 | 1.25× | 1.36× | 1.51× | 1.37× |
| ubuntu-26.04 | kuri 0.1.1 vs tg 1.2.5 | 2.71× | 6.43× | 7.28× | 5.03× |
| ubuntu-26.04 | kuri 0.1.2 vs tg 1.2.5 | 3.30× | 8.56× | 10.70× | 6.71× |
| ubuntu-26.04 | kuri 0.1.2 vs kuri 0.1.1 | 1.22× | 1.33× | 1.47× | 1.34× |
| windows-latest | kuri 0.1.1 vs tg 1.2.5 | 2.09× | 6.32× | 7.56× | 4.64× |
| windows-latest | kuri 0.1.2 vs tg 1.2.5 | 2.99× | 7.55× | 8.88× | 5.86× |
| windows-latest | kuri 0.1.2 vs kuri 0.1.1 | 1.43× | 1.19× | 1.17× | 1.26× |

### ubuntu-24.04: Intel(R) Xeon(R) 6975P-C (x86_64), Python 3.11.18

| Operation | Size | tgcrypto 1.2.5 | kuricrypt 0.1.1 | kuricrypt 0.1.2 | kuri 0.1.1 vs tg 1.2.5 | kuri 0.1.2 vs tg 1.2.5 | kuri 0.1.2 vs kuri 0.1.1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| IGE encrypt | 64 B | 131 | 344 | **493** | 2.63× | 3.76× | 1.43× |
| IGE encrypt | 1 KiB | 231 | 974 | **1034** | 4.22× | 4.48× | 1.06× |
| IGE encrypt | 8 MiB | 239 | 1028 | **1066** | 4.30× | 4.45× | 1.04× |
| IGE decrypt | 64 B | 116 | 345 | **478** | 2.96× | 4.11× | 1.39× |
| IGE decrypt | 1 KiB | 231 | 974 | **1031** | 4.22× | 4.46× | 1.06× |
| IGE decrypt | 8 MiB | 243 | 1029 | **1066** | 4.24× | 4.39× | 1.04× |
| CTR encrypt | 64 B | 101 | 243 | **273** | 2.40× | 2.70× | 1.13× |
| CTR encrypt | 1 KiB | 182 | 1529 | **3156** | 8.40× | 17.34× | 2.06× |
| CTR encrypt | 8 MiB | 187 | 1960 | **5696** | 10.50× | 30.50× | 2.91× |
| CTR decrypt | 64 B | 101 | 242 | **270** | 2.39× | 2.67× | 1.12× |
| CTR decrypt | 1 KiB | 181 | 1521 | **3134** | 8.38× | 17.27× | 2.06× |
| CTR decrypt | 8 MiB | 187 | 1961 | **5688** | 10.47× | 30.39× | 2.90× |
| CBC encrypt | 64 B | 124 | 311 | **379** | 2.51× | 3.06× | 1.22× |
| CBC encrypt | 1 KiB | 220 | 904 | **1008** | 4.10× | 4.57× | 1.11× |
| CBC encrypt | 8 MiB | 226 | 964 | **1084** | 4.26× | 4.79× | 1.12× |
| CBC decrypt | 64 B | 124 | 357 | **437** | 2.88× | 3.53× | 1.22× |
| CBC decrypt | 1 KiB | 269 | 3283 | **3868** | 12.19× | 14.36× | 1.18× |
| CBC decrypt | 8 MiB | 284 | 4807 | **5578** | 16.94× | 19.65× | 1.16× |

Correctness: ✅ every library passed the round-trip and CTR streaming checks and produced identical IGE, CBC and CTR ciphertext.

### ubuntu-26.04: Intel(R) Xeon(R) 6973P-C (x86_64), Python 3.11.18

| Operation | Size | tgcrypto 1.2.5 | kuricrypt 0.1.1 | kuricrypt 0.1.2 | kuri 0.1.1 vs tg 1.2.5 | kuri 0.1.2 vs tg 1.2.5 | kuri 0.1.2 vs kuri 0.1.1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| IGE encrypt | 64 B | 144 | 390 | **530** | 2.72× | 3.69× | 1.36× |
| IGE encrypt | 1 KiB | 251 | 1064 | **1126** | 4.23× | 4.48× | 1.06× |
| IGE encrypt | 8 MiB | 257 | 1110 | **1154** | 4.32× | 4.49× | 1.04× |
| IGE decrypt | 64 B | 127 | 387 | **520** | 3.04× | 4.09× | 1.34× |
| IGE decrypt | 1 KiB | 251 | 1064 | **1123** | 4.24× | 4.47× | 1.06× |
| IGE decrypt | 8 MiB | 264 | 1110 | **1154** | 4.20× | 4.36× | 1.04× |
| CTR encrypt | 64 B | 110 | 277 | **301** | 2.52× | 2.74× | 1.09× |
| CTR encrypt | 1 KiB | 197 | 1697 | **3384** | 8.62× | 17.19× | 1.99× |
| CTR encrypt | 8 MiB | 202 | 2100 | **5962** | 10.38× | 29.46× | 2.84× |
| CTR decrypt | 64 B | 110 | 277 | **302** | 2.52× | 2.75× | 1.09× |
| CTR decrypt | 1 KiB | 196 | 1698 | **3341** | 8.65× | 17.02× | 1.97× |
| CTR decrypt | 8 MiB | 202 | 2106 | **5965** | 10.44× | 29.57× | 2.83× |
| CBC encrypt | 64 B | 135 | 345 | **420** | 2.56× | 3.12× | 1.22× |
| CBC encrypt | 1 KiB | 239 | 986 | **1096** | 4.12× | 4.58× | 1.11× |
| CBC encrypt | 8 MiB | 243 | 1040 | **1173** | 4.27× | 4.82× | 1.13× |
| CBC decrypt | 64 B | 135 | 400 | **490** | 2.96× | 3.62× | 1.23× |
| CBC decrypt | 1 KiB | 292 | 3747 | **4268** | 12.84× | 14.62× | 1.14× |
| CBC decrypt | 8 MiB | 303 | 5372 | **5536** | 17.73× | 18.27× | 1.03× |

Correctness: ✅ every library passed the round-trip and CTR streaming checks and produced identical IGE, CBC and CTR ciphertext.

### windows-latest: AMD EPYC 7763 64-Core Processor (AMD64), Python 3.11.9

| Operation | Size | tgcrypto 1.2.5 | kuricrypt 0.1.1 | kuricrypt 0.1.2 | kuri 0.1.1 vs tg 1.2.5 | kuri 0.1.2 vs tg 1.2.5 | kuri 0.1.2 vs kuri 0.1.1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| IGE encrypt | 64 B | 80.4 | 187 | **360** | 2.33× | 4.49× | 1.92× |
| IGE encrypt | 1 KiB | 137 | 597 | **671** | 4.37× | 4.91× | 1.12× |
| IGE encrypt | 8 MiB | 135 | 633 | **653** | 4.68× | 4.83× | 1.03× |
| IGE decrypt | 64 B | 70.7 | 185 | **345** | 2.62× | 4.88× | 1.86× |
| IGE decrypt | 1 KiB | 136 | 594 | **669** | 4.38× | 4.93× | 1.13× |
| IGE decrypt | 8 MiB | 136 | 628 | **658** | 4.60× | 4.82× | 1.05× |
| CTR encrypt | 64 B | 67.8 | 122 | **142** | 1.80× | 2.09× | 1.16× |
| CTR encrypt | 1 KiB | 125 | 1220 | **1642** | 9.78× | 13.16× | 1.35× |
| CTR encrypt | 8 MiB | 128 | 1716 | **2463** | 13.41× | 19.26× | 1.44× |
| CTR decrypt | 64 B | 67.7 | 121 | **142** | 1.79× | 2.10× | 1.17× |
| CTR decrypt | 1 KiB | 125 | 1222 | **1646** | 9.80× | 13.20× | 1.35× |
| CTR decrypt | 8 MiB | 128 | 1718 | **2460** | 13.43× | 19.23× | 1.43× |
| CBC encrypt | 64 B | 88.0 | 162 | **203** | 1.85× | 2.31× | 1.25× |
| CBC encrypt | 1 KiB | 160 | 580 | **610** | 3.63× | 3.82× | 1.05× |
| CBC encrypt | 8 MiB | 160 | 633 | **660** | 3.96× | 4.13× | 1.04× |
| CBC decrypt | 64 B | 78.1 | 179 | **254** | 2.29× | 3.25× | 1.42× |
| CBC decrypt | 1 KiB | 176 | 1682 | **2030** | 9.56× | 11.54× | 1.21× |
| CBC decrypt | 8 MiB | 180 | 2190 | **2481** | 12.17× | 13.80× | 1.13× |

Correctness: ✅ every library passed the round-trip and CTR streaming checks and produced identical IGE, CBC and CTR ciphertext.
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
