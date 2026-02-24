"""
client/tunnel_client.py — Async tunnel client agent.

Connects to the Tunnel Server via WebSocket, receives forwarded HTTP request
frames, makes the real HTTP call to the local service, and sends response
frames back.

Key design points:
• Each incoming RequestFrame is handled in its own asyncio Task → true
  concurrent multiplexing with no head-of-line blocking.
• Exponential back-off reconnection is built in.
• Keepalive: replies to server PingFrames with PongFrames.
• Bodies are base64-encoded to match the server-side protocol.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import sys
from typing import Optional

import httpx
import websockets
from websockets.exceptions import ConnectionClosedError, ConnectionClosedOK

logger = logging.getLogger("tunnel.client")


# ---------------------------------------------------------------------------
# Protocol helpers (mirrors server/models.py without importing FastAPI)
# ---------------------------------------------------------------------------

def _make_response_frame(request_id: str, status: int, headers: dict, body: bytes) -> str:
    return json.dumps({
        "type": "response",
        "request_id": request_id,
        "status": status,
        "headers": {k: v for k, v in headers.items()},
        "body": base64.b64encode(body).decode(),
    })


def _make_register_frame(tunnel_id: Optional[str], secret: str) -> str:
    frame: dict = {"type": "register", "secret": secret}
    if tunnel_id:
        frame["tunnel_id"] = tunnel_id
    return json.dumps(frame)


def _make_pong_frame() -> str:
    return json.dumps({"type": "pong"})


# ---------------------------------------------------------------------------
# Main TunnelClient class
# ---------------------------------------------------------------------------

class TunnelClient:
    """
    Persistent tunnel client.

    Parameters
    ----------
    server_url : str
        WebSocket URL of the tunnel server, e.g. ``ws://localhost:8000/ws/tunnel``
        or ``wss://http-tunnel-server.onrender.com/ws/tunnel``.
    local_port : int
        Port of the local HTTP service to expose.
    local_host : str
        Host of the local service (default ``127.0.0.1``).
    tunnel_id : str | None
        Desired tunnel ID; server assigns one if not provided.
    secret : str
        Shared secret (leave empty if server auth is disabled).
    max_retries : int
        ``-1`` for infinite reconnection.
    """

    def __init__(
        self,
        server_url: str,
        local_port: int,
        local_host: str = "127.0.0.1",
        tunnel_id: Optional[str] = None,
        secret: str = "",
        max_retries: int = -1,
    ) -> None:
        self.server_url = server_url
        self.local_base_url = f"http://{local_host}:{local_port}"
        self.tunnel_id = tunnel_id
        self.secret = secret
        self.max_retries = max_retries

        self._http: Optional[httpx.AsyncClient] = None
        self._ws = None
        self._assigned_id: Optional[str] = None
        self._public_url: Optional[str] = None

    # ------------------------------------------------------------------
    # Public entry-point
    # ------------------------------------------------------------------

    async def run(self) -> None:
        """Connect and run forever (with reconnection)."""
        attempt = 0
        backoff = 1.0

        async with httpx.AsyncClient(
            base_url=self.local_base_url,
            timeout=httpx.Timeout(30.0),
            follow_redirects=False,
        ) as http_client:
            self._http = http_client

            while self.max_retries < 0 or attempt <= self.max_retries:
                try:
                    await self._connect_and_serve()
                    backoff = 1.0   # reset on clean session
                except (ConnectionClosedError, ConnectionClosedOK, OSError) as exc:
                    logger.warning("Connection lost: %s. Reconnecting in %.1fs …", exc, backoff)
                except Exception as exc:
                    logger.error("Unexpected error: %s. Reconnecting in %.1fs …", exc, backoff)

                attempt += 1
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 60.0)   # cap at 60 s

    # ------------------------------------------------------------------
    # Single connection session
    # ------------------------------------------------------------------

    async def _connect_and_serve(self) -> None:
        logger.info("Connecting to %s …", self.server_url)

        async with websockets.connect(
            self.server_url,
            ping_interval=None,    # we handle keepalive ourselves
            ping_timeout=None,
            max_size=16 * 1024 * 1024,   # 16 MB max frame
        ) as ws:
            self._ws = ws

            # ---- Registration handshake ----
            await ws.send(_make_register_frame(self.tunnel_id, self.secret))
            raw = await ws.recv()
            ack = json.loads(raw)

            if ack.get("type") == "error":
                logger.error("Server rejected registration: %s", ack.get("message"))
                return

            if ack.get("type") != "registered":
                logger.error("Unexpected handshake response: %s", ack)
                return

            self._assigned_id = ack["tunnel_id"]
            self._public_url = ack["public_url"]

            print(f"\n✅  Tunnel established!")
            print(f"    Tunnel ID  : {self._assigned_id}")
            print(f"    Public URL : {self._public_url}")
            print(f"    Forwarding : {self._public_url} → {self.local_base_url}")
            print(f"\n    Press Ctrl+C to disconnect.\n", flush=True)

            # ---- Main receive loop ----
            await self._receive_loop(ws)

    async def _receive_loop(self, ws) -> None:
        """Read frames from the server and dispatch them concurrently."""
        async for raw in ws:
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                logger.warning("Malformed frame from server: %s", exc)
                continue

            frame_type = data.get("type")

            if frame_type == "request":
                # Handle each request in a separate task — true concurrency
                asyncio.create_task(self._handle_request(ws, data))

            elif frame_type == "ping":
                try:
                    await ws.send(_make_pong_frame())
                except Exception:
                    pass

            else:
                logger.debug("Unhandled server frame type: %s", frame_type)

    async def _handle_request(self, ws, data: dict) -> None:
        """Forward one request to the local service and send back the response."""
        request_id = data.get("request_id", "unknown")

        try:
            method = data["method"]
            path = data.get("path", "/")
            query = data.get("query", "")
            headers = data.get("headers", {})
            body_b64 = data.get("body", "")

            # Decode body
            body_bytes = base64.b64decode(body_b64) if body_b64 else b""

            # Build target URL
            url = path
            if query:
                url = f"{path}?{query}"

            # Strip hop-by-hop and host headers before forwarding locally
            hop_by_hop = {
                "host", "connection", "keep-alive", "transfer-encoding",
                "te", "trailers", "upgrade", "content-length",
            }
            fwd_headers = {k: v for k, v in headers.items() if k.lower() not in hop_by_hop}

            # Make the local HTTP request
            local_resp = await self._http.request(
                method=method,
                url=url,
                headers=fwd_headers,
                content=body_bytes,
            )

            resp_body = local_resp.content
            resp_headers = dict(local_resp.headers)

            logger.info(
                "%s %s → %d (%d bytes)",
                method, path, local_resp.status_code, len(resp_body),
            )

        except httpx.ConnectError:
            logger.error("Cannot connect to local service at %s", self.local_base_url)
            resp_body = b'{"error": "Local service unreachable"}'
            resp_headers = {"content-type": "application/json"}
            local_resp = type("R", (), {"status_code": 502})()

        except Exception as exc:
            logger.exception("Error forwarding request %s: %s", request_id, exc)
            resp_body = b'{"error": "Client forwarding error"}'
            resp_headers = {"content-type": "application/json"}
            local_resp = type("R", (), {"status_code": 500})()

        # Send response frame back to server
        try:
            frame = _make_response_frame(
                request_id=request_id,
                status=local_resp.status_code,
                headers=resp_headers,
                body=resp_body,
            )
            await ws.send(frame)
        except Exception as exc:
            logger.error("Failed to send response frame for %s: %s", request_id, exc)
