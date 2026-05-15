#!/usr/bin/env python3

import dns.resolver
import argparse
import sys
import os
import json
import time
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

# ── colours ───────────────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
RESET  = "\033[0m"
BOLD   = "\033[1m"

BANNER = f"""{CYAN}{BOLD}
 ____        _       _____
/ ___| _   _| |__   | ____|_ __  _   _ _ __ ___
\\___ \\| | | | '_ \\  |  _| | '_ \\| | | | '_ ` _ \\\\
 ___) | |_| | |_) | | |___| | | | |_| | | | | | |
|____/ \\__,_|_.__/  |_____|_| |_|\\__,_|_| |_| |_|

   Subdomain Enumerator  |  crt.sh + DNS  |  Dockerised
{RESET}"""


# ─────────────────────────────────────────────────────────────────────────────
#  crt.sh  (Certificate Transparency)  —  with retry + full error handling
# ─────────────────────────────────────────────────────────────────────────────

def fetch_crtsh(domain: str, retries: int = 3, backoff: float = 5.0) -> list[str]:
    """
    Query crt.sh for all certificates issued for *.<domain>.
    Retries up to `retries` times on transient errors (502, timeout, etc.).
    Returns a deduplicated sorted list, or [] on failure.
    """
    url = f"https://crt.sh/?q=%25.{domain}&output=json"
    print(f"{CYAN}[*] Querying crt.sh for *.{domain} ...{RESET}")

    for attempt in range(1, retries + 1):
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "SubdomainEnumerator/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8", errors="replace")

            if not raw.strip():
                print(f"{YELLOW}[!] crt.sh returned empty response (attempt {attempt}/{retries}){RESET}")
                raise ValueError("empty response")

            data = json.loads(raw)
            subdomains: set[str] = set()
            for entry in data:
                for name in entry.get("name_value", "").splitlines():
                    name = name.strip().lower()
                    if name.startswith("*"):
                        name = name.lstrip("*.").strip()
                    if name.endswith(f".{domain}") or name == domain:
                        subdomains.add(name)

            result = sorted(subdomains)
            print(f"{GREEN}[+] crt.sh returned {len(result)} unique name(s){RESET}")
            return result

        # ── HTTP-level errors (502, 503, 429, …) ──────────────────────────────
        except urllib.error.HTTPError as e:
            print(f"{YELLOW}[!] crt.sh HTTP {e.code} (attempt {attempt}/{retries}){RESET}")

        # ── Network / DNS errors ───────────────────────────────────────────────
        except urllib.error.URLError as e:
            print(f"{YELLOW}[!] crt.sh network error: {e.reason} (attempt {attempt}/{retries}){RESET}")

        # ── Read timeout (catches both socket.timeout and TimeoutError) ────────
        except (TimeoutError, OSError) as e:
            print(f"{YELLOW}[!] crt.sh timed out: {type(e).__name__} (attempt {attempt}/{retries}){RESET}")

        # ── Bad JSON ───────────────────────────────────────────────────────────
        except (json.JSONDecodeError, ValueError) as e:
            print(f"{YELLOW}[!] crt.sh bad response: {e} (attempt {attempt}/{retries}){RESET}")

        # ── Any other unexpected error ─────────────────────────────────────────
        except Exception as e:
            print(f"{YELLOW}[!] crt.sh unexpected error: {type(e).__name__}: {e} (attempt {attempt}/{retries}){RESET}")

        if attempt < retries:
            wait = backoff * attempt
            print(f"{CYAN}[*] Retrying in {wait:.0f}s ...{RESET}")
            time.sleep(wait)

    print(f"{RED}[!] crt.sh failed after {retries} attempts. Will fall back to brute-force.{RESET}")
    return []


# ─────────────────────────────────────────────────────────────────────────────
#  DNS resolution
# ─────────────────────────────────────────────────────────────────────────────

def resolve_fqdn(fqdn: str, record_types: list[str]) -> dict | None:
    resolver = dns.resolver.Resolver()
    resolver.timeout = 2
    resolver.lifetime = 2
    for rtype in record_types:
        try:
            answers = resolver.resolve(fqdn, rtype)
            return {"fqdn": fqdn, "type": rtype, "records": [str(r) for r in answers]}
        except Exception:
            continue
    return None


def resolve_batch(fqdns: list[str], threads: int, record_types: list[str]) -> list[dict]:
    """Resolve a list of FQDNs concurrently, printing live hits."""
    found: list[dict] = []
    total = len(fqdns)
    print(f"{CYAN}[*] Resolving {total} name(s) with {threads} threads ...{RESET}")

    with ThreadPoolExecutor(max_workers=threads) as ex:
        futures = {ex.submit(resolve_fqdn, fqdn, record_types): fqdn for fqdn in fqdns}
        done = 0
        for future in as_completed(futures):
            done += 1
            try:
                result = future.result()
            except Exception:
                result = None
            if done % 20 == 0 or done == total:
                pct = (done / total) * 100
                print(f"\r{YELLOW}[~] Resolving: {done}/{total}  ({pct:.1f}%){RESET}",
                      end="", flush=True)
            if result:
                print(f"\n{GREEN}[+] LIVE  {BOLD}{result['fqdn']}{RESET}"
                      f"  [{result['type']}]  ->  {', '.join(result['records'])}")
                found.append(result)

    print()
    return found


# ─────────────────────────────────────────────────────────────────────────────
#  DNS brute-force
# ─────────────────────────────────────────────────────────────────────────────

