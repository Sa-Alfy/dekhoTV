from flask import Flask, request, Response
import requests
import hashlib
import os
import json
import logging
import sys
from urllib.parse import urlparse

cli = sys.modules['flask.cli']
cli.show_server_banner = lambda *x: None
logging.getLogger('werkzeug').setLevel(logging.ERROR)

app = Flask(__name__)

# ── Environment Configuration ─────────────────────────────────────────────────
MEDIAMTX_API_URL = os.environ.get('MEDIAMTX_API_URL', 'http://127.0.0.1:9997')
MEDIAMTX_HLS_URL = os.environ.get('MEDIAMTX_HLS_URL', 'http://127.0.0.1:8888')

# Comma-separated list of hostnames allowed for /api/playlist fetches.
# FAIL-CLOSED: if not set, all playlist fetches are rejected.
# Example: ALLOWED_PLAYLIST_HOSTS=iptv-org.github.io,raw.githubusercontent.com
_raw_hosts = os.environ.get('ALLOWED_PLAYLIST_HOSTS', '')
ALLOWED_PLAYLIST_HOSTS: set[str] = (
    {h.strip().lower() for h in _raw_hosts.split(',') if h.strip()}
)

# ── In-memory channel allowlist ───────────────────────────────────────────────
# Populated when /api/playlist successfully fetches and parses a playlist.
# /api/channel/select will only accept URLs present in this set.
_known_channel_urls: set[str] = set()


def _parse_stream_urls(m3u_text: str) -> set[str]:
    """Extract all HTTP(S) stream URLs from raw M3U text."""
    urls: set[str] = set()
    for line in m3u_text.splitlines():
        stripped = line.strip()
        if stripped.startswith('http://') or stripped.startswith('https://'):
            urls.add(stripped)
    return urls


# ── Helpers ───────────────────────────────────────────────────────────────────
CORS_HEADERS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers': '*',
}


def get_path_name(url: str) -> str:
    """Generate a stable, unique, URL-safe path name from the upstream URL."""
    return hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]


def cors_response(body, status, content_type='text/plain'):
    """Return a response with CORS headers always attached."""
    headers = dict(CORS_HEADERS)
    headers['Content-Type'] = content_type
    if isinstance(body, (dict, list)):
        body = json.dumps(body)
        headers['Content-Type'] = 'application/json'
    return Response(body, status, headers)


# ── Middleware ────────────────────────────────────────────────────────────────
@app.before_request
def handle_options():
    """Handle CORS OPTIONS preflight requests globally."""
    if request.method == 'OPTIONS':
        return Response('', 204, CORS_HEADERS)


@app.after_request
def add_cors(response):
    """Ensure every response has CORS headers."""
    for k, v in CORS_HEADERS.items():
        response.headers[k] = v
    return response


# ── Routes ────────────────────────────────────────────────────────────────────
@app.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return cors_response('OK', 200)


@app.route('/stats', methods=['GET'])
def stats():
    """Report active MediaMTX paths and readers."""
    try:
        res = requests.get(f"{MEDIAMTX_API_URL}/v3/paths/list", timeout=3)
        if res.status_code != 200:
            return cors_response({'error': f'MediaMTX API error: {res.status_code}'}, 502)

        data = res.json()
        items = data.get('items', [])

        active_paths = []
        pulling_count = 0
        for item in items:
            name = item.get('name', '')
            readers = item.get('readers', [])
            ready = item.get('ready', False)
            if ready:
                pulling_count += 1
            active_paths.append({
                'name': name,
                'ready': ready,
                'reader_count': len(readers)
            })

        return cors_response({
            'total_paths_count': len(active_paths),
            'pulling_paths_count': pulling_count,
            'paths': active_paths
        }, 200)
    except Exception as e:
        return cors_response({'error': f'Failed to fetch MediaMTX stats: {e}'}, 502)


@app.route('/api/playlist', methods=['GET'])
def get_playlist():
    """
    Fetch M3U playlist and return it raw (CORS bypass for the browser).

    Security: only fetches from hostnames listed in ALLOWED_PLAYLIST_HOSTS
    (env var, comma-separated). Rejects all others — fail-closed.
    On success, populates the in-memory channel allowlist for /api/channel/select.
    """
    global _known_channel_urls

    url = request.args.get('url', '').strip()
    if not url:
        return cors_response('Missing URL', 400)

    # ── Host allowlist check ──────────────────────────────────────────────────
    if not ALLOWED_PLAYLIST_HOSTS:
        return cors_response(
            'Playlist fetching is disabled: set ALLOWED_PLAYLIST_HOSTS env var',
            403
        )

    try:
        parsed = urlparse(url)
        host = parsed.hostname or ''
    except Exception:
        return cors_response('Invalid URL', 400)

    if host.lower() not in ALLOWED_PLAYLIST_HOSTS:
        return cors_response(
            f'Host "{host}" is not in the allowlist. Set ALLOWED_PLAYLIST_HOSTS.',
            403
        )

    try:
        resp = requests.get(url, timeout=15, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        })
        resp.raise_for_status()
    except Exception as e:
        return cors_response(f"Failed to fetch playlist: {e}", 502)

    # ── Populate channel allowlist from this playlist ─────────────────────────
    new_urls = _parse_stream_urls(resp.text)
    _known_channel_urls.update(new_urls)

    return cors_response(resp.text, 200, content_type='text/plain')


@app.route('/api/channel/select', methods=['POST'])
def select_channel():
    """
    Register upstream channel in MediaMTX on-demand and return the HLS URL.

    Security: only accepts URLs that were seen in a previously fetched playlist
    (i.e., present in _known_channel_urls). Arbitrary client-supplied URLs are
    rejected with 403.
    """
    data = request.json or {}
    url = data.get('url', '').strip()
    if not url:
        return cors_response({'error': 'Missing URL'}, 400)

    # ── Channel allowlist check ───────────────────────────────────────────────
    if url not in _known_channel_urls:
        return cors_response(
            {'error': 'URL not in known channel list. Load a playlist first.'},
            403
        )

    path_name = get_path_name(url)

    # ── Register path in MediaMTX if not already present ─────────────────────
    try:
        res = requests.get(f"{MEDIAMTX_API_URL}/v3/config/paths/get/{path_name}", timeout=2)
        if res.status_code == 404:
            payload = {
                "source": url,
                "sourceOnDemand": True,
                "sourceOnDemandCloseAfter": "30s",
                "sourceOnDemandStartTimeout": "10s"
            }
            add_res = requests.post(
                f"{MEDIAMTX_API_URL}/v3/config/paths/add/{path_name}",
                json=payload, timeout=2
            )
            if add_res.status_code not in (200, 201):
                return cors_response(
                    {'error': f'Failed to register path in MediaMTX: {add_res.text}'}, 502
                )
        elif res.status_code != 200:
            return cors_response(
                {'error': f'Failed to check path in MediaMTX: {res.text}'}, 502
            )
    except Exception as e:
        return cors_response({'error': f'MediaMTX Control API connection failed: {e}'}, 502)

    hls_url = f"{MEDIAMTX_HLS_URL}/{path_name}/index.m3u8"
    return cors_response({'hls_url': hls_url}, 200)


# Expose internals for testing
def get_known_channel_urls() -> set:
    return _known_channel_urls


def add_known_channel_url(url: str) -> None:
    _known_channel_urls.add(url)


def clear_known_channel_urls() -> None:
    _known_channel_urls.clear()


if __name__ == '__main__':
    print('Dekho orchestrator -> http://127.0.0.1:5000')
    sys.stdout.flush()
    app.run(port=5000, threaded=True)
