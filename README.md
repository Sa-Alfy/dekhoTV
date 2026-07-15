# Dekho — Premium IPTV Restreamer Player

Dekho is a high-performance, web-based IPTV player featuring a pull-once, serve-many restreaming architecture. It is built to support high concurrency under production IPTV workloads, ensuring upstream sources are pulled exactly once per active channel regardless of the number of concurrent viewers.

## 🏗️ Architecture Overview

```
Browser (hls.js)
   │
   ▼
nginx  (reverse proxy, TLS, static file serving, rate limiting)
   │
   ├──▶ Flask App  (catalog parsing, dynamic MediaMTX path registration)
   │
   └──▶ MediaMTX   (on-demand upstream pulling and HLS streaming)
```

- **Frontend**: A sleek, responsive user interface using standard HTML/CSS and vanilla JS, utilizing virtual scrolling for smooth rendering of lists with 100,000+ channels.
- **Flask Backend Orchestrator**: Handles catalog downloading (`/api/playlist`) and dynamique stream management (`/api/channel/select`).
- **MediaMTX**: A Go-based media server that manages HLS upstream pulling on-demand (starts pulling when the first viewer requests the stream and stops pulling 30s after the last viewer disconnects).

---

## 🚀 Running Locally (Windows/macOS/Linux)

Follow these steps to run Dekho on your local machine for development or testing:

### 1. Start MediaMTX
1. Download the latest release of [MediaMTX](https://github.com/bluenviron/mediamtx/releases).
2. Copy `deploy/mediamtx.yml` to the folder containing your MediaMTX binary.
3. Run the MediaMTX binary:
   ```bash
   ./mediamtx
   ```

### 2. Start the Flask Backend
1. Create a Python virtual environment and activate it:
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # macOS/Linux:
   source .venv/bin/activate
   ```
2. Install the required dependencies:
   ```bash
   pip install flask requests
   ```
3. Run the Flask application:
   ```bash
   python proxy/app.py
   ```
   The orchestrator will run on `http://127.0.0.1:5000`.

### 3. Start the Web Server
Serve the repository root using any static HTTP server (e.g. `npx http-server` or python's `http.server`):
```bash
npx http-server -p 8000
```
Open `http://127.0.0.1:8000` in your web browser.

---

## 🧪 Running Tests

To run the unit tests for the IPTV playlist parser:
```bash
node tests/parser.test.mjs
```

---

## 🌐 Production Deployment

For deploying to a remote Ubuntu/Debian VPS, see the comprehensive [Deployment README](deploy/README.md).
It contains details on configuring:
- **nginx** for TLS termination, rate limiting, and reverse proxying.
- **systemd** services for auto-restarting on reboot/crash.
