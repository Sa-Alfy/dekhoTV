# Dekho — Deployment Guide

This directory contains all the files needed to deploy Dekho on a fresh Ubuntu/Debian VPS.
No container platform is required — everything runs as plain systemd services.

## Architecture Overview

```
Browser (hls.js)
   │
   ▼
nginx  (port 80/443 — TLS, static files, rate limiting)
   │
   ├──▶ Flask / Gunicorn  (127.0.0.1:5000 — catalog + MediaMTX orchestration)
   │
   └──▶ MediaMTX  (127.0.0.1:8888 HLS out / 9997 API — streams video)
```

- **nginx** handles all inbound traffic: static files, API proxy, and HLS proxy.
- **Flask (Gunicorn)** manages the M3U catalog and dynamically registers channels in MediaMTX via its Control API.
- **MediaMTX** pulls each upstream IPTV source on first viewer request and serves HLS to all viewers from a single upstream connection.

## File Locations on VPS

| File | VPS Path |
|---|---|
| MediaMTX binary | `/opt/dekho/mediamtx` |
| `mediamtx.yml` | `/opt/dekho/mediamtx.yml` |
| Flask app | `/opt/dekho/proxy/app.py` |
| Python venv | `/opt/dekho/.venv/` |
| Frontend static | `/var/www/dekho/` |
| nginx config | `/etc/nginx/sites-available/dekho` |
| Flask logs | `/var/log/dekho/` |

## Initial Setup

```bash
# 1. Install dependencies
apt update && apt install -y nginx python3-venv python3-pip

# 2. Create app directory
mkdir -p /opt/dekho /var/log/dekho /var/www/dekho

# 3. Download MediaMTX (v1.19.2) binary
wget https://github.com/bluenviron/mediamtx/releases/download/v1.19.2/mediamtx_v1.19.2_linux_amd64.tar.gz
tar -xf mediamtx_v1.19.2_linux_amd64.tar.gz -C /opt/dekho
chmod +x /opt/dekho/mediamtx

# 4. Copy config
cp deploy/mediamtx.yml /opt/dekho/mediamtx.yml

# 5. Set up Python venv and install dependencies
python3 -m venv /opt/dekho/.venv
/opt/dekho/.venv/bin/pip install flask requests gunicorn

# 6. Copy Flask app
cp -r proxy /opt/dekho/proxy

# 7. Copy frontend static files
cp index.html styles.css /var/www/dekho/
cp -r src /var/www/dekho/src

# 8. Install systemd services
cp deploy/mediamtx.service /etc/systemd/system/
cp deploy/dekho-flask.service /etc/systemd/system/
systemctl daemon-reload

# 9. Enable and start services
systemctl enable mediamtx dekho-flask nginx
systemctl start mediamtx
systemctl start dekho-flask

# 10. Configure nginx
ln -s /etc/nginx/sites-available/dekho /etc/nginx/sites-enabled/
# Copy nginx config and adjust root path and server_name:
cp deploy/nginx.conf /etc/nginx/sites-available/dekho
nginx -t && systemctl reload nginx
```

## TLS with Let's Encrypt

```bash
apt install -y certbot python3-certbot-nginx
certbot --nginx -d yourdomain.example.com
```

After certbot, edit `/etc/nginx/sites-available/dekho` and uncomment the HTTPS redirect.

> **Note:** On free VPS providers (GratisVPS, VPSWala), inbound ports 80 and 443 may require firewall rules to open.
> Run: `ufw allow 80/tcp && ufw allow 443/tcp` if `ufw` is active.

## Service Control

### MediaMTX

```bash
systemctl start mediamtx       # Start
systemctl stop mediamtx        # Stop
systemctl restart mediamtx     # Restart
systemctl status mediamtx      # Check status
journalctl -u mediamtx -f      # Tail logs
```

### Dekho Flask Backend

```bash
systemctl start dekho-flask
systemctl stop dekho-flask
systemctl restart dekho-flask
systemctl status dekho-flask
journalctl -u dekho-flask -f   # Tail logs
cat /var/log/dekho/error.log   # Gunicorn error log
```

### nginx

```bash
systemctl status nginx
journalctl -u nginx -f
nginx -t                       # Test config before reload
systemctl reload nginx         # Graceful reload (no downtime)
```

## Health & Stats

- **Health check:** `curl http://127.0.0.1:5000/health` → should return `OK`
- **Stats (active streams):** `curl http://127.0.0.1:5000/stats`
- **MediaMTX API (raw):** `curl http://127.0.0.1:9997/v3/paths/list`

## Configuration Files in This Repo

| File | Purpose |
|---|---|
| `deploy/mediamtx.yml` | MediaMTX server configuration |
| `deploy/mediamtx.service` | systemd unit for MediaMTX |
| `deploy/dekho-flask.service` | systemd unit for Flask/Gunicorn |
| `deploy/nginx.conf` | nginx reverse proxy + static serving |
| `deploy/README.md` | This file |

## Redeploying on a Different VPS

Because all configs live in this repo's `deploy/` directory, redeploying to a new VPS is:

```bash
git clone <repo> && cd <repo>
# Follow Initial Setup steps above
```

No hand-tuned server state. All configuration is reproducible from source.
