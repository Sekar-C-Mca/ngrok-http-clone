"""
server/http_proxy.py — Catch-all HTTP route that proxies requests through tunnels.

Routing:
  Every request must carry the tunnel ID in one of two ways (checked in order):
  1. X-Tunnel-ID request header          ← easiest for testing / ESP32
  2. Path prefix  /t/<tunnel-id>/...     ← works on any domain with no DNS setup

The proxy:
  1. Extracts the tunnel ID and the real target path
  2. Looks up the active TunnelSession in TunnelManager
  3. Creates an asyncio.Future and stores it as a pending request
  4. Serialises the HTTP request into a RequestFrame and sends it over the
     client agent's WebSocket
  5. Awaits the Future (with a configurable timeout)
  6. Converts the ResponseFrame result back into a FastAPI Response
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Optional

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from .config import settings
from .models import RequestFrame
from .tunnel_manager import tunnel_manager

logger = logging.getLogger("tunnel.proxy")

router = APIRouter()

_MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB guard


def _extract_tunnel_id(request: Request) -> tuple[Optional[str], str, str]:
    """
    Return (tunnel_id, clean_path, query_string).

    Priority:
      1. X-Tunnel-ID header  → path is the full request path
      2. /t/<id>[/rest]      → path is /rest (or / if no rest)
    """
    # Priority 1: header
    header_id = request.headers.get("x-tunnel-id")
    if header_id:
        return header_id, request.url.path, request.url.query

    # Priority 2: path prefix
    path = request.url.path
    if path.startswith("/t/"):
        parts = path[3:].split("/", 1)  # ["<id>", "rest/of/path"]
        tunnel_id = parts[0]
        real_path = "/" + parts[1] if len(parts) > 1 else "/"
        return tunnel_id, real_path, request.url.query

    return None, path, request.url.query


@router.api_route(
    "/t/{tunnel_id}/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    include_in_schema=False,
)
async def proxy_path_route(tunnel_id: str, path: str, request: Request) -> Response:
    """Handle /t/<tunnel_id>/<path> style routing."""
    return await _forward(tunnel_id, "/" + path, request)


@router.api_route(
    "/t/{tunnel_id}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    include_in_schema=False,
)
async def proxy_root_route(tunnel_id: str, request: Request) -> Response:
    """Handle /t/<tunnel_id> (root) style routing."""
    return await _forward(tunnel_id, "/", request)


@router.api_route(
    "/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
    include_in_schema=False,
)
async def proxy_header_route(path: str, request: Request) -> Response:
    """Fallback catch-all — tunnel_id must be in X-Tunnel-ID header."""
    tunnel_id = request.headers.get("x-tunnel-id")
    if not tunnel_id:
        # If this is a plain root visit (browser / curl /) return a nice page
        active = tunnel_manager.active_count
        domain = settings.base_domain
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>ngrok-http-clone · Tunnel Server</title>
  <style>
    *{{box-sizing:border-box;margin:0;padding:0}}
    body{{font-family:'Segoe UI',system-ui,sans-serif;background:#0f0f0f;color:#e4e4e4;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:2rem}}
    .card{{max-width:680px;width:100%;background:#1a1a1a;border:1px solid #2a2a2a;border-radius:16px;padding:2.5rem}}
    h1{{font-size:1.6rem;font-weight:700;color:#fff;margin-bottom:.4rem}}
    .badge{{display:inline-block;padding:.25rem .75rem;border-radius:999px;font-size:.78rem;font-weight:600;margin-bottom:1.5rem}}
    .online{{background:#14532d;color:#4ade80}}
    .stat{{font-size:2rem;font-weight:700;color:#6366f1;margin-bottom:.25rem}}
    .stat-label{{font-size:.82rem;color:#888;margin-bottom:1.8rem}}
    h2{{font-size:.9rem;font-weight:600;color:#aaa;text-transform:uppercase;letter-spacing:.08em;margin-bottom:.75rem;margin-top:1.5rem}}
    pre{{background:#111;border:1px solid #222;border-radius:8px;padding:1rem;font-size:.82rem;overflow-x:auto;color:#a5f3fc;line-height:1.6}}
    .sep{{border:none;border-top:1px solid #222;margin:1.8rem 0}}
    a{{color:#818cf8;text-decoration:none}}
    .endpoints{{display:grid;grid-template-columns:auto 1fr;gap:.4rem 1rem;font-size:.83rem}}
    .method{{color:#fbbf24;font-weight:600;font-family:monospace}}
    .ep{{color:#94a3b8;font-family:monospace}}
  </style>
</head>
<body>
  <div class="card">
    <h1>🚇 ngrok-http-clone</h1>
    <span class="badge online">● Server online</span>

    <div class="stat">{active}</div>
    <div class="stat-label">Active tunnel(s) right now</div>

    <h2>Connect a client</h2>
    <pre>pip install websockets httpx
python -m client.cli \\
  --server wss://{domain}/ws/tunnel \\
  --local-port 8080 \\
  --tunnel-id mydevice</pre>

    <h2>Send requests through a tunnel</h2>
    <pre># Path-based (recommended)
curl https://{domain}/t/&lt;tunnel-id&gt;/api/status

# Header-based
curl -H 'X-Tunnel-ID: &lt;tunnel-id&gt;' \\
     https://{domain}/api/status</pre>

    <hr class="sep">

    <h2>API endpoints</h2>
    <div class="endpoints">
      <span class="method">GET</span><span class="ep"><a href="/health">/health</a> — server health &amp; tunnel count</span>
      <span class="method">GET</span><span class="ep"><a href="/stats">/stats</a>  — detailed stats</span>
      <span class="method">WS</span> <span class="ep">/ws/tunnel — client agent WebSocket</span>
    </div>
  </div>
</body>
</html>"""
        return HTMLResponse(content=html, status_code=200)
    return await _forward(tunnel_id, "/" + path, request)


