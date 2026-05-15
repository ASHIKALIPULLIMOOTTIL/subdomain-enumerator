# 🔍 Subdomain Enumerator

A fast, multi-threaded subdomain enumeration tool that uses **Certificate Transparency logs (crt.sh)** as its primary source, with automatic fallback to **DNS brute-force** when crt.sh is unavailable. Fully containerised with Docker.

![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker)
![License](https://img.shields.io/badge/License-MIT-green)
![Platform](https://img.shields.io/badge/Platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey)

---

## 📋 Table of Contents

- [How It Works](#-how-it-works)
- [Features](#-features)
- [Project Structure](#-project-structure)
- [Quick Start (Docker)](#-quick-start-docker)
- [Run Without Docker](#-run-without-docker)
- [Usage & Flags](#-usage--flags)
- [Example Output](#-example-output)
- [crt.sh vs Brute-Force](#-crtsh-vs-brute-force)
- [Legal Disclaimer](#-legal-disclaimer)

---

## ⚙️ How It Works

```
Target domain
      │
      ▼
┌─────────────┐   success   ┌──────────────────┐
│   crt.sh    │ ──────────► │  DNS Resolution  │
│ (CT Logs)   │             │  (live check)    │
└─────────────┘             └──────────────────┘
      │ fail / timeout               │
      ▼                              ▼
┌─────────────┐             ┌──────────────────┐
│  Brute-     │ ──────────► │   Live Results   │
│  Force DNS  │             │   + Output File  │
└─────────────┘             └──────────────────┘
```

1. **crt.sh query** — Fetches all SSL/TLS certificates ever issued for `*.domain.com` from public Certificate Transparency logs. Reveals real subdomains passively with zero DNS noise.
2. **Retry logic** — If crt.sh returns a 502/timeout, retries up to 3 times with increasing backoff before falling back.
3. **DNS resolution** — Confirms which discovered names are currently live using concurrent DNS queries.
4. **Brute-force fallback** — If crt.sh is unavailable, or `--bruteforce` is passed, a wordlist is used to probe for additional subdomains.

---

## ✨ Features

- 🔐 **Passive recon** via Certificate Transparency (crt.sh) — no DNS noise
- 🔄 **Auto-retry** with exponential backoff on crt.sh failures (502, timeout, etc.)
- 🛡️ **Auto-fallback** to DNS brute-force if crt.sh is completely unreachable
- ⚡ **Multi-threaded** DNS resolution (configurable thread count)
- 🐳 **Dockerised** — runs identically on any machine with no dependency headaches
- 💾 **Output to file** — save results as a tab-separated report
- 🎨 **Coloured terminal output** with live progress indicator

---

## 📁 Project Structure

```
subdomain-enumerator/
├── enumerator.py     ← Main tool
├── Dockerfile        ← Container definition
├── requirements.txt  ← Python dependencies
├── wordlist.txt      ← Subdomain wordlist for brute-force
└── README.md
```

> `dnspython` is the only external dependency — installed automatically inside the Docker image.

---

## 🐳 Quick Start (Docker)

### 1. Clone the repository

```bash
git clone https://github.com/ASHIKALIPULIMOOTTIL/subdomain-enumerator.git
cd subdomain-enumerator
```

### 2. Build the image

```bash
docker build -t subenum .
```

### 3. Run it

```bash
# Default: crt.sh + DNS resolution
docker run subenum example.com

# Skip crt.sh and go straight to brute-force
docker run subenum example.com --no-crtsh

# Save results to your machine
mkdir results
docker run -v $(pwd)/results:/results subenum example.com -o /results/out.txt

# Use a custom wordlist from your host
docker run -v $(pwd)/my-wordlist.txt:/app/wordlist.txt subenum example.com
```

---

## 💻 Run Without Docker

```bash
pip install dnspython
python enumerator.py example.com -w ./wordlist.txt
```

> The default wordlist path inside Docker is `/app/wordlist.txt`. When running locally, pass `-w ./wordlist.txt` explicitly.

---

## 🚀 Usage & Flags

```
python enumerator.py <domain> [options]
```

| Flag | Default | Description |
|---|---|---|
| `domain` | *(required)* | Target domain, e.g. `example.com` |
| `-w / --wordlist` | `/app/wordlist.txt` | Path to brute-force wordlist |
| `-t / --threads` | `50` | Number of concurrent DNS threads |
| `-r / --records` | `A AAAA CNAME` | DNS record types to query |
| `-o / --output` | *(none)* | Save live results to a file |
| `--retries` | `3` | crt.sh retry attempts before fallback |
| `--bruteforce` | `False` | Run brute-force **in addition** to crt.sh |
| `--no-crtsh` | `False` | Skip crt.sh — brute-force only |
| `--no-resolve` | `False` | Skip DNS resolution — just list crt.sh names |

### Examples

```bash
# Passive only — list crt.sh names, skip DNS resolution
docker run subenum example.com --no-resolve

# crt.sh + brute-force combined for maximum coverage
docker run subenum example.com --bruteforce

# Skip crt.sh (useful if it's rate-limiting you)
docker run subenum example.com --no-crtsh

# More threads and specific record types
docker run subenum example.com -t 100 -r A CNAME MX

# Increase crt.sh retries before giving up
docker run subenum example.com --retries 5

# Save output to host
docker run -v $(pwd)/results:/results subenum example.com -o /results/out.txt
```

---

## 📺 Example Output

**Normal run (crt.sh succeeds):**

```
[*] Target  : example.com
[*] Started : 2026-05-15 10:30:00
────────────────────────────────────────────────────────────
[*] Querying crt.sh for *.example.com ...
[+] crt.sh returned 47 unique name(s)

[*] Resolving 47 name(s) with 50 threads ...
[+] LIVE  www.example.com        [A]     ->  93.184.216.34
[+] LIVE  api.example.com        [A]     ->  93.184.216.50
[+] LIVE  mail.example.com       [CNAME] ->  mailhost.example.com
[~] Resolving: 47/47  (100.0%)

────────────────────────────────────────────────────────────
[✓] Done. 31 live subdomain(s) confirmed.
```

**When crt.sh is down (auto-fallback):**

```
[!] crt.sh HTTP 502 (attempt 1/3)
[*] Retrying in 5s ...
[!] crt.sh HTTP 502 (attempt 2/3)
[*] Retrying in 10s ...
[!] crt.sh failed after 3 attempts. Will fall back to brute-force.
[!] crt.sh unavailable — running brute-force automatically ...
[*] Brute-force: 130 candidates
```

---

## 🆚 crt.sh vs Brute-Force

| | crt.sh (CT Logs) | DNS Brute-Force |
|---|---|---|
| **Finds real subdomains** | ✅ Always | ✅ Only if in wordlist |
| **Historical subdomains** | ✅ Yes | ❌ No |
| **Network noise** | ✅ None (1 HTTPS request) | ⚠️ Many DNS queries |
| **Speed** | ✅ Fast | ⚠️ Depends on threads |
| **Works when rate-limited** | ❌ Needs crt.sh up | ✅ Yes |

**Best strategy:** crt.sh first (passive, comprehensive), brute-force as a supplement — which is exactly what `--bruteforce` does.

---

## ⚠️ Legal Disclaimer

This tool is intended for **educational purposes** and **authorised security testing only**.

- Only use this tool against domains you **own** or have **explicit written permission** to test.
- Unauthorised subdomain enumeration may violate computer fraud laws in your jurisdiction.
- The author assumes no liability for misuse of this tool.

---

## 🛠️ Docker Cheat Sheet

```bash
# Build
docker build -t subenum .

# Run
docker run subenum example.com

# Run with output saved to host
docker run -v $(pwd)/results:/results subenum example.com -o /results/out.txt

# List the image
docker images subenum

# Remove the image
docker rmi subenum
```

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.
