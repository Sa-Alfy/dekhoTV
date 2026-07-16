"""
tests/test_ratelimit.py  —  Nginx Rate Limit Verification
==========================================================
Verifies that nginx's rate limiting returns HTTP 429 when a client exceeds
the configured thresholds.

Run this ON THE VPS (where nginx is running), not locally:
  python tests/test_ratelimit.py
  python tests/test_ratelimit.py --base-url https://your-domain.com --api-burst 25

What it tests:
  1. /api/ endpoint: fire > (burst+1) requests in rapid succession, confirm 429.
  2. /hls/ endpoint: fire > (burst+1) requests in rapid succession, confirm 429.

Configuration mirrors deploy/nginx.conf:
  - API zone:  10 r/s, burst 20  -> saturates after ~21 rapid requests
  - HLS zone:  30 r/s, burst 50  -> saturates after ~51 rapid requests

The test uses threads to fire requests concurrently so they arrive before
nginx can drain the burst bucket.

Usage:
  # On the VPS, with nginx running and proxying to Flask + MediaMTX:
  python tests/test_ratelimit.py --base-url http://localhost

Environment variables (override defaults):
  BASE_URL     Base URL of the nginx-served site (default: http://localhost)
  API_BURST    Configured API burst size     (default: 20)
  HLS_BURST    Configured HLS burst size     (default: 50)
"""

import sys
import time
import argparse
import threading
import requests

DEFAULT_BASE_URL = "http://localhost"
API_BURST = 20
HLS_BURST = 50

PASS = "[OK]"
FAIL = "[FAIL]"


def ok(msg):   print(f"   {PASS} {msg}")
def fail(msg): print(f"   {FAIL} {msg}"); sys.exit(1)
def step(n, d): print(f"\n{n}. {d}")


def fire_concurrent(url: str, n: int) -> list[int]:
    """Fire n requests concurrently, return list of status codes."""
    results = [None] * n
    lock = threading.Lock()

    def do_request(idx):
        try:
            r = requests.get(url, timeout=5)
            with lock:
                results[idx] = r.status_code
        except Exception:
            with lock:
                results[idx] = 0

    threads = [threading.Thread(target=do_request, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def run(base_url: str, api_burst: int, hls_burst: int) -> None:
    print("=" * 60)
    print("Dekho Nginx Rate Limit Verification")
    print(f"Target: {base_url}")
    print("=" * 60)

    # ── 1. API rate limit ─────────────────────────────────────────────────────
    step("1", f"API rate limit: fire {api_burst + 5} concurrent requests to /api/playlist")
    print(f"   Limit: 10r/s burst {api_burst} -> expect 429s after first ~{api_burst + 1}")
    url = f"{base_url}/api/playlist?url=http://example.com/test.m3u"
    statuses = fire_concurrent(url, api_burst + 5)
    got_429 = statuses.count(429)
    print(f"   Status codes: {sorted(set(statuses))}")
    print(f"   429 count: {got_429}")
    if got_429 > 0:
        ok(f"Nginx returned {got_429} x 429 for API flood (rate limiting active)")
    else:
        fail(f"No 429s returned — rate limiting may not be active. "
             f"Check nginx config and reload: nginx -t && systemctl reload nginx")

    time.sleep(2)  # drain the bucket before next test

    # ── 2. HLS rate limit ─────────────────────────────────────────────────────
    step("2", f"HLS rate limit: fire {hls_burst + 5} concurrent requests to /hls/")
    print(f"   Limit: 30r/s burst {hls_burst} -> expect 429s after first ~{hls_burst + 1}")
    url = f"{base_url}/hls/nonexistent/index.m3u8"
    statuses = fire_concurrent(url, hls_burst + 5)
    got_429 = statuses.count(429)
    print(f"   Status codes: {sorted(set(statuses))}")
    print(f"   429 count: {got_429}")
    if got_429 > 0:
        ok(f"Nginx returned {got_429} x 429 for HLS flood (rate limiting active)")
    else:
        fail(f"No 429s returned — rate limiting may not be active on /hls/. "
             f"Check nginx config and reload: nginx -t && systemctl reload nginx")

    print("\n" + "=" * 60)
    print("Rate limit test PASSED")
    print("=" * 60)
    print("\nNote: Legitimate HLS players (hls.js) operate at ~0.5-2 req/s average,")
    print("well below the 30r/s limit. Burst=50 absorbs initial playlist + segment")
    print("requests during player startup without triggering 429.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dekho nginx rate limit test")
    parser.add_argument("--base-url",  default=DEFAULT_BASE_URL,
                        help=f"Base URL of nginx site (default: {DEFAULT_BASE_URL})")
    parser.add_argument("--api-burst", type=int, default=API_BURST,
                        help=f"Configured API burst size (default: {API_BURST})")
    parser.add_argument("--hls-burst", type=int, default=HLS_BURST,
                        help=f"Configured HLS burst size (default: {HLS_BURST})")
    args = parser.parse_args()
    run(base_url=args.base_url, api_burst=args.api_burst, hls_burst=args.hls_burst)
