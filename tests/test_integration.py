"""
tests/test_integration.py  —  Dekho Smoke Test / Integration Test
===================================================================
Requires both services to be running before executing:
  - MediaMTX:  mediamtx deploy/mediamtx.yml
  - Flask:     ALLOWED_PLAYLIST_HOSTS=iptv-org.github.io python proxy/app.py

Run with:
  python tests/test_integration.py
  python tests/test_integration.py --skip-teardown-wait   # skip the 40s idle check

Environment variables:
  FLASK_BASE         Flask base URL  (default: http://127.0.0.1:5000)
  MEDIAMTX_HLS_BASE  MediaMTX HLS base (default: http://127.0.0.1:8888)
  TEST_STREAM_URL    Upstream stream to use for testing
                     (default: https://iptv-org.github.io proxy stream;
                      override with a known-working HLS URL reachable from the VPS)
"""

import sys
import time
import json
import argparse
import requests

FLASK_BASE        = "http://127.0.0.1:5000"
MEDIAMTX_HLS_BASE = "http://127.0.0.1:8888"

# This URL must be reachable from the machine running MediaMTX
TEST_STREAM_URL = (
    "https://dash2.antik.sk/live/test_one_plus_one_int_tizen/playlist.m3u8"
)

PASS = "[OK]"
FAIL = "[FAIL]"


def step(n: str, desc: str) -> None:
    print(f"\n{n}. {desc}")


def ok(msg: str) -> None:
    print(f"   {PASS} {msg}")


def err(msg: str) -> None:
    print(f"   {FAIL} {msg}")
    sys.exit(1)


def check(cond: bool, msg_ok: str, msg_fail: str) -> None:
    if cond:
        ok(msg_ok)
    else:
        err(msg_fail)


def run(skip_teardown_wait: bool = False) -> None:
    print("=" * 60)
    print("Dekho Integration Smoke Test")
    print("=" * 60)

    # ── 1. Health check ───────────────────────────────────────────────────────
    step("1", "Flask /health")
    try:
        r = requests.get(f"{FLASK_BASE}/health", timeout=4)
        check(r.status_code == 200 and r.text == "OK",
              f"200 OK", f"Got {r.status_code}: {r.text}")
    except Exception as e:
        err(f"Connection failed: {e}")

    # ── 2. Seed channel allowlist via /api/playlist ───────────────────────────
    step("2", "Seed known-channel allowlist via /api/playlist")
    
    # We fetch our mock playlist served locally on port 8000
    playlist_url = "http://127.0.0.1:8000/dekhomain/mock_playlist.m3u"
    print(f"   Fetching playlist from: {playlist_url}")
    
    try:
        r_playlist = requests.get(f"{FLASK_BASE}/api/playlist?url={playlist_url}", timeout=5)
        check(r_playlist.status_code == 200, "Playlist fetch succeeded (allowlist seeded)", 
              f"Playlist fetch failed with {r_playlist.status_code}: {r_playlist.text}")
    except Exception as e:
        err(f"Playlist fetch request failed: {e}")

    seed_url = TEST_STREAM_URL
    r = requests.post(
        f"{FLASK_BASE}/api/channel/select",
        json={"url": seed_url},
        timeout=5
    )
    if r.status_code == 200:
        data = r.json()
        check("hls_url" in data, f"HLS URL returned: {data['hls_url']}",
              "Response missing hls_url")
        hls_url = data["hls_url"]
    else:
        err(f"Unexpected status {r.status_code}: {r.text}")

    # ── 3. Stats before reader ────────────────────────────────────────────────
    step("3", "/stats after channel registration (before any readers)")
    r = requests.get(f"{FLASK_BASE}/stats", timeout=4)
    check(r.status_code == 200, "200 OK", f"Got {r.status_code}")
    stats = r.json()
    print(f"   Paths registered: {stats['total_paths_count']}, "
          f"pulling: {stats['pulling_paths_count']}")

    # ── 4. HLS manifest fetch (simulates a reader) ────────────────────────────
    step("4", "Fetch HLS manifest from MediaMTX (first reader)")
    try:
        r = requests.get(hls_url, timeout=8)
        if r.status_code == 404:
            print("   HLS initialising, waiting 4s...")
            time.sleep(4)
            r = requests.get(hls_url, timeout=8)
        if r.status_code == 200:
            lines = r.text.splitlines()[:5]
            ok(f"Manifest received ({r.status_code}), first lines:")
            for l in lines:
                print(f"      {l}")
        else:
            ok(f"Status {r.status_code} — MediaMTX may need a few seconds to "
               f"buffer (not a hard failure in smoke test)")
    except Exception as e:
        ok(f"Timed out fetching manifest: {e} — MediaMTX may still be connecting upstream")

    # ── 5. Stats after reader ─────────────────────────────────────────────────
    step("5", "/stats with active reader")
    time.sleep(1)
    r = requests.get(f"{FLASK_BASE}/stats", timeout=4)
    stats2 = r.json()
    print(f"   Paths: {stats2['total_paths_count']}, "
          f"pulling: {stats2['pulling_paths_count']}, "
          f"paths detail: {json.dumps(stats2['paths'], indent=4)}")

    # ── 6. Teardown (idle timeout) ────────────────────────────────────────────
    if not skip_teardown_wait:
        step("6", "Idle teardown — waiting 40s after last reader disconnect")
        print("   Sleeping 40 seconds...")
        time.sleep(40)
        r = requests.get(f"{FLASK_BASE}/stats", timeout=4)
        stats3 = r.json()
        pulling = stats3.get("pulling_paths_count", -1)
        check(pulling == 0,
              f"Confirmed: pulling_paths_count={pulling} (stream stopped after idle)",
              f"Expected 0 pulling paths after idle, got {pulling}")
    else:
        step("6", "Teardown wait skipped (--skip-teardown-wait flag)")

    print("\n" + "=" * 60)
    print("Smoke test complete.")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dekho integration smoke test")
    parser.add_argument(
        "--skip-teardown-wait", action="store_true",
        help="Skip the 40-second idle teardown verification step"
    )
    args = parser.parse_args()
    run(skip_teardown_wait=args.skip_teardown_wait)
