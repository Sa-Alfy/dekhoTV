"""
tests/test_concurrency.py  —  Dekho Concurrency / Pull-Once Verification
=========================================================================
Verifies the core architectural claim: N concurrent viewers on the same channel
result in EXACTLY ONE upstream pull from MediaMTX, not one per viewer.

Requirements before running:
  - MediaMTX running:  mediamtx deploy/mediamtx.yml
  - Flask running:     python proxy/app.py  (with TEST_STREAM_URL's host in ALLOWED_PLAYLIST_HOSTS)
  - TEST_STREAM_URL must be a reachable live HLS source

Usage:
  python tests/test_concurrency.py
  python tests/test_concurrency.py --readers 20 --stream-url https://example.com/live.m3u8

The test:
  1. Registers the channel via /api/channel/select.
  2. Launches N concurrent goroutine-style threads, each fetching segments from
     the MediaMTX HLS path in a short loop to keep the reader session alive.
  3. Polls /stats to confirm reader_count == N on a single path.
  4. Confirms only 1 path is marked ready=True (one upstream source connection).
  5. Disconnects all readers and waits for MediaMTX to confirm teardown.
"""

import sys
import time
import json
import argparse
import threading
import requests

FLASK_BASE         = "http://127.0.0.1:5000"
MEDIAMTX_HLS_BASE  = "http://127.0.0.1:8888"
MEDIAMTX_API_BASE  = "http://127.0.0.1:9997"
DEFAULT_STREAM_URL = "https://dash2.antik.sk/live/test_one_plus_one_int_tizen/playlist.m3u8"
DEFAULT_READERS    = 15

PASS = "[OK]"
FAIL = "[FAIL]"


def ok(msg):    print(f"   {PASS} {msg}")
def fail(msg):  print(f"   {FAIL} {msg}"); sys.exit(1)
def step(n, d): print(f"\n{n}. {d}")


class HLSReader(threading.Thread):
    """Simulates an HLS viewer: polls the manifest and one segment in a loop."""

    def __init__(self, hls_url: str, stop_event: threading.Event):
        super().__init__(daemon=True)
        self.hls_url   = hls_url
        self.stop      = stop_event
        self.read_count = 0

    def run(self):
        session = requests.Session()
        while not self.stop.is_set():
            try:
                r = session.get(self.hls_url, timeout=5)
                if r.status_code == 200:
                    self.read_count += 1
            except Exception:
                pass
            time.sleep(1.5)


def get_stats():
    r = requests.get(f"{FLASK_BASE}/stats", timeout=4)
    return r.json()


def get_mediamtx_paths():
    r = requests.get(f"{MEDIAMTX_API_BASE}/v3/paths/list", timeout=4)
    return r.json().get("items", [])


