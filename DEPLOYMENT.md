# Deployment & Testing Guide

## Quick Start (Local Testing)

### Terminal 1: Start the Tunnel Server
```bash
cd "Python Server"
source .venv/bin/activate
uvicorn server.main:app --port 8000 --reload
```

Output:
```
Uvicorn running on http://127.0.0.1:8000
```

### Terminal 2: Start a Simple Local Service
```bash
# Use Python's built-in HTTP server on port 8080
python -m http.server 8080 --directory /tmp
```

### Terminal 3: Start the Tunnel Client
```bash
cd "Python Server"
source .venv/bin/activate
python -m client.cli --local-port 8080 --tunnel-id mytest
```

Output:
```
🔌 Connecting to tunnel server: ws://localhost:8000/ws/tunnel
✅ Tunnel established!
   Tunnel ID  : mytest
   Public URL : http://localhost:8000/t/mytest
```

### Terminal 4: Test the Tunnel
```bash
# Using path-based routing
curl http://localhost:8000/t/mytest/

# Or using header-based routing
curl -H "X-Tunnel-ID: mytest" http://localhost:8000/
```

---

## Production Deployment (Render)

### 1. Configure Environment Variables

On Render dashboard, set:
```
BASE_DOMAIN=ngrok-http-clone.onrender.com
MAX_TUNNELS=100
REQUEST_TIMEOUT_SECONDS=30
PING_INTERVAL_SECONDS=20
TUNNEL_SECRET=  # Leave empty for no auth, or set a strong secret
PORT=8000
```

### 2. Deploy Server on Render

```bash
git push origin main
# Render auto-deploys from GitHub
```

### 3. Connect a Tunnel Client from Your Machine

```bash
python -m client.cli \
  --local-port 8080 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id mydevice
```

Expected output:
```
✅ Tunnel established!
   Tunnel ID  : mydevice
   Public URL : https://ngrok-http-clone.onrender.com/t/mydevice
```

### 4. Access Your Local Service Publicly

```bash
curl https://ngrok-http-clone.onrender.com/t/mydevice/api/status
```

---

## Load Testing

### Using Autocannon

```bash
npm install -g autocannon

# Test with proper tunnel ID and path
autocannon -c 100 -d 30 https://ngrok-http-clone.onrender.com/t/mydevice/
```

### Expected Results (with active tunnel client)
- **2xx responses**: All requests should succeed
- **Latency**: 200-400ms average (depending on network)
- **Throughput**: 50-300+ req/s (depending on local service)

### Common Issues

#### ❌ "0 2xx responses, 8373 non 2xx responses"
This means:
1. **No tunnel ID in URL** — You must use `/t/<tunnel-id>/path` format
2. **No active tunnel client** — Start the client with `python -m client.cli ...`
3. **Tunnel ID mismatch** — Verify the tunnel-id matches between client and URL

#### ✅ Fix It
1. Start tunnel client:
   ```bash
   python -m client.cli --local-port 8080 --server wss://ngrok-http-clone.onrender.com/ws/tunnel --tunnel-id mytest
   ```

2. Load test with correct URL:
   ```bash
   autocannon -c 100 -d 30 https://ngrok-http-clone.onrender.com/t/mytest/
   ```

---

## Monitoring

### Check Health
```bash
curl https://ngrok-http-clone.onrender.com/health
# Response: {"status": "ok", "tunnels": 1}
```

### Check Stats
```bash
curl https://ngrok-http-clone.onrender.com/stats
# Response: {"active_tunnels": 1, "max_tunnels": 100, "base_domain": "ngrok-http-clone.onrender.com"}
```

### View API Docs
```
https://ngrok-http-clone.onrender.com/api/docs
```

---

## Troubleshooting

### Issue: Client keeps disconnecting
**Cause**: Network timeout or server-side ping failure  
**Fix**: Check firewall, ensure WebSocket connections are allowed

### Issue: "Tunnel ID not found"
**Cause**: Client not connected or using wrong tunnel-id  
**Fix**: Verify `--tunnel-id` matches in both client startup and request URL

### Issue: High latency / timeouts
**Cause**: Local service unresponsive or network slow  
**Fix**: Check `REQUEST_TIMEOUT_SECONDS` in settings, test local service directly

### Issue: "Request body too large"
**Cause**: Upload exceeds 10 MB limit  
**Fix**: Edit `_MAX_BODY_BYTES` in [http_proxy.py](server/http_proxy.py) if needed
