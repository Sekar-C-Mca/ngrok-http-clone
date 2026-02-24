"""
tests/integration_test.py — End-to-end integration test.

Tests a full round-trip: public HTTP request → tunnel server → client agent
→ local echo server → response back through the chain.

Run:
    # Terminal 1
    uvicorn server.main:app --port 8000

    # Terminal 2 (starts automatically in this script via subprocess)
    python -m client.cli --local-port 9999 --server ws://localhost:8000/ws/tunnel

    # Then:
    pytest tests/integration_test.py -v -s

Or run standalone:
    python tests/integration_test.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import sys
import time
from pathlib import Path
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

# ---------------------------------------------------------------------------
# Minimal echo server that runs in a background thread
# ---------------------------------------------------------------------------

ECHO_PORT = 9999
SERVER_PORT = 8001   # use 8001 to avoid conflicting with a real server on 8000


class EchoHandler(BaseHTTPRequestHandler):
    """Returns request details as JSON."""

    def do_GET(self):
        self._respond()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(length).decode("utf-8", errors="replace") if length else ""
        self._respond(body=body)

    def do_PUT(self):
        self.do_POST()

    def _respond(self, body=""):
        payload = json.dumps({
            "method": self.command,
            "path": self.path,
            "echo_body": body,
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format, *args):
        pass   # silence default logging


def start_echo_server():
    server = HTTPServer(("127.0.0.1", ECHO_PORT), EchoHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


# ---------------------------------------------------------------------------
# Programmatic tunnel server + client (in-process for testing)
# ---------------------------------------------------------------------------

async def _run_tunnel_server():
    """Start the FastAPI tunnel server with uvicorn."""
    import uvicorn
    from server.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=SERVER_PORT, log_level="warning")
    server = uvicorn.Server(config)
    await server.serve()


async def _run_tunnel_client(tunnel_id: str) -> str:
    """Connect a TunnelClient and return the assigned public URL."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from client.tunnel_client import TunnelClient

    client = TunnelClient(
        server_url=f"ws://127.0.0.1:{SERVER_PORT}/ws/tunnel",
        local_port=ECHO_PORT,
        tunnel_id=tunnel_id,
        max_retries=0,
    )
    # Run client in background task; let it stay connected
    asyncio.create_task(client.run())
    await asyncio.sleep(0.5)   # wait for handshake
    return f"http://127.0.0.1:{SERVER_PORT}/t/{tunnel_id}"


# ---------------------------------------------------------------------------
# Integration test fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def echo_server():
    srv = start_echo_server()
    yield srv
    srv.shutdown()


@pytest.mark.asyncio
async def test_full_round_trip(echo_server):
    """One GET request through the tunnel returns the echo response."""
    tunnel_id = "inttest1"
    base_url = await _run_tunnel_client(tunnel_id)
    await asyncio.sleep(0.3)

    async with httpx.AsyncClient() as http:
        resp = await http.get(f"{base_url}/hello?x=1")

    assert resp.status_code == 200
    data = resp.json()
    assert data["method"] == "GET"
    assert "/hello" in data["path"]


@pytest.mark.asyncio
async def test_post_with_body(echo_server):
    """POST body is forwarded and echoed back correctly."""
    tunnel_id = "inttest2"
    await _run_tunnel_client(tunnel_id)
    await asyncio.sleep(0.3)

    async with httpx.AsyncClient() as http:
        resp = await http.post(
            f"http://127.0.0.1:{SERVER_PORT}/t/{tunnel_id}/data",
            json={"sensor": "temperature", "value": 24.5},
        )

    assert resp.status_code == 200
    assert resp.json()["echo_body"] != ""


@pytest.mark.asyncio
async def test_concurrent_requests(echo_server):
    """50 concurrent GET requests all succeed (proves multiplexing works)."""
    tunnel_id = "inttest3"
    base_url = await _run_tunnel_client(tunnel_id)
    await asyncio.sleep(0.3)

    async def single_request(i: int):
        async with httpx.AsyncClient() as http:
            r = await http.get(f"{base_url}/item/{i}")
            assert r.status_code == 200
            return r.json()["path"]

    paths = await asyncio.gather(*[single_request(i) for i in range(50)])
    assert len(paths) == 50
    assert all(f"/item/{i}" in paths[i] for i in range(50))


@pytest.mark.asyncio
async def test_unknown_tunnel_returns_502():
    """Accessing a non-existent tunnel ID returns 502."""
    async with httpx.AsyncClient() as http:
        resp = await http.get(
            f"http://127.0.0.1:{SERVER_PORT}/t/doesnotexist/",
        )
    assert resp.status_code == 502


# ---------------------------------------------------------------------------
# Standalone runner
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    echo_srv = start_echo_server()
    print(f"Echo server on :{ECHO_PORT}")
    print(f"Run the tunnel server: uvicorn server.main:app --port {SERVER_PORT}")
    print(f"Run the client: python -m client.cli --local-port {ECHO_PORT} --server ws://127.0.0.1:{SERVER_PORT}/ws/tunnel")
    print("Then: pytest tests/integration_test.py -v -s")
    echo_srv.serve_forever()