# ---------------------------------------------------------------------------
# Core forwarding logic
# ---------------------------------------------------------------------------

async def _forward(tunnel_id: str, path: str, request: Request) -> Response:
    """Forward an HTTP request through the named tunnel and await the response."""

    session = tunnel_manager.get(tunnel_id)
    if session is None:
        return JSONResponse(
            {
                "error": f"Tunnel '{tunnel_id}' not found or not connected.",
                "message": "No active tunnel client is connected with this ID. Start a tunnel client:",
                "command": f"python -m client.cli --local-port 8080 --server wss://{settings.base_domain}/ws/tunnel --tunnel-id {tunnel_id}",
                "active_tunnels": tunnel_manager.active_count,
                "max_tunnels": settings.max_tunnels,
            },
            status_code=502,
        )

    # Read body (guard against huge payloads)
    try:
        body_bytes = await request.body()
        if len(body_bytes) > _MAX_BODY_BYTES:
            return JSONResponse({"error": "Request body too large (max 10 MB)."}, status_code=413)
    except Exception as exc:
        logger.error("Failed to read request body: %s", exc)
        return JSONResponse({"error": "Failed to read request body."}, status_code=400)

    # Sanitise headers — strip hop-by-hop headers that must not be forwarded
    hop_by_hop = {
        "connection", "keep-alive", "transfer-encoding", "te",
        "trailers", "upgrade", "proxy-authorization", "proxy-authenticate",
    }
    fwd_headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in hop_by_hop
    }

    request_id = str(uuid.uuid4())
    frame = RequestFrame.from_raw(
        request_id=request_id,
        method=request.method,
        path=path,
        query=str(request.url.query),
        headers=fwd_headers,
        body_bytes=body_bytes,
    )

    # Create a Future to receive the response
    loop = asyncio.get_event_loop()
    future: asyncio.Future = loop.create_future()
    tunnel_manager.add_pending(session, request_id, future)

    # Send the request frame to the client agent
    try:
        await session.safe_send(frame.model_dump_json())
    except Exception as exc:
        tunnel_manager.cancel_pending(session, request_id)
        logger.error("Tunnel %s: failed to send request frame: %s", tunnel_id, exc)
        return JSONResponse({"error": "Tunnel send error."}, status_code=502)

    # Await the response (with timeout)
    try:
        resp_frame = await asyncio.wait_for(future, timeout=settings.request_timeout_seconds)
    except asyncio.TimeoutError:
        tunnel_manager.cancel_pending(session, request_id)
        logger.warning("Tunnel %s: request %s timed out.", tunnel_id, request_id)
        return JSONResponse({"error": "Tunnel response timeout."}, status_code=504)
    except asyncio.CancelledError:
        # Tunnel disconnected mid-request
        return JSONResponse({"error": "Tunnel disconnected."}, status_code=502)

    # Build and return the HTTP response
    raw_body = resp_frame.decode_body()
    response_headers = {
        k: v for k, v in resp_frame.headers.items()
        # Strip content-encoding to avoid double-decode issues
        if k.lower() not in ("content-encoding", "transfer-encoding", "connection")
    }

    return Response(
        content=raw_body,
        status_code=resp_frame.status,
        headers=response_headers,
        media_type=response_headers.get("content-type"),
    )
