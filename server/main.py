"""
server/main.py — FastAPI application entry point.

Routes:
  GET  /health         — liveness check for Render health-check pings
  GET  /stats          — active tunnel count (useful for monitoring)
  WS   /ws/tunnel      — tunnel client agent WebSocket endpoint
  *    /t/{id}/{path}  — path-prefix HTTP proxy
  *    /{path}         — header-based HTTP proxy (X-Tunnel-ID)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .config import settings
from .http_proxy import router as proxy_router
from .tunnel_manager import tunnel_manager
from .ws_handler import tunnel_ws_endpoint

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger("tunnel.main")


# ---------------------------------------------------------------------------
# Application
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info(
        "HTTP Tunnel Server starting — base domain: %s | max tunnels: %d",
        settings.base_domain,
        settings.max_tunnels,
    )
    yield
    logger.info("HTTP Tunnel Server shutting down.")


app = FastAPI(
    title="HTTP Tunnel Server",
    description=(
        "ngrok-like HTTP tunneling service. "
        "Connect a client agent via WebSocket, expose local HTTP servers to the internet."
    ),
    version="1.0.0",
    lifespan=lifespan,
    # Disable default /docs interference with catch-all routes
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
)

# Allow all origins — tighten in production if needed
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Management endpoints (registered BEFORE the catch-all proxy router)
# ---------------------------------------------------------------------------

@app.get("/health", tags=["management"])
async def health() -> JSONResponse:
    """Liveness probe for Render."""
    return JSONResponse({"status": "ok", "tunnels": tunnel_manager.active_count})


@app.get("/stats", tags=["management"])
async def stats() -> JSONResponse:
    """Basic monitoring endpoint."""
    return JSONResponse({
        "active_tunnels": tunnel_manager.active_count,
        "max_tunnels": settings.max_tunnels,
        "base_domain": settings.base_domain,
    })


# ---------------------------------------------------------------------------
# WebSocket endpoint for tunnel client agents
# ---------------------------------------------------------------------------

@app.websocket("/ws/tunnel")
async def ws_tunnel(websocket: WebSocket) -> None:
    await tunnel_ws_endpoint(websocket)


# ---------------------------------------------------------------------------
# HTTP proxy routes (must come LAST — contains catch-all)
# ---------------------------------------------------------------------------

app.include_router(proxy_router)


# ---------------------------------------------------------------------------
# Local development entry-point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    uvicorn.run(
        "server.main:app",
        host="0.0.0.0",
        port=settings.port,
        reload=True,
        log_level="info",
    )
