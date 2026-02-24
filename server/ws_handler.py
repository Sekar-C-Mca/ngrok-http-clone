"""
server/ws_handler.py — WebSocket endpoint that tunnel client agents connect to.

Lifecycle per connection:
1. Client sends a RegisterFrame (JSON)
2. Server validates secret, registers the tunnel, sends RegisteredFrame back
3. Two concurrent tasks run for the duration of the connection:
   - reader_task : reads incoming frames from the client
       • ResponseFrame  → resolves the matching pending Future
       • PongFrame      → resets the missed-ping counter
   - keepalive_task : sends PingFrame every N seconds;
       if no pong arrives within 2 * interval, closes the connection
4. On disconnect (any cause), the tunnel is unregistered and all pending
   requests are cancelled (callers get 502).
"""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import WebSocket, WebSocketDisconnect

from .config import settings
from .models import (
    ClientPongFrame,
    FrameType,
    PingFrame,
    RegisteredFrame,
    RegisterFrame,
    ResponseFrame,
    ServerErrorFrame,
)
from .tunnel_manager import TunnelSession, tunnel_manager

logger = logging.getLogger("tunnel.ws_handler")


async def tunnel_ws_endpoint(websocket: WebSocket) -> None:
    """
    Main entry-point for the /ws/tunnel WebSocket route.
    Called by FastAPI for every new client connection.
    """
    await websocket.accept()
    session: TunnelSession | None = None

    try:
        # ----------------------------------------------------------------
        # Step 1: Registration handshake
        # ----------------------------------------------------------------
        raw = await asyncio.wait_for(websocket.receive_text(), timeout=10.0)
        reg_data = json.loads(raw)

        if reg_data.get("type") != FrameType.REGISTER:
            await websocket.send_text(
                ServerErrorFrame(message="First frame must be 'register'.").model_dump_json()
            )
            await websocket.close(code=4000)
            return

        reg = RegisterFrame.model_validate(reg_data)

        # Secret check
        if settings.tunnel_secret and reg.secret != settings.tunnel_secret:
            await websocket.send_text(
                ServerErrorFrame(message="Invalid tunnel secret.").model_dump_json()
            )
            await websocket.close(code=4001)
            return

        # Register with the manager
        try:
            session = await tunnel_manager.register(
                websocket=websocket,
                requested_id=reg.tunnel_id,
                max_tunnels=settings.max_tunnels,
            )
        except ValueError as exc:
            await websocket.send_text(ServerErrorFrame(message=str(exc)).model_dump_json())
            await websocket.close(code=4002)
            return

        # Per-session send lock lives on the session object (tunnel_manager.py).
        # Build the public URL for this tunnel
        scheme = "https" if "render.com" in settings.base_domain else "http"
        public_url = f"{scheme}://{settings.base_domain}/t/{session.tunnel_id}"

        await session.safe_send(
            RegisteredFrame(
                tunnel_id=session.tunnel_id,
                public_url=public_url,
            ).model_dump_json()
        )
        logger.info("Tunnel %s connected — public URL: %s", session.tunnel_id, public_url)

        # ----------------------------------------------------------------
        # Step 2: Run reader + keepalive concurrently
        # ----------------------------------------------------------------
        missed_pings = 0

        async def reader_task() -> None:
            """Receive frames from the client and dispatch them."""
            nonlocal missed_pings
            while True:
                text = await websocket.receive_text()
                try:
                    data = json.loads(text)
                    frame_type = data.get("type")

                    if frame_type == FrameType.RESPONSE:
                        resp = ResponseFrame.model_validate(data)
                        resolved = tunnel_manager.resolve_pending(session, resp.request_id, resp)
                        if not resolved:
                            logger.warning(
                                "Tunnel %s: received response for unknown request_id %s",
                                session.tunnel_id, resp.request_id,
                            )

                    elif frame_type == FrameType.PONG:
                        missed_pings = 0  # reset on pong

                    else:
                        logger.debug("Tunnel %s: unhandled frame type '%s'", session.tunnel_id, frame_type)

                except Exception as exc:
                    logger.error("Tunnel %s: error parsing frame: %s", session.tunnel_id, exc)

        async def keepalive_task() -> None:
            """Send periodic pings; close the connection after 2 missed pongs."""
            nonlocal missed_pings
            while True:
                await asyncio.sleep(settings.ping_interval_seconds)
                missed_pings += 1
                if missed_pings > 2:
                    logger.warning("Tunnel %s: missed %d pings — closing.", session.tunnel_id, missed_pings)
                    await websocket.close(code=1001)
                    return
                try:
                    await session.safe_send(PingFrame().model_dump_json())
                except Exception:
                    return

        # Run both tasks; cancel the other when one finishes/errors.
        reader = asyncio.create_task(reader_task(), name=f"reader-{session.tunnel_id}")
        keepalive = asyncio.create_task(keepalive_task(), name=f"keepalive-{session.tunnel_id}")

        done, pending = await asyncio.wait(
            {reader, keepalive}, return_when=asyncio.FIRST_EXCEPTION
        )
        for task in pending:
            task.cancel()
        # Re-raise if a task failed unexpectedly (not a disconnect)
        for task in done:
            if task.exception() and not isinstance(task.exception(), WebSocketDisconnect):
                logger.debug("Tunnel %s task error: %s", session.tunnel_id, task.exception())

    except WebSocketDisconnect:
        logger.info("Tunnel %s disconnected.", session.tunnel_id if session else "unknown")
    except asyncio.TimeoutError:
        logger.warning("Tunnel registration timed out.")
    except Exception as exc:
        logger.exception("Unexpected error in WS handler: %s", exc)
    finally:
        if session:
            await tunnel_manager.unregister(session.tunnel_id)
