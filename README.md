# HTTP Tunnel Server 🚀

A production-grade, self-hosted HTTP tunneling service that works **exactly like ngrok** — fully owned, customizable, and deployable on [Render](https://render.com).

Expose any local HTTP server (ESP32, Raspberry Pi, local backend, webhook receiver) to the public internet with a single command — no port forwarding, no static IP required.

---

## How It Works

```
Browser / IoT Device
        │  HTTP request
        ▼
┌─────────────────────────────────┐
│       Tunnel Server (Render)    │
│  FastAPI  +  WebSocket mux      │
└──────────┬──────────────────────┘
           │  WebSocket (WSS) — persistent
           ▼
┌──────────────────────────┐
│   Tunnel Client Agent    │  ← runs on your machine / Pi / container
│   (python -m client.cli) │
└──────────┬───────────────┘
           │  HTTP
           ▼
    localhost:YOUR_PORT
```

Each public HTTP request is multiplexed over a single WebSocket connection.  
Multiple concurrent requests are handled in parallel — no head-of-line blocking.

---

## Quick Start

### 1. Clone & Install

```bash
git clone <your-repo-url>
cd "Python Server"
pip install -r requirements.txt
```

### 2. Start the Tunnel Server (locally)

```bash
uvicorn server.main:app --port 8000 --reload
```

### 3. Start the Tunnel Client Agent

In a second terminal, point the agent at your local service:

```bash
# Expose local port 8080
python -m client.cli --local-port 8080

# With a custom tunnel ID
python -m client.cli --local-port 8080 --tunnel-id mydevice

# Against your Render deployment
python -m client.cli --local-port 8080 \
    --server wss://http-tunnel-server.onrender.com/ws/tunnel
```

The client prints your **public URL** on connect:

```
✅  Tunnel established!
    Tunnel ID  : a3f2c801
    Public URL : http://localhost:8000/t/a3f2c801
    Forwarding : http://localhost:8000/t/a3f2c801 → http://127.0.0.1:8080
```

### 4. Hit Your Local Service

```bash
# Path-prefix routing (no extra config needed)
curl http://localhost:8000/t/a3f2c801/api/status

# Header-based routing
curl -H "X-Tunnel-ID: a3f2c801" http://localhost:8000/api/status
```

---

## ESP32 / Embedded Device Setup

On the device-side companion (e.g. a Raspberry Pi or any host running Python):

```bash
pip install websockets httpx
python -m client.cli \
    --server wss://http-tunnel-server.onrender.com/ws/tunnel \
    --local-port 80 \
    --local-host 192.168.1.42 \    # IP of your ESP32
    --tunnel-id esp32-sensor \
    --secret YOUR_TUNNEL_SECRET
```

Then access the ESP32 HTTP server from anywhere:

```
https://http-tunnel-server.onrender.com/t/esp32-sensor/sensor
```

---

## Deploy on Render

1. Push to GitHub
2. Create a new **Web Service** on Render
3. Set **Build Command**: `pip install -r requirements.txt`
4. Set **Start Command**: `uvicorn server.main:app --host 0.0.0.0 --port $PORT`
5. Add environment variables (see below)

Or use the included `render.yaml` for one-click blueprint deployment.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `BASE_DOMAIN` | `localhost:8000` | Public domain shown in tunnel URLs |
| `MAX_TUNNELS` | `100` | Max simultaneous tunnels |
| `REQUEST_TIMEOUT_SECONDS` | `30` | Proxy timeout per request |
| `PING_INTERVAL_SECONDS` | `20` | WebSocket keepalive interval |
| `TUNNEL_SECRET` | *(empty)* | Shared secret; leave empty to disable auth |

Copy `.env.example` to `.env` for local development:

```bash
cp .env.example .env
```

---

## Routing Modes

### Path-Prefix *(recommended — zero DNS config)*
```
https://your-server.onrender.com/t/<tunnel-id>/your/path
```

### Header-Based
```
curl -H "X-Tunnel-ID: <tunnel-id>" https://your-server.onrender.com/your/path
```

### Subdomain (optional — requires wildcard DNS)
Point `*.yourdomain.com` to Render, then add a custom proxy layer to extract the subdomain and set `X-Tunnel-ID`.

---

## API & Monitoring

| Endpoint | Description |
|---|---|
| `GET /health` | Liveness check (used by Render health checks) |
| `GET /stats` | Active tunnel count and config |
| `GET /api/docs` | Interactive Swagger UI |

---

## Running Tests

```bash
# Unit tests only (fast, no server needed)
pytest tests/test_tunnel_manager.py tests/test_models.py -v

# All tests including integration
# 1. Start the server first: uvicorn server.main:app --port 8001
# 2. Then:
pytest tests/ -v
```

---

## Project Structure

```
Python Server/
├── server/
│   ├── main.py              # FastAPI app, route registration
│   ├── config.py            # Env-var driven settings
│   ├── models.py            # WebSocket protocol frame models
│   ├── tunnel_manager.py    # Active tunnel registry + Future map
│   ├── ws_handler.py        # WebSocket endpoint for client agents
│   └── http_proxy.py        # HTTP catch-all proxy route
├── client/
│   ├── tunnel_client.py     # Async client agent (concurrent request handling)
│   └── cli.py               # CLI entry point
├── tests/
│   ├── test_tunnel_manager.py
│   ├── test_models.py
│   └── integration_test.py
├── requirements.txt
├── render.yaml
└── pytest.ini
```

---

## WebSocket Protocol

All frames are UTF-8 JSON.  Binary bodies are base64-encoded.

| Frame | Direction | Purpose |
|---|---|---|
| `register` | Client → Server | Handshake, claim tunnel ID |
| `registered` | Server → Client | Confirm + return public URL |
| `request` | Server → Client | Forwarded HTTP request |
| `response` | Client → Server | HTTP response from local service |
| `ping` / `pong` | Bidirectional | Keepalive |
| `error` | Server → Client | Auth/limit rejection |

---

## License

MIT
