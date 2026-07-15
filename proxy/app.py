from flask import Flask, request, Response
import requests
import hashlib
import os
import json
import logging
import sys

cli = sys.modules['flask.cli']
cli.show_server_banner = lambda *x: None
logging.getLogger('werkzeug').setLevel(logging.ERROR)

app = Flask(__name__)

# Constants & Env Configuration
MEDIAMTX_API_URL = os.environ.get('MEDIAMTX_API_URL', 'http://127.0.0.1:9997')
MEDIAMTX_HLS_URL = os.environ.get('MEDIAMTX_HLS_URL', 'http://127.0.0.1:8888')

CORS_HEADERS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
    'Access-Control-Allow-Headers': '*',
}

def get_path_name(url: str) -> str:
    """Generate a stable, unique, and URL-safe path name from the upstream URL."""
    return hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]

def cors_response(body, status, content_type='text/plain'):
    """Return a response with CORS headers always attached."""
    headers = dict(CORS_HEADERS)
    headers['Content-Type'] = content_type
    if isinstance(body, (dict, list)):
        body = json.dumps(body)
        headers['Content-Type'] = 'application/json'
    return Response(body, status, headers)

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
    """Fetch M3U playlist and return it raw (simple CORS bypass)."""
    url = request.args.get('url', '').strip()
    if not url:
        return cors_response('Missing URL', 400)
    
    try:
        resp = requests.get(url, timeout=15, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        })
        resp.raise_for_status()
        return cors_response(resp.text, 200, content_type='text/plain')
    except Exception as e:
        return cors_response(f"Failed to fetch playlist: {e}", 502)

@app.route('/api/channel/select', methods=['POST'])
def select_channel():
    """Register upstream channel in MediaMTX on-demand and return the HLS URL."""
    data = request.json or {}
    url = data.get('url', '').strip()
    if not url:
        return cors_response({'error': 'Missing URL'}, 400)
    
    path_name = get_path_name(url)
    
    # Check if path configuration exists in MediaMTX
    try:
        res = requests.get(f"{MEDIAMTX_API_URL}/v3/config/paths/get/{path_name}", timeout=2)
        if res.status_code == 404:
            # Register path dynamically in MediaMTX
            payload = {
                "source": url,
                "sourceOnDemand": True,
                "sourceOnDemandCloseAfter": "30s",
                "sourceOnDemandStartTimeout": "10s"
            }
            add_res = requests.post(f"{MEDIAMTX_API_URL}/v3/config/paths/add/{path_name}", json=payload, timeout=2)
            if add_res.status_code not in (200, 201):
                return cors_response({'error': f'Failed to register path in MediaMTX: {add_res.text}'}, 502)
        elif res.status_code != 200:
            return cors_response({'error': f'Failed to check path configuration in MediaMTX: {res.text}'}, 502)
    except Exception as e:
        return cors_response({'error': f'MediaMTX Control API connection failed: {e}'}, 502)
    
    hls_url = f"{MEDIAMTX_HLS_URL}/{path_name}/index.m3u8"
    return cors_response({'hls_url': hls_url}, 200)

if __name__ == '__main__':
    print('Dekho orchestrator -> http://127.0.0.1:5000')
    sys.stdout.flush()
    app.run(port=5000, threaded=True)
