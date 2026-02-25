# Complete Setup Guide: Local Testing → Production → ESP32

## 🔴 ISSUE: Why Your Connection Failed

Your production server is returning `base_domain: localhost:8000` but it should return `ngrok-http-clone.onrender.com`.

**Why this matters:** The server tells the client what public URL to use. When it says `localhost:8000`, the client thinks the tunnel is at localhost (which doesn't exist on the internet).

---

## ✅ STEP 1: Test Locally First (Recommended)

### Terminal 1: Start Tunnel Server Locally
```bash
cd "Python Server"
source .venv/bin/activate
uvicorn server.main:app --port 8000 --reload
```

Expected output:
```
Uvicorn running on http://127.0.0.1:8000
```

### Terminal 2: Start Demo Service
```bash
cd "Python Server"
source .venv/bin/activate
python demo_server.py --port 8080
```

### Terminal 3: Connect Client to Local Server
```bash
cd "Python Server"
source .venv/bin/activate
python -m client.cli \
  --local-port 8080 \
  --server ws://localhost:8000/ws/tunnel \
  --tunnel-id mytest
```

Expected output:
```
✅ Tunnel established!
   Tunnel ID  : mytest
   Public URL : http://localhost:8000/t/mytest
```

### Terminal 4: Test It Works
```bash
curl http://localhost:8000/t/mytest/
```

Expected response:
```json
{
  "status": "ok",
  "message": "Tunnel is working!",
  "path": "/",
  "timestamp": "2026-02-25T14:30:00.000000"
}
```

---

## 🚀 STEP 2: Deploy to Render (Production)

### Fix Render Configuration

Your Render environment variables are **incorrect**. Go to:
1. Render Dashboard → Your Service
2. Environment → Edit
3. **Add/Update these variables:**

```
BASE_DOMAIN=ngrok-http-clone.onrender.com
MAX_TUNNELS=100
REQUEST_TIMEOUT_SECONDS=30
PING_INTERVAL_SECONDS=20
TUNNEL_SECRET=your-secret-key-here
```

**IMPORTANT:** After changing, Render will auto-redeploy. Wait ~30 seconds.

### Verify the Fix
```bash
# Should now show ngrok-http-clone.onrender.com (not localhost)
curl https://ngrok-http-clone.onrender.com/stats
```

Expected:
```json
{
  "active_tunnels": 0,
  "max_tunnels": 100,
  "base_domain": "ngrok-http-clone.onrender.com"
}
```

### Connect Client to Production
```bash
cd "Python Server"
source .venv/bin/activate
python -m client.cli \
  --local-port 8080 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id mytest
```

Expected output (NOW WITH CORRECT PUBLIC URL):
```
✅ Tunnel established!
   Tunnel ID  : mytest
   Public URL : https://ngrok-http-clone.onrender.com/t/mytest
```

---

## 📱 STEP 3: Setup for ESP32

### Option A: ESP32 Running MicroPython (Simple)

On your **PC/Mac/Linux**, run the tunnel client pointing to your ESP32's HTTP service:

```bash
python -m client.cli \
  --local-port 80 \
  --local-host 192.168.1.100 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id esp32-device
```

Replace:
- `192.168.1.100` → Your ESP32's IP address on WiFi
- `--tunnel-id esp32-device` → Any unique ID you want

Now access your ESP32 publicly:
```bash
curl https://ngrok-http-clone.onrender.com/t/esp32-device/
```

### Option B: Python Tunnel Client Running on ESP32 (Advanced)

If your ESP32 has Python (e.g., running on a companion Raspberry Pi):

```bash
# On Raspberry Pi connected to your network:
python -m client.cli \
  --local-port 80 \
  --local-host 192.168.1.42 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id esp32
```

### Option C: Running Your Own Python Service on Pi

Create a simple HTTP server on Raspberry Pi:

```bash
# On Raspberry Pi:
python demo_server.py --port 8080

# On same Raspberry Pi:
python -m client.cli \
  --local-port 8080 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id pi-sensor
```

Access from anywhere:
```bash
curl https://ngrok-http-clone.onrender.com/t/pi-sensor/api/temperature
```

---

## 🔐 Security: Using Shared Secret

### Set Secret on Server (Render)

Add to Render environment:
```
TUNNEL_SECRET=mySecretKey123!
```

Redeploy.

### Connect Client with Secret

```bash
python -m client.cli \
  --local-port 8080 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id esp32 \
  --secret mySecretKey123!
```

Without the correct secret, connection is rejected.

---

## 📊 Full Example: Temperature Sensor on ESP32

### 1. ESP32 HTTP Server
```python
# On ESP32 running MicroPython
from umachine import ADC
import ujson

# Simulate sensor
def get_temperature():
    return {"temp": 25.3, "humidity": 60}

@app.route('/api/sensor')
def sensor():
    return ujson.dumps(get_temperature())
```

### 2. Tunnel It
```bash
# From your PC:
python -m client.cli \
  --local-port 80 \
  --local-host 192.168.1.42 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id esp32-sensor
```

### 3. Access from Internet
```bash
curl https://ngrok-http-clone.onrender.com/t/esp32-sensor/api/sensor

# Response:
{"temp": 25.3, "humidity": 60}
```

---

## 🧪 Quick Test Checklist

- [ ] Local server runs on `http://localhost:8000`
- [ ] Demo service responds on `http://localhost:8080`
- [ ] Client connects and shows public URL
- [ ] Can reach tunnel at `http://localhost:8000/t/<id>/`
- [ ] Render `BASE_DOMAIN` is set to `ngrok-http-clone.onrender.com`
- [ ] Production client shows correct public URL
- [ ] Can reach production tunnel at `https://ngrok-http-clone.onrender.com/t/<id>/`

---

## 🔧 Troubleshooting

| Problem | Solution |
|---------|----------|
| **"Connection lost" error** | Check BASE_DOMAIN on Render, wait for redeploy |
| **"localhost:8000" shown as public URL** | BASE_DOMAIN not set on Render |
| **ESP32 can't connect** | Use correct IP, check WiFi firewall |
| **Authentication fails** | TUNNEL_SECRET mismatch between server and client |
| **Timeout on requests** | Increase REQUEST_TIMEOUT_SECONDS in Render env |

---

## 📚 Reference

**Local Testing:**
```bash
python -m client.cli --local-port 8080 --server ws://localhost:8000/ws/tunnel --tunnel-id test
```

**Production:**
```bash
python -m client.cli --local-port 8080 --server wss://ngrok-http-clone.onrender.com/ws/tunnel --tunnel-id test
```

**ESP32 (from PC):**
```bash
python -m client.cli --local-port 80 --local-host 192.168.1.42 --server wss://ngrok-http-clone.onrender.com/ws/tunnel --tunnel-id esp32
```

---

**That's it! You now have a complete ngrok clone that works with ESP32! 🚀**
