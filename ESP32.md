# ESP32 Integration Guide

## 🎯 Goal

Expose your ESP32's HTTP server to the internet using the tunnel.

**Example:** Temperature sensor on ESP32 → accessible at `https://ngrok-http-clone.onrender.com/t/esp32-sensor/`

---

## 📋 Prerequisites

- ✅ Tunnel server running on Render: `https://ngrok-http-clone.onrender.com`
- ✅ ESP32 with HTTP server running on port 80 (or custom port)
- ✅ ESP32 connected to WiFi with a static IP (e.g., `192.168.1.100`)
- ✅ Python tunnel client on your PC/Mac/Linux

---

## 🔧 Setup Steps

### Step 1: Find Your ESP32's IP Address

```bash
# Scan your network for ESP32 (replace with your network)
arp-scan -l | grep -i esp

# Or check your router's device list
# Look for device named "esp32" or similar
# Example IP: 192.168.1.100
```

Or in your ESP32 code, print the IP:
```python
import network
sta_if = network.WLAN(network.STA_IF)
print(sta_if.ifconfig())  # Shows: ('192.168.1.100', '255.255.255.0', ...)
```

### Step 2: Verify ESP32 is Running HTTP Server

From your PC:
```bash
curl http://192.168.1.100:80/
# Should return something from your ESP32
```

If it fails, ESP32 isn't running HTTP server or IP is wrong.

### Step 3: Start Tunnel Client (From Your PC)

Replace `192.168.1.100` with your actual ESP32 IP:

```bash
cd "Python Server"
source .venv/bin/activate

python -m client.cli \
  --local-port 80 \
  --local-host 192.168.1.100 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id esp32-sensor \
  --verbose
```

Expected output:
```
🔌 Connecting to tunnel server: wss://ngrok-http-clone.onrender.com/ws/tunnel
    Local target: http://192.168.1.100:80
✅ Tunnel established!
   Tunnel ID  : esp32-sensor
   Public URL : https://ngrok-http-clone.onrender.com/t/esp32-sensor
```

### Step 4: Access Your ESP32 from Internet

```bash
# From anywhere in the world:
curl https://ngrok-http-clone.onrender.com/t/esp32-sensor/

# Or test specific endpoint:
curl https://ngrok-http-clone.onrender.com/t/esp32-sensor/api/temperature
```

---

## 📱 Example: Temperature Sensor ESP32

### ESP32 Code (MicroPython)

```python
from machine import ADC, Pin
import network
import ujson
from microdot import Microdot

app = Microdot()
temp_sensor = ADC(Pin(32))  # GPIO32 for temperature

@app.route('/')
async def index(request):
    return 'ESP32 Temperature Sensor'

@app.route('/api/temperature')
async def get_temperature(request):
    # Read analog value and convert to temperature
    raw = temp_sensor.read()
    temp = (raw / 4095.0) * 100.0  # Scale to 0-100°C
    
    return ujson.dumps({
        'temperature': round(temp, 2),
        'unit': 'celsius',
        'raw': raw
    })

@app.route('/api/status')
async def status(request):
    sta_if = network.WLAN(network.STA_IF)
    return ujson.dumps({
        'status': 'ok',
        'ip': sta_if.ifconfig()[0],
        'mac': sta_if.config('mac').hex()
    })

if __name__ == '__main__':
    # Connect to WiFi
    sta_if = network.WLAN(network.STA_IF)
    if not sta_if.isconnected():
        sta_if.connect('YOUR_SSID', 'YOUR_PASSWORD')
        while not sta_if.isconnected():
            pass
    
    print(f'Connected! IP: {sta_if.ifconfig()[0]}')
    
    # Start HTTP server on port 80
    app.run(host='0.0.0.0', port=80)
```

### Access Sensor from Internet

Terminal 1: Start tunnel client
```bash
python -m client.cli \
  --local-port 80 \
  --local-host 192.168.1.100 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id esp32-sensor
```

Terminal 2: Query sensor
```bash
# Get temperature
curl https://ngrok-http-clone.onrender.com/t/esp32-sensor/api/temperature
# {"temperature": 25.3, "unit": "celsius", "raw": 2500}

# Get ESP32 status
curl https://ngrok-http-clone.onrender.com/t/esp32-sensor/api/status
# {"status": "ok", "ip": "192.168.1.100", "mac": "..."}

# Get root
curl https://ngrok-http-clone.onrender.com/t/esp32-sensor/
# ESP32 Temperature Sensor
```

