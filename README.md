# tgcrypto vs kuricrypt

How fast are the AES-256 libraries that Python Telegram clients use? Two tests, both run on
GitHub Actions (Ubuntu 24.04, Ubuntu 26.04 and Windows, all x86_64):

- **Encryption speed:** the libraries called directly, for every mode Telegram uses.
- **Kurigram upload and download:** 4000 MiB file transfers through Kurigram to a fake
  Telegram server on the same machine, with every combination of library on the client and
  on the server, and again over three simulated networks with real-world delay and bandwidth.

Libraries: [tgcrypto](https://pypi.org/project/TgCrypto/) 1.2.5 (C, used by Pyrogram),
[kuricrypt](https://pypi.org/project/kuricrypt/) 0.1.1 and 0.1.2 (Rust, used by Kurigram).

## Summary

<!-- bench-summary:start -->
**Encryption speed** (the libraries called directly): how many times faster, as the geometric mean over IGE, CTR and CBC, encrypt and decrypt, at 64 B, 1 KiB and 8 MiB. Run on 2026-12-17 04:57 UTC ([workflow run](https://github.com/Surendra9123/tgcrypto-vs-kuricrypt/actions/runs/49979497239)).

| Runner | CPU | kuri 0.1.1 vs tg 1.2.5 | kuri 0.1.2 vs tg 1.2.5 | kuri 0.1.2 vs kuri 0.1.1 |
|---|---|---:|---:|---:|
| ubuntu-24.04 | Intel(R) Xeon(R) 6975P-C | 4.91× | 6.75× | 1.38× |
| ubuntu-26.04 | AMD EPYC 7763 64-Core Processor | 4.95× | 6.24× | 1.26× |
| windows-latest | AMD EPYC 9V74 80-Core Processor | 4.47× | 6.12× | 1.37× |
<!-- bench-summary:end -->

<!-- e2e-summary:start -->
**Kurigram upload and download**: 100 MiB through Kurigram 2.2.28 to a fake Telegram server on the same machine, in MB/s. Each client library runs against the server library that was fastest in that run, so the client library decides the speed, as it does against Telegram's real servers. In brackets: times faster than tgcrypto 1.2.5. Run on 2026-12-17 05:01 UTC ([workflow run](https://github.com/Surendra9123/tgcrypto-vs-kuricrypt/actions/runs/49979497160)).

| Runner | Connection | Server | Upload: tg 1.2.5 | Upload: kuri 0.1.1 | Upload: kuri 0.1.2 | Download: tg 1.2.5 | Download: kuri 0.1.1 | Download: kuri 0.1.2 |
|---|---|---|---:|---:|---:|---:|---:|---:|
| ubuntu-24.04 | normal | kuri 0.1.2 | 124 | 288 (2.32×) | **293 (2.36×)** | 120 | 272 (2.27×) | **274 (2.29×)** |
| ubuntu-24.04 | obfuscated | kuri 0.1.2 | 63.5 | 234 (3.68×) | **242 (3.82×)** | 60.9 | 235 (3.86×) | **244 (4.01×)** |
| ubuntu-26.04 | normal | kuri 0.1.2 | 132 | **297 (2.24×)** | 296 (2.24×) | 129 | **291 (2.26×)** | 290 (2.25×) |
| ubuntu-26.04 | obfuscated | kuri 0.1.2 | 68.0 | **247 (3.63×)** | 247 (3.62×) | 65.3 | 245 (3.74×) | **254 (3.89×)** |
| windows-latest | normal | kuri 0.1.1 | 184 | 363 (1.98×) | **369 (2.01×)** | 163 | 308 (1.89×) | **310 (1.90×)** |
| windows-latest | obfuscated | kuri 0.1.2 | 97.4 | 298 (3.06×) | **301 (3.09×)** | 85.8 | 271 (3.16×) | **280 (3.27×)** |
<!-- e2e-summary:end -->

All tables are written by the workflows after every successful run on `main`. GitHub-hosted
runners are shared virtual machines and their CPU can change from run to run, so compare
libraries within one run, not numbers across runs.

## Detailed results

### Encryption speed

<!-- bench-details:start -->
Run on 2026-12-17 04:57 UTC ([workflow run](https://github.com/Surendra9123/tgcrypto-vs-kuricrypt/actions/runs/49979497239)). Libraries: tgcrypto 1.2.5 (TgCrypto 1.2.5), kuricrypt 0.1.1 (kuricrypt 0.1.1), kuricrypt 0.1.2 (kuricrypt 0.1.2).

Throughput in MB/s (10⁶ bytes per second); higher is better, and **bold** marks the fastest library in each row. An "A vs B" column shows how many times faster A is than B: above 1.00× A is faster, below 1.00× A is slower. Each number is the median of 5 interleaved rounds; each round takes the best of 5 timed loops of at least 0.05 s.

#### By payload size

Geometric mean of the speed ratio over the six operations (IGE, CTR and CBC, encrypt and decrypt), per payload size and over all sizes.

| Runner | Comparison | 64 B | 1 KiB | 8 MiB | All sizes |
|---|---|---:|---:|---:|---:|
| ubuntu-24.04 | kuri 0.1.1 vs tg 1.2.5 | 2.61× | 6.34× | 7.15× | 4.91× |
| ubuntu-24.04 | kuri 0.1.2 vs tg 1.2.5 | 3.26× | 8.62× | 10.95× | 6.75× |
| ubuntu-24.04 | kuri 0.1.2 vs kuri 0.1.1 | 1.25× | 1.36× | 1.53× | 1.38× |
| ubuntu-26.04 | kuri 0.1.1 vs tg 1.2.5 | 2.52× | 6.05× | 7.98× | 4.95× |
| ubuntu-26.04 | kuri 0.1.2 vs tg 1.2.5 | 3.26× | 7.44× | 9.99× | 6.24× |
| ubuntu-26.04 | kuri 0.1.2 vs kuri 0.1.1 | 1.30× | 1.23× | 1.25× | 1.26× |
| windows-latest | kuri 0.1.1 vs tg 1.2.5 | 2.16× | 6.12× | 6.77× | 4.47× |
| windows-latest | kuri 0.1.2 vs tg 1.2.5 | 2.88× | 8.13× | 9.77× | 6.12× |
| windows-latest | kuri 0.1.2 vs kuri 0.1.1 | 1.34× | 1.33× | 1.44× | 1.37× |

#### ubuntu-24.04: Intel(R) Xeon(R) 6975P-C (x86_64), Python 3.11.18

| Operation | Size | tgcrypto 1.2.5 | kuricrypt 0.1.1 | kuricrypt 0.1.2 | kuri 0.1.1 vs tg 1.2.5 | kuri 0.1.2 vs tg 1.2.5 | kuri 0.1.2 vs kuri 0.1.1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| IGE encrypt | 64 B | 131 | 342 | **491** | 2.60× | 3.74× | 1.43× |
| IGE encrypt | 1 KiB | 231 | 979 | **1042** | 4.23× | 4.50× | 1.06× |
| IGE encrypt | 8 MiB | 242 | 1032 | **1071** | 4.27× | 4.43× | 1.04× |
| IGE decrypt | 64 B | 117 | 344 | **479** | 2.94× | 4.09× | 1.39× |
| IGE decrypt | 1 KiB | 231 | 981 | **1037** | 4.24× | 4.49× | 1.06× |
| IGE decrypt | 8 MiB | 246 | 1028 | **1069** | 4.19× | 4.35× | 1.04× |
| CTR encrypt | 64 B | 102 | 243 | **275** | 2.39× | 2.70× | 1.13× |
| CTR encrypt | 1 KiB | 182 | 1522 | **3165** | 8.37× | 17.41× | 2.08× |
| CTR encrypt | 8 MiB | 189 | 1942 | **5668** | 10.25× | 29.91× | 2.92× |
| CTR decrypt | 64 B | 101 | 242 | **273** | 2.39× | 2.69× | 1.13× |
| CTR decrypt | 1 KiB | 182 | 1520 | **3140** | 8.34× | 17.24× | 2.07× |
| CTR decrypt | 8 MiB | 190 | 1945 | **5676** | 10.25× | 29.91× | 2.92× |
| CBC encrypt | 64 B | 124 | 311 | **382** | 2.51× | 3.08× | 1.23× |
| CBC encrypt | 1 KiB | 221 | 908 | **1014** | 4.12× | 4.60× | 1.12× |
| CBC encrypt | 8 MiB | 229 | 968 | **1089** | 4.22× | 4.75× | 1.13× |
| CBC decrypt | 64 B | 124 | 357 | **438** | 2.89× | 3.54× | 1.23× |
| CBC decrypt | 1 KiB | 269 | 3375 | **3957** | 12.54× | 14.71× | 1.17× |
| CBC decrypt | 8 MiB | 287 | 4832 | **6019** | 16.86× | 21.01× | 1.25× |

Correctness: ✅ every library passed the round-trip and CTR streaming checks and produced identical IGE, CBC and CTR ciphertext.

#### ubuntu-26.04: AMD EPYC 7763 64-Core Processor (x86_64), Python 3.11.18

| Operation | Size | tgcrypto 1.2.5 | kuricrypt 0.1.1 | kuricrypt 0.1.2 | kuri 0.1.1 vs tg 1.2.5 | kuri 0.1.2 vs tg 1.2.5 | kuri 0.1.2 vs kuri 0.1.1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| IGE encrypt | 64 B | 105 | 261 | **412** | 2.49× | 3.92× | 1.58× |
| IGE encrypt | 1 KiB | 174 | 638 | **691** | 3.66× | 3.96× | 1.08× |
| IGE encrypt | 8 MiB | 181 | 708 | **722** | 3.92× | 4.00× | 1.02× |
| IGE decrypt | 64 B | 89.0 | 254 | **382** | 2.85× | 4.30× | 1.51× |
| IGE decrypt | 1 KiB | 172 | 635 | **685** | 3.70× | 3.99× | 1.08× |
| IGE decrypt | 8 MiB | 181 | 705 | **724** | 3.89× | 3.99× | 1.03× |
| CTR encrypt | 64 B | 78.8 | 184 | **205** | 2.34× | 2.60× | 1.11× |
| CTR encrypt | 1 KiB | 136 | 1538 | **2128** | 11.31× | 15.64× | 1.38× |
| CTR encrypt | 8 MiB | 141 | 2527 | **4044** | 17.90× | 28.64× | 1.60× |
| CTR decrypt | 64 B | 79.0 | 181 | **209** | 2.29× | 2.64× | 1.15× |
| CTR decrypt | 1 KiB | 136 | 1526 | **2127** | 11.22× | 15.64× | 1.39× |
| CTR decrypt | 8 MiB | 141 | 2574 | **4063** | 18.23× | 28.77× | 1.58× |
| CBC encrypt | 64 B | 106 | 224 | **293** | 2.11× | 2.76× | 1.31× |
| CBC encrypt | 1 KiB | 181 | 482 | **661** | 2.66× | 3.65× | 1.37× |
| CBC encrypt | 8 MiB | 186 | 528 | **729** | 2.83× | 3.91× | 1.38× |
| CBC decrypt | 64 B | 94.5 | 301 | **359** | 3.18× | 3.80× | 1.19× |
| CBC decrypt | 1 KiB | 199 | 2144 | **2399** | 10.75× | 12.03× | 1.12× |
| CBC decrypt | 8 MiB | 210 | 3844 | **4067** | 18.32× | 19.39× | 1.06× |

Correctness: ✅ every library passed the round-trip and CTR streaming checks and produced identical IGE, CBC and CTR ciphertext.

#### windows-latest: AMD EPYC 9V74 80-Core Processor (AMD64), Python 3.11.9

| Operation | Size | tgcrypto 1.2.5 | kuricrypt 0.1.1 | kuricrypt 0.1.2 | kuri 0.1.1 vs tg 1.2.5 | kuri 0.1.2 vs tg 1.2.5 | kuri 0.1.2 vs kuri 0.1.1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| IGE encrypt | 64 B | 106 | 249 | **441** | 2.35× | 4.18× | 1.77× |
| IGE encrypt | 1 KiB | 171 | 729 | **791** | 4.27× | 4.64× | 1.08× |
| IGE encrypt | 8 MiB | 165 | 722 | **761** | 4.37× | 4.61× | 1.05× |
| IGE decrypt | 64 B | 92.4 | 247 | **418** | 2.68× | 4.53× | 1.69× |
| IGE decrypt | 1 KiB | 169 | 727 | **787** | 4.30× | 4.66× | 1.08× |
| IGE decrypt | 8 MiB | 166 | 723 | **761** | 4.34× | 4.57× | 1.05× |
| CTR encrypt | 64 B | 87.4 | 159 | **175** | 1.82× | 2.00× | 1.10× |
| CTR encrypt | 1 KiB | 155 | 1221 | **2379** | 7.89× | 15.38× | 1.95× |
| CTR encrypt | 8 MiB | 156 | 1487 | **3672** | 9.55× | 23.57× | 2.47× |
| CTR decrypt | 64 B | 87.3 | 159 | **175** | 1.82× | 2.01× | 1.11× |
| CTR decrypt | 1 KiB | 155 | 1217 | **2386** | 7.87× | 15.42× | 1.96× |
| CTR decrypt | 8 MiB | 156 | 1476 | **3675** | 9.47× | 23.58× | 2.49× |
| CBC encrypt | 64 B | 110 | 215 | **266** | 1.96× | 2.42× | 1.24× |
| CBC encrypt | 1 KiB | 186 | 711 | **749** | 3.82× | 4.03× | 1.05× |
| CBC encrypt | 8 MiB | 184 | 731 | **775** | 3.97× | 4.21× | 1.06× |
| CBC decrypt | 64 B | 100 | 248 | **314** | 2.48× | 3.13× | 1.26× |
| CBC decrypt | 1 KiB | 210 | 2521 | **2932** | 12.02× | 13.99× | 1.16× |
| CBC decrypt | 8 MiB | 212 | 2985 | **3736** | 14.11× | 17.66× | 1.25× |

Correctness: ✅ every library passed the round-trip and CTR streaming checks and produced identical IGE, CBC and CTR ciphertext.
<!-- bench-details:end -->

### Kurigram upload and download

<!-- e2e-details:start -->
Run on 2026-12-17 05:01 UTC ([workflow run](https://github.com/Surendra9123/tgcrypto-vs-kuricrypt/actions/runs/49979497160)). Libraries: tgcrypto 1.2.5 (1.2.5), kuricrypt 0.1.1 (0.1.1), kuricrypt 0.1.2 (0.1.2).

Each timed transfer moves 100 MiB through Kurigram 2.2.28 (`save_file()` for upload, `get_file()` for download, data in memory) to a fake Telegram server on the same machine. Speed in MB/s (10⁶ bytes per second), higher is better; **bold** is the fastest client library for that server library. Each number is the median of 5 rounds; the pairs run in a rotating order, one fresh client process each.

#### ubuntu-24.04: AMD EPYC 9V74 80-Core Processor (x86_64), Python 3.11.18

**Normal connection (TCPAbridged: AES-256-IGE)**, MB/s

| Client ↓ · server → | Upload: tg 1.2.5 | Upload: kuri 0.1.1 | Upload: kuri 0.1.2 | Download: tg 1.2.5 | Download: kuri 0.1.1 | Download: kuri 0.1.2 |
|---|---:|---:|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 123 | 125 | 124 | 118 | 119 | 120 |
| kuricrypt 0.1.1 | **130** | 283 | 288 | **123** | **275** | 272 |
| kuricrypt 0.1.2 | 130 | **287** | **293** | 122 | 275 | **274** |

No encryption on either side (reference for Kurigram's own speed limit): upload 475 MB/s, download 439 MB/s.

**Obfuscated connection (TCPAbridgedO: AES-256-IGE plus AES-256-CTR on every byte)**, MB/s

| Client ↓ · server → | Upload: tg 1.2.5 | Upload: kuri 0.1.1 | Upload: kuri 0.1.2 | Download: tg 1.2.5 | Download: kuri 0.1.1 | Download: kuri 0.1.2 |
|---|---:|---:|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 60.3 | 63.7 | 63.5 | 60.2 | 60.6 | 60.9 |
| kuricrypt 0.1.1 | 63.7 | 232 | 234 | **62.3** | 233 | 235 |
| kuricrypt 0.1.2 | **63.9** | **235** | **242** | 62.0 | **234** | **244** |

No encryption on either side (reference for Kurigram's own speed limit): upload 442 MB/s, download 408 MB/s.

**CPU time in ms per MB**, normal connection (lower is better)

| Library on both sides | Client: upload | Client: download | Server: upload | Server: download |
|---|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 8.70 | 9.31 | 8.04 | 7.72 |
| kuricrypt 0.1.1 | 4.07 | 4.52 | 3.45 | 3.05 |
| kuricrypt 0.1.2 | 4.04 | 4.58 | 3.42 | 3.10 |
| no encryption | 2.55 | 3.02 | 2.37 | 1.48 |

Correctness: ✅ every upload and download, timed or not, arrived byte-identical.

#### ubuntu-26.04: AMD EPYC 7763 64-Core Processor (x86_64), Python 3.11.18

**Normal connection (TCPAbridged: AES-256-IGE)**, MB/s

| Client ↓ · server → | Upload: tg 1.2.5 | Upload: kuri 0.1.1 | Upload: kuri 0.1.2 | Download: tg 1.2.5 | Download: kuri 0.1.1 | Download: kuri 0.1.2 |
|---|---:|---:|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 125 | 131 | 132 | 125 | 129 | 129 |
| kuricrypt 0.1.1 | **140** | **298** | **297** | **128** | 286 | **291** |
| kuricrypt 0.1.2 | 139 | 290 | 296 | 124 | **287** | 290 |

No encryption on either side (reference for Kurigram's own speed limit): upload 480 MB/s, download 414 MB/s.

**Obfuscated connection (TCPAbridgedO: AES-256-IGE plus AES-256-CTR on every byte)**, MB/s

| Client ↓ · server → | Upload: tg 1.2.5 | Upload: kuri 0.1.1 | Upload: kuri 0.1.2 | Download: tg 1.2.5 | Download: kuri 0.1.1 | Download: kuri 0.1.2 |
|---|---:|---:|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 63.4 | 67.8 | 68.0 | 63.4 | 64.7 | 65.3 |
| kuricrypt 0.1.1 | 68.1 | **241** | **247** | 65.4 | 243 | 245 |
| kuricrypt 0.1.2 | **68.7** | 238 | 247 | **65.7** | **246** | **254** |

No encryption on either side (reference for Kurigram's own speed limit): upload 417 MB/s, download 372 MB/s.

**CPU time in ms per MB**, normal connection (lower is better)

| Library on both sides | Client: upload | Client: download | Server: upload | Server: download |
|---|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 8.67 | 9.18 | 7.75 | 7.42 |
| kuricrypt 0.1.1 | 3.93 | 4.42 | 3.29 | 3.00 |
| kuricrypt 0.1.2 | 3.97 | 4.39 | 3.32 | 2.97 |
| no encryption | 2.54 | 3.13 | 2.30 | 1.50 |

Correctness: ✅ every upload and download, timed or not, arrived byte-identical.

#### windows-latest: AMD EPYC 9V45 96-Core Processor (AMD64), Python 3.11.9

**Normal connection (TCPAbridged: AES-256-IGE)**, MB/s

| Client ↓ · server → | Upload: tg 1.2.5 | Upload: kuri 0.1.1 | Upload: kuri 0.1.2 | Download: tg 1.2.5 | Download: kuri 0.1.1 | Download: kuri 0.1.2 |
|---|---:|---:|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 175 | 184 | 185 | 155 | 163 | 162 |
| kuricrypt 0.1.1 | **205** | 363 | **364** | 160 | 308 | **310** |
| kuricrypt 0.1.2 | 205 | **369** | 360 | **161** | **310** | 291 |

No encryption on either side (reference for Kurigram's own speed limit): upload 585 MB/s, download 416 MB/s.

**Obfuscated connection (TCPAbridgedO: AES-256-IGE plus AES-256-CTR on every byte)**, MB/s

| Client ↓ · server → | Upload: tg 1.2.5 | Upload: kuri 0.1.1 | Upload: kuri 0.1.2 | Download: tg 1.2.5 | Download: kuri 0.1.1 | Download: kuri 0.1.2 |
|---|---:|---:|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 88.9 | 95.2 | 97.4 | 84.0 | 85.6 | 85.8 |
| kuricrypt 0.1.1 | 100.0 | 293 | 298 | 85.0 | 252 | 271 |
| kuricrypt 0.1.2 | **101** | **304** | **301** | **86.1** | **254** | **280** |

No encryption on either side (reference for Kurigram's own speed limit): upload 488 MB/s, download 416 MB/s.

**CPU time in ms per MB**, normal connection (lower is better)

| Library on both sides | Client: upload | Client: download | Server: upload | Server: download |
|---|---:|---:|---:|---:|
| tgcrypto 1.2.5 | 6.11 | 7.30 | 5.36 | 6.26 |
| kuricrypt 0.1.1 | 2.98 | 4.32 | 2.53 | 3.13 |
| kuricrypt 0.1.2 | 2.98 | 4.02 | 2.68 | 2.98 |
| no encryption | 2.09 | 2.98 | 1.49 | 1.79 |

Correctness: ✅ every upload and download, timed or not, arrived byte-identical.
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
  `save_file()` and downloads with `get_file()`, **4000 MiB per transfer**, the largest file
  Kurigram accepts. One long transfer shows the speed a session keeps up, not a short burst:
  the report gives the average speed over the whole transfer, and the speed in each fifth
  of it.
- **Premium flag:** Kurigram refuses uploads over 2000 MiB unless the account is Premium.
  The client does not log in, so it sets that flag itself (`client.me`); nothing else uses it.
- **Test data:** the file is made of 64 random blocks repeated in a fixed order
  ([`e2e/pattern.py`](e2e/pattern.py)), 512 KiB blocks for uploads and 1 MiB for downloads,
  Kurigram's own part sizes. Both sides build the same blocks from a seed, so a 4000 MiB
  transfer needs neither a file on disk nor 4000 MiB of memory, and every byte can still be
  checked as it arrives.
- **The fake server** ([`e2e/fake_server.py`](e2e/fake_server.py)) speaks just enough
  MTProto 2.0 for that, with real encryption and integrity checks in both directions. It
  uses Kurigram's own TL classes, so it speaks exactly the layer of the installed Kurigram.
  It runs on 127.0.0.1 only, and the client refuses any other address, so nothing ever
  reaches Telegram. There is no login: client and server share a made-up auth key.
- **No network limits** (Ubuntu 24.04, Ubuntu 26.04 and Windows): each of the 3 libraries
  on the client against each of the 3 on the server, 9 pairs, plus one pair without
  encryption on either side, which shows Kurigram's own speed limit: how fast it would be
  if encryption were free. Both connection types: normal (`TCPAbridged`, AES-256-IGE on
  every message) and obfuscated (`TCPAbridgedO`, which adds AES-256-CTR over every byte).
  2 rounds; the report gives the average.
- **Realistic networks** (Ubuntu 24.04, as it needs Linux's `netem`): the loopback interface
  gets a round-trip delay, a bandwidth cap and the internet's usual MTU of 1500 bytes. A
  ping checks the delay before the transfers start, and everything is reset at the end.

  | Profile | Round trip | Bandwidth | Like |
  |---|---:|---:|---|
  | Near data centre | 20 ms | 1 Gbit/s | a server in the same region as the Telegram data centre |
  | Home broadband | 50 ms | 200 Mbit/s | a good home connection |
  | Far data centre | 200 ms | 1 Gbit/s | a server on another continent |

  Each client library runs against the kuricrypt 0.1.2 server on the normal connection,
  plus the pair without encryption, one transfer each way. Packet loss and jitter are left
  out on purpose: Kurigram sends everything over one TCP connection, and random loss makes
  its speed swing from run to run far more than the libraries differ, while netem's jitter
  reorders packets, which real links rarely do.
- **Method:** each library gets its own virtualenv with Kurigram and that library only, and
  no uvloop, so every pair runs on the same event loop. Each round starts one fake server
  per server library and runs every pair in a fresh client process, in a rotating order.
  The report also gives the CPU time that client and server used per MB.
- **Correctness:** before timing, a 1 MiB and a 12 MiB file of random bytes are uploaded,
  downloaded back and compared. In the timed transfers the server compares every upload
  part with the expected block and then confirms it received every part, and the client
  compares every download chunk. Any mismatch, or any retry, reconnect or error in
  Kurigram's log, fails the run.
- **How to read it:** without network limits, the numbers show how fast Kurigram can go
  with each library and how much CPU each one costs. The fake server is Python, slower than
  Telegram's servers, so the summary shows each client library against the fastest server
  library of the run. On a slow network the network is the limit, and so is Kurigram
  itself: it keeps at most 4 upload parts of 512 KiB and 8 download chunks of 1 MiB in
  flight, which caps the speed when the round trip is long. There the libraries reach about
  the same speed, and the difference shows as client CPU time instead.

## Run it

**On GitHub:** Actions → **Benchmark** (encryption speed) or **Kurigram upload and
download** → Run workflow. Each also runs when its own files change on `main`, and every
successful run on `main` commits its results to this README.

**Locally** (Python 3.10+; nothing else to install, the scripts create their virtualenvs):

```bash
python bench/run.py                        # encryption speed: writes results/local/
python e2e/run.py --size 100MiB            # Kurigram, no network limits: writes results-e2e/local/
python e2e/run.py --profile home --size 1GiB   # Kurigram over a simulated home connection (Linux, sudo)
```

`e2e/run.py` defaults to 4000 MiB per transfer, as on GitHub; with every pair, both
connection types and 2 rounds that moves about 335 GB and takes around an hour, so pass
a smaller `--size` for a quick look. The network profiles change the loopback interface with
`sudo tc` and `sudo ip link` and undo it when they end.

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
| `e2e/pattern.py` | test data both sides can build and check piece by piece |
| `e2e/client.py` | Kurigram client: correctness checks and timed transfers |
| `e2e/run.py` | Kurigram test: virtualenvs, network profiles, fake servers, pairs, rounds, results |
| `e2e/report.py`, `e2e/tables.py` | Kurigram test: combines all runners and writes the README sections |
| `.github/workflows/benchmark.yml` | runs the encryption speed test |
| `.github/workflows/e2e.yml` | runs the Kurigram upload and download test |
