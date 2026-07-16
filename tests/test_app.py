"""
tests/test_app.py

Unit tests for proxy/app.py endpoint security:
  - /api/playlist: only allowed hosts via ALLOWED_PLAYLIST_HOSTS env var
  - /api/channel/select: only URLs previously seen in a fetched playlist
"""

import sys
import os
import pytest

# Make proxy/ importable without installing
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def reset_known_urls():
    """Clear the in-memory channel allowlist before every test."""
    from proxy.app import clear_known_channel_urls
    clear_known_channel_urls()
    yield
    clear_known_channel_urls()


@pytest.fixture()
def client(monkeypatch):
    """Flask test client with ALLOWED_PLAYLIST_HOSTS set to a safe test value."""
    monkeypatch.setenv('ALLOWED_PLAYLIST_HOSTS', 'iptv-org.github.io,example.com')

    # Re-import app after env is set so the module-level set is rebuilt
    import importlib
    import proxy.app as app_module
    importlib.reload(app_module)

    app_module.app.config['TESTING'] = True
    with app_module.app.test_client() as c:
        yield c, app_module


# ── /api/playlist tests ───────────────────────────────────────────────────────

class TestPlaylistEndpoint:

    def test_missing_url_returns_400(self, client):
        c, _ = client
        resp = c.get('/api/playlist')
        assert resp.status_code == 400

    def test_disallowed_host_returns_403(self, client):
        """Arbitrary host not on allowlist must be rejected."""
        c, _ = client
        resp = c.get('/api/playlist?url=http://attacker.example.net/evil.m3u')
        assert resp.status_code == 403

    def test_allowed_host_is_fetched(self, client, requests_mock):
        """Allowed host should be fetched and its channel URLs added to allowlist."""
        sample_m3u = (
            "#EXTM3U\n"
            "#EXTINF:-1,Test Channel\n"
            "http://example.com/stream1.m3u8\n"
        )
        requests_mock.get(
            'http://example.com/playlist.m3u',
            text=sample_m3u,
            status_code=200
        )
        c, app_module = client
        resp = c.get('/api/playlist?url=http://example.com/playlist.m3u')
        assert resp.status_code == 200
        assert 'Test Channel' in resp.data.decode() or 'stream1' in resp.data.decode()
        # Allowlist should now contain the stream URL
        assert 'http://example.com/stream1.m3u8' in app_module.get_known_channel_urls()

    def test_no_allowed_hosts_env_returns_403(self, monkeypatch):
        """When ALLOWED_PLAYLIST_HOSTS is unset, all playlist fetches are rejected."""
        monkeypatch.delenv('ALLOWED_PLAYLIST_HOSTS', raising=False)
        import importlib
        import proxy.app as app_module
        importlib.reload(app_module)
        app_module.app.config['TESTING'] = True
        with app_module.app.test_client() as c:
            resp = c.get('/api/playlist?url=http://example.com/playlist.m3u')
            assert resp.status_code == 403


# ── /api/channel/select tests ─────────────────────────────────────────────────

class TestChannelSelectEndpoint:

    def test_missing_url_returns_400(self, client):
        c, _ = client
        resp = c.post('/api/channel/select', json={})
        assert resp.status_code == 400

    def test_unknown_url_returns_403(self, client):
        """URL not in the known-channel set must be rejected."""
        c, _ = client
        resp = c.post(
            '/api/channel/select',
            json={'url': 'http://attacker.example.net/evil.m3u8'}
        )
        assert resp.status_code == 403
        data = resp.get_json()
        assert 'not in known channel list' in data['error']

    def test_known_url_proceeds_to_mediamtx(self, client, requests_mock):
        """URL that was added via a playlist fetch should reach MediaMTX registration."""
        c, app_module = client

        # Seed the allowlist as if a playlist had been loaded
        test_url = 'http://example.com/stream1.m3u8'
        app_module.add_known_channel_url(test_url)

        # Mock MediaMTX: path doesn't exist yet (404) → successful add (200)
        import hashlib
        path_name = hashlib.sha256(test_url.encode()).hexdigest()[:16]
        requests_mock.get(
            f'http://127.0.0.1:9997/v3/config/paths/get/{path_name}',
            status_code=404
        )
        requests_mock.post(
            f'http://127.0.0.1:9997/v3/config/paths/add/{path_name}',
            status_code=200
        )

        resp = c.post('/api/channel/select', json={'url': test_url})
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'hls_url' in data
        assert path_name in data['hls_url']

    def test_already_registered_path_returns_hls_url(self, client, requests_mock):
        """If MediaMTX already knows the path (200), return HLS URL without re-adding."""
        c, app_module = client

        test_url = 'http://example.com/stream2.m3u8'
        app_module.add_known_channel_url(test_url)

        import hashlib
        path_name = hashlib.sha256(test_url.encode()).hexdigest()[:16]
        requests_mock.get(
            f'http://127.0.0.1:9997/v3/config/paths/get/{path_name}',
            status_code=200,
            json={}
        )

        resp = c.post('/api/channel/select', json={'url': test_url})
        assert resp.status_code == 200
        data = resp.get_json()
        assert 'hls_url' in data