---

## 🔐 Secure with Authentication

### Option 1: Use Tunnel Secret (Recommended)

**Server side (Render):**
1. Add environment variable: `TUNNEL_SECRET=mySecretKey123!`
2. Redeploy

**Client side:**
```bash
python -m client.cli \
  --local-port 80 \
  --local-host 192.168.1.100 \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id esp32 \
  --secret mySecretKey123!
```

Without the secret, connection fails with: `HTTP 401 Invalid tunnel secret`

### Option 2: HTTP Basic Auth on ESP32

Add to your ESP32 endpoint:

```python
@app.route('/api/temperature')
async def get_temperature(request):
    # Check Authorization header
    auth = request.headers.get('Authorization', '')
    if not auth.startswith('Bearer '):
        return {'error': 'Unauthorized'}, 401
    
    token = auth[7:]  # Remove 'Bearer '
    if token != 'mytoken123':
        return {'error': 'Invalid token'}, 401
    
    # Return data
    return {...}
```

Access with token:
```bash
curl -H 'Authorization: Bearer mytoken123' \
  https://ngrok-http-clone.onrender.com/t/esp32/api/temperature
```

---

## 🛡️ Best Practices

1. **Use Static IP for ESP32** → Set fixed IP in router DHCP settings
2. **Keep Tunnel Client Running** → Use systemd/supervisor on PC for auto-restart
3. **Monitor Connection** → Check stats endpoint regularly
4. **Use HTTPS Only** → Always use `wss://` (WebSocket Secure)
5. **Enable Authentication** → Set TUNNEL_SECRET on server

---

## 📊 Monitor ESP32 Status

```bash
# Check if your tunnel is active
curl https://ngrok-http-clone.onrender.com/stats

# Should show:
{
  "active_tunnels": 1,
  "max_tunnels": 100,
  "base_domain": "ngrok-http-clone.onrender.com"
}

# If "active_tunnels": 0, your client disconnected
```

---

## 🐛 Troubleshooting

| Problem | Solution |
|---------|----------|
| **Can't reach ESP32 locally** | Check IP with `arp-scan` or router |
| **"Connection lost" repeatedly** | Check WiFi signal on ESP32 |
| **Wrong IP/Port** | Verify with `curl http://192.168.1.100:80/` |
| **Tunnel shows but requests fail** | Check ESP32's HTTP server logs |
| **"Tunnel not connected" error** | Start tunnel client first |
| **Authentication fails** | Verify TUNNEL_SECRET matches |

---

## 🚀 Production Checklist

- [ ] ESP32 has fixed static IP in router
- [ ] HTTP server running on ESP32
- [ ] Can curl ESP32 locally
- [ ] Tunnel client connects successfully
- [ ] Can access ESP32 via public URL
- [ ] TUNNEL_SECRET is set on server
- [ ] Tunnel client has `--secret` flag
- [ ] Monitoring stats endpoint regularly

---

## 📱 Advanced: Multiple ESP32 Devices

Connect multiple ESP32s at once:

**Terminal 1:**
```bash
python -m client.cli --local-host 192.168.1.100 --local-port 80 \
  --server wss://... --tunnel-id esp32-device1
```

**Terminal 2:**
```bash
python -m client.cli --local-host 192.168.1.101 --local-port 80 \
  --server wss://... --tunnel-id esp32-device2
```

**Terminal 3:**
```bash
python -m client.cli --local-host 192.168.1.102 --local-port 80 \
  --server wss://... --tunnel-id esp32-device3
```

Access each independently:
```bash
curl https://ngrok-http-clone.onrender.com/t/esp32-device1/api/temperature
curl https://ngrok-http-clone.onrender.com/t/esp32-device2/api/temperature
curl https://ngrok-http-clone.onrender.com/t/esp32-device3/api/temperature
```

---

## 📚 Reference

**Command Template:**
```bash
python -m client.cli \
  --local-port PORT \
  --local-host IP_ADDRESS \
  --server wss://ngrok-http-clone.onrender.com/ws/tunnel \
  --tunnel-id DEVICE_NAME \
  --secret YOUR_SECRET \
  --verbose
```

**Parameters:**
- `local-port`: ESP32's HTTP port (usually 80)
- `local-host`: ESP32's IP on WiFi network
- `tunnel-id`: Name to identify this ESP32
- `secret`: Optional authentication

---

**Your ESP32 is now accessible from anywhere on the internet! 🌍**
