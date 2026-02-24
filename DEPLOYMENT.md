# Deployment & Testing Guide

## Quick Start (Local Testing)

### Terminal 1: Start the Tunnel Server
```bash
cd "Python Server"
source .venv/bin/activate
uvicorn server.main:app --port 8000 --reload
```

### Terminal 2: Start the Demo Service
```bash
cd "Python Server"
source .venv/bin/activate
python demo_server.py --port 8080
```

### Terminal 3: Start the Tunnel Client
```bash
cd "Python Server"
source .venv/bin/activate
python -m client.cli --local-port 8080 --tunnel-id mytest
```

### Terminal 4: Test the Tunnel
```bash
curl http://localhost:8000/t/mytest/
```

---

## Production Load Testing

### Step 1: Start Demo Service Locally
```bash
python demo_server.py --port 8080
```

### Step 2: Connect Client to Production
```bash
python -m client.cli \
  --local-port 8080 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id demo
```

### Step 3: Run Load Test
```bash
npm install -g autocannon
autocannon -c 100 -d 30 https://ngrok-http-clone.onrender.com/t/demo/
```

### Expected Results ✅
**~280 requests/second with 0 errors when tunnel client is connected**

---

## Why You Saw Errors

When you ran the load test **without a tunnel client connected**, the server correctly returned **502 Bad Gateway**:

```
Tunnel 'mytest' not found or not connected.
No active tunnel client is connected with this ID.
Start a tunnel client: python -m client.cli ...
```

This is **correct behavior**. A tunnel server requires an active client to forward requests to.

---

## Server Health Checks

```bash
curl https://ngrok-http-clone.onrender.com/health
curl https://ngrok-http-clone.onrender.com/stats
```

---

## Troubleshooting

| Issue | Solution |
|-------|----------|
| **502 Bad Gateway** | Start tunnel client: `python -m client.cli ...` |
| **400 No tunnel ID** | Use path: `/t/mytunnel/path` or header: `X-Tunnel-ID: mytunnel` |
| **Client disconnects** | Check firewall for WebSocket |
| **High latency** | Test local service directly on port 8080 |
