"""
server/tunnel_manager.py — Registry of active tunnel connections.

TunnelManager maintains a mapping of tunnel_id → TunnelSession.
Each TunnelSession holds:
  • The live WebSocket connection to the remote client agent
  • A dict of pending asyncio.Futures keyed by request_id (for multiplexing)

Thread-safety: all operations are guarded by asyncio.Lock since FastAPI / uvicorn
runs in a single event-loop thread per worker.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass, field
from typing import Dict, Optional

from fastapi import WebSocket

logger = logging.getLogger("tunnel.manager")


@dataclass
class TunnelSession:
    tunnel_id: str
    websocket: WebSocket
    # Maps request_id → Future that the HTTP proxy awaits
    pending: Dict[str, asyncio.Future] = field(default_factory=dict)
    # Serialises concurrent WebSocket sends — prevents frame interleaving
    # under high load when many request futures resolve simultaneously.
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def safe_send(self, text: str) -> None:
        """Send a text frame; serialised to prevent concurrent write corruption."""
        async with self.send_lock:
            await self.websocket.send_text(text)


class TunnelManager:
    """Singleton registry for all active tunnel sessions."""

    def __init__(self) -> None:
        self._sessions: Dict[str, TunnelSession] = {}
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------------
    # Registration / lifecycle
    # ------------------------------------------------------------------

    async def register(
        self,
        websocket: WebSocket,
        requested_id: Optional[str] = None,
        max_tunnels: int = 100,
    ) -> TunnelSession:
        """
        Register a new tunnel client.

        Returns the newly created TunnelSession (with an assigned tunnel_id).
        Raises ValueError if the tunnel limit is exceeded or the requested ID
        is already taken.
        """
        async with self._lock:
            if len(self._sessions) >= max_tunnels:
                raise ValueError(f"Tunnel limit of {max_tunnels} reached.")

            if requested_id:
                if requested_id in self._sessions:
                    raise ValueError(f"Tunnel ID '{requested_id}' is already in use.")
                tunnel_id = requested_id
            else:
                # Generate a short, URL-safe, random ID (8 hex chars)
                tunnel_id = uuid.uuid4().hex[:8]
                while tunnel_id in self._sessions:
                    tunnel_id = uuid.uuid4().hex[:8]

            session = TunnelSession(tunnel_id=tunnel_id, websocket=websocket)
            self._sessions[tunnel_id] = session
            logger.info("Registered tunnel: %s  (total active: %d)", tunnel_id, len(self._sessions))
            return session

    async def unregister(self, tunnel_id: str) -> None:
        """Remove a tunnel and cancel all its pending request futures."""
        async with self._lock:
            session = self._sessions.pop(tunnel_id, None)
            if session is None:
                return
            # Cancelling pending futures causes the HTTP proxy to return 502.
            for fut in session.pending.values():
                if not fut.done():
                    fut.cancel()
            logger.info("Unregistered tunnel: %s  (total active: %d)", tunnel_id, len(self._sessions))

    # ------------------------------------------------------------------
    # Lookup
    # ------------------------------------------------------------------

    def get(self, tunnel_id: str) -> Optional[TunnelSession]:
        """Return the TunnelSession for the given ID, or None."""
        return self._sessions.get(tunnel_id)

    @property
    def active_count(self) -> int:
        return len(self._sessions)

    # ------------------------------------------------------------------
    # Pending-request management (called from proxy + ws_handler)
    # ------------------------------------------------------------------

    def add_pending(self, session: TunnelSession, request_id: str, future: asyncio.Future) -> None:
        session.pending[request_id] = future

    def resolve_pending(self, session: TunnelSession, request_id: str, result: object) -> bool:
        """Resolve a pending future with *result*.  Returns True if found."""
        fut = session.pending.pop(request_id, None)
        if fut is None:
            return False
        if not fut.done():
            fut.set_result(result)
        return True

    def cancel_pending(self, session: TunnelSession, request_id: str) -> bool:
        """Cancel a specific pending future.  Returns True if found."""
        fut = session.pending.pop(request_id, None)
        if fut is None:
            return False
        if not fut.done():
            fut.cancel()
        return True


# Module-level singleton
tunnel_manager = TunnelManager()
