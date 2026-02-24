"""
demo_server.py — Simple HTTP server for load testing the tunnel.

Run this on your local machine to have something for the tunnel client to forward to.

Usage:
    python demo_server.py --port 8080

Then in another terminal:
    python -m client.cli --local-port 8080 --server wss://ngrok-http-clone.onrender.com/ws/tunnel --tunnel-id demo

Then load test:
    autocannon -c 100 -d 30 https://ngrok-http-clone.onrender.com/t/demo/
"""
import argparse
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime


class DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        """Handle GET requests."""
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        
        response = {
            "status": "ok",
            "message": "Tunnel is working!",
            "path": self.path,
            "timestamp": datetime.utcnow().isoformat(),
            "method": self.command,
        }
        self.wfile.write(json.dumps(response).encode())

    def do_POST(self):
        """Handle POST requests."""
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)
        
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        
        response = {
            "status": "ok",
            "message": "POST received",
            "path": self.path,
            "body_size": len(body),
            "timestamp": datetime.utcnow().isoformat(),
        }
        self.wfile.write(json.dumps(response).encode())

    def do_PUT(self):
        """Handle PUT requests."""
        self.do_POST()

    def do_DELETE(self):
        """Handle DELETE requests."""
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        
        response = {
            "status": "deleted",
            "path": self.path,
            "timestamp": datetime.utcnow().isoformat(),
        }
        self.wfile.write(json.dumps(response).encode())

    def do_HEAD(self):
        """Handle HEAD requests."""
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()

    def log_message(self, format, *args):
        """Suppress default logging."""
        pass


def main():
    parser = argparse.ArgumentParser(description="Demo HTTP server for tunnel load testing")
    parser.add_argument("--port", type=int, default=8080, help="Port to listen on")
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind to")
    args = parser.parse_args()
    
    server = HTTPServer((args.host, args.port), DemoHandler)
    print(f"✅ Demo server listening on http://{args.host}:{args.port}")
    print(f"   Connect tunnel client with:")
    print(f"   python -m client.cli --local-port {args.port} --server wss://ngrok-http-clone.onrender.com/ws/tunnel --tunnel-id demo")
    print(f"   Then load test with:")
    print(f"   autocannon -c 100 -d 30 https://ngrok-http-clone.onrender.com/t/demo/")
    
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n✋ Server stopped")
        server.server_close()


if __name__ == "__main__":
    main()