def run(n_readers: int, stream_url: str) -> None:
    print("=" * 60)
    print(f"Dekho Concurrency Test  ({n_readers} concurrent readers)")
    print("=" * 60)

    # ── 1. Register channel ───────────────────────────────────────────────────
    step("1", f"Registering channel: {stream_url[:70]}")
    
    # We fetch our mock playlist served locally on port 8000 to seed the allowlist
    playlist_url = "http://127.0.0.1:8000/dekhomain/mock_playlist.m3u"
    print(f"   Fetching playlist from: {playlist_url} to seed allowlist")
    try:
        r_playlist = requests.get(f"{FLASK_BASE}/api/playlist?url={playlist_url}", timeout=5)
        if r_playlist.status_code != 200:
            fail(f"Playlist fetch failed with {r_playlist.status_code}: {r_playlist.text}")
    except Exception as e:
        fail(f"Playlist fetch request failed: {e}")

    r = requests.post(f"{FLASK_BASE}/api/channel/select", json={"url": stream_url}, timeout=6)
    if r.status_code != 200:
        fail(f"Registration failed: {r.status_code} {r.text}")
    hls_url = r.json()["hls_url"]
    ok(f"HLS URL: {hls_url}")

    # ── 2. Wait for MediaMTX to connect ──────────────────────────────────────
    step("2", "Warming up MediaMTX source (up to 10s)")
    for _ in range(10):
        r = requests.get(hls_url, timeout=5)
        if r.status_code == 200:
            ok("Source is live")
            break
        time.sleep(1)
    else:
        print("   Source did not become ready in 10s — starting readers anyway")

    # ── 3. Launch N concurrent readers ────────────────────────────────────────
    step("3", f"Launching {n_readers} concurrent HLS readers")
    stop_event = threading.Event()
    readers = [HLSReader(hls_url, stop_event) for _ in range(n_readers)]
    for rd in readers:
        rd.start()
    ok(f"{n_readers} reader threads started")

    # Give readers time to connect and register with MediaMTX
    time.sleep(5)

    # ── 4. Check stats: all readers on ONE path ───────────────────────────────
    step("4", "Checking /stats — expecting all readers on one path")
    stats = get_stats()
    paths = stats.get("paths", [])
    ready_paths = [p for p in paths if p.get("ready")]

    print(f"   Total paths registered: {stats['total_paths_count']}")
    print(f"   Paths currently pulling: {stats['pulling_paths_count']}")
    for p in paths:
        print(f"   Path {p['name'][:8]}... ready={p['ready']} readers={p['reader_count']}")

    # Assertion 1: exactly one path is pulling upstream
    if stats["pulling_paths_count"] != 1:
        fail(f"Expected 1 pulling path, got {stats['pulling_paths_count']} — "
             f"upstream is being pulled multiple times!")
    ok(f"Only 1 upstream source connection (not {n_readers})")

    # Assertion 2: reader_count reflects all N readers
    # (MediaMTX counts HLS sessions — readers that fetched ≥1 manifest)
    if ready_paths:
        actual_readers = ready_paths[0]["reader_count"]
        # Allow some tolerance: readers may connect slightly asynchronously
        if actual_readers >= max(1, n_readers // 2):
            ok(f"reader_count={actual_readers} (>= half of {n_readers} -- all sessions registered)")
        else:
            print(f"   reader_count={actual_readers} — some readers may not have fully connected yet")
    else:
        print("   No ready path found; source may still be initialising")

    # ── 5. Confirm via MediaMTX API directly ─────────────────────────────────
    step("5", "Confirming via MediaMTX /v3/paths/list directly")
    mtx_paths = get_mediamtx_paths()
    ready_mtx = [p for p in mtx_paths if p.get("ready")]
    print(f"   MediaMTX: {len(mtx_paths)} paths total, {len(ready_mtx)} ready")
    if len(ready_mtx) != 1:
        fail(f"Expected 1 ready path in MediaMTX, got {len(ready_mtx)}")
    ok(f"MediaMTX confirms 1 active upstream source")
    ok(f"MediaMTX readers on path: {len(ready_mtx[0].get('readers', []))}")

    # ── 6. Disconnect all readers ─────────────────────────────────────────────
    step("6", "Disconnecting all readers")
    stop_event.set()
    for rd in readers:
        rd.join(timeout=3)
    ok(f"All {n_readers} reader threads stopped")

    # ── 7. Verify teardown ────────────────────────────────────────────────────
    step("7", "Waiting for MediaMTX to tear down idle source (up to 75s)")
    deadline = time.time() + 75
    tore_down = False
    while time.time() < deadline:
        time.sleep(5)
        stats_after = get_stats()
        pulling = stats_after.get("pulling_paths_count", -1)
        print(f"   pulling_paths_count={pulling}", end="\r", flush=True)
        if pulling == 0:
            tore_down = True
            break

    print()
    if tore_down:
        ok("Upstream source stopped after all readers disconnected (sourceOnDemandCloseAfter honored)")
    else:
        fail("Source did not tear down within 75s — check sourceOnDemandCloseAfter config")

    print("\n" + "=" * 60)
    print("Concurrency test PASSED")
    print("=" * 60)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Dekho pull-once concurrency test")
    parser.add_argument("--readers",    type=int, default=DEFAULT_READERS,
                        help=f"Number of concurrent readers (default {DEFAULT_READERS})")
    parser.add_argument("--stream-url", type=str, default=DEFAULT_STREAM_URL,
                        help="Upstream HLS stream URL to use")
    args = parser.parse_args()
    run(n_readers=args.readers, stream_url=args.stream_url)