def load_wordlist(path: str) -> list[str]:
    if not os.path.isfile(path):
        print(f"{RED}[!] Wordlist not found: {path}{RESET}")
        sys.exit(1)
    with open(path) as f:
        return [l.strip() for l in f if l.strip() and not l.startswith("#")]


def bruteforce(
    domain: str,
    wordlist: list[str],
    threads: int,
    record_types: list[str],
    already_known: set[str],
) -> list[dict]:
    candidates = [
        f"{w}.{domain}" for w in wordlist
        if f"{w}.{domain}" not in already_known
    ]
    if not candidates:
        print(f"{YELLOW}[!] All wordlist entries already found by crt.sh — skipping brute-force.{RESET}")
        return []
    print(f"{CYAN}[*] Brute-force: {len(candidates)} candidates{RESET}")
    return resolve_batch(candidates, threads, record_types)


# ─────────────────────────────────────────────────────────────────────────────
#  Output
# ─────────────────────────────────────────────────────────────────────────────

def save_results(found: list[dict], path: str, domain: str) -> None:
    with open(path, "w") as f:
        f.write(f"# Subdomain Enumeration Results\n")
        f.write(f"# Target : {domain}\n")
        f.write(f"# Date   : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"# Total  : {len(found)}\n\n")
        for r in found:
            f.write(f"{r['fqdn']}\t{r['type']}\t{', '.join(r['records'])}\n")
    print(f"{CYAN}[*] Results saved -> {path}{RESET}")


# ─────────────────────────────────────────────────────────────────────────────
#  Entry point
# ─────────────────────────────────────────────────────────────────────────────

def main() -> None:
    print(BANNER)

    parser = argparse.ArgumentParser(
        description="Subdomain enumerator: crt.sh (Certificate Transparency) + DNS brute-force fallback",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  # crt.sh first, auto-fallback to brute-force if it fails
  python enumerator.py example.com

  # force brute-force even if crt.sh succeeds
  python enumerator.py example.com --bruteforce

  # skip DNS resolution, just list crt.sh names
  python enumerator.py example.com --no-resolve

  # skip crt.sh entirely, brute-force only
  python enumerator.py example.com --no-crtsh

  # save results to file
  python enumerator.py example.com -o results.txt
        """,
    )
    parser.add_argument("domain",
                        help="Target domain (e.g. example.com)")
    parser.add_argument("-w", "--wordlist",   default="/app/wordlist.txt",
                        help="Wordlist path (default: /app/wordlist.txt)")
    parser.add_argument("-t", "--threads",    type=int, default=50,
                        help="Concurrent DNS threads (default: 50)")
    parser.add_argument("-r", "--records",    nargs="+", default=["A", "AAAA", "CNAME"],
                        help="DNS record types (default: A AAAA CNAME)")
    parser.add_argument("-o", "--output",     default=None,
                        help="Save results to file")
    parser.add_argument("--retries",          type=int, default=3,
                        help="crt.sh retry attempts (default: 3)")
    parser.add_argument("--bruteforce",       action="store_true",
                        help="Also run brute-force after crt.sh")
    parser.add_argument("--no-resolve",       action="store_true",
                        help="Skip DNS resolution — just list crt.sh names")
    parser.add_argument("--no-crtsh",         action="store_true",
                        help="Skip crt.sh entirely — brute-force only")
    args = parser.parse_args()

    domain = args.domain.lower().strip()
    print(f"{CYAN}[*] Target  : {BOLD}{domain}{RESET}")
    print(f"{CYAN}[*] Started : {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}{RESET}")
    print("-" * 60)

    all_found: list[dict] = []
    crt_names: list[str] = []
    crt_failed = False

    # ── 1. crt.sh ─────────────────────────────────────────────────────────────
    if not args.no_crtsh:
        crt_names = fetch_crtsh(domain, retries=args.retries)
        crt_failed = len(crt_names) == 0

    # ── 2. --no-resolve: just print names and exit ────────────────────────────
    if args.no_resolve:
        print()
        for name in crt_names:
            print(f"  {GREEN}{name}{RESET}")
        print("-" * 60)
        print(f"{GREEN}{BOLD}[✓] {len(crt_names)} name(s) from crt.sh (DNS skipped){RESET}")
        return

    # ── 3. Resolve crt.sh names ───────────────────────────────────────────────
    if crt_names:
        print()
        crt_live = resolve_batch(crt_names, args.threads, args.records)
        all_found.extend(crt_live)

    # ── 4. Brute-force: run if explicitly asked OR crt.sh failed ──────────────
    run_bf = args.bruteforce or args.no_crtsh or crt_failed
    if run_bf:
        print()
        if crt_failed:
            print(f"{YELLOW}[!] crt.sh unavailable — running brute-force automatically ...{RESET}")
        else:
            print(f"{CYAN}[*] Running brute-force pass ...{RESET}")
        wordlist = load_wordlist(args.wordlist)
        known    = {r["fqdn"] for r in all_found}
        bf_live  = bruteforce(domain, wordlist, args.threads, args.records, known)
        all_found.extend(bf_live)

    # ── 5. Summary ────────────────────────────────────────────────────────────
    print("-" * 60)
    if all_found:
        print(f"{GREEN}{BOLD}[✓] Done. {len(all_found)} live subdomain(s) confirmed.{RESET}")
    else:
        print(f"{RED}[✗] No live subdomains found.{RESET}")
        if crt_failed and not run_bf:
            print(f"{YELLOW}    Tip: try again later or use --no-crtsh to force brute-force.{RESET}")

    if args.output:
        save_results(all_found, args.output, domain)


if __name__ == "__main__":
    main()
