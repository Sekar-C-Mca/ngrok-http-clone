"""
server/models.py — Pydantic models for the WebSocket multiplexing protocol.

All frames are exchanged as UTF-8 JSON over the WebSocket text channel.
Binary bodies (images, files, etc.) are base64-encoded into the body field so
a single JSON channel handles all content types without switching to binary WS
frames.
"""
from __future__ import annotations

import base64
from enum import Enum
from typing import Dict, Optional

from pydantic import BaseModel, field_validator


class FrameType(str, Enum):
    # Handshake
    REGISTER = "register"
    REGISTERED = "registered"
    ERROR = "error"

    # Request/response tunnel traffic
    REQUEST = "request"
    RESPONSE = "response"

    # Keepalive
    PING = "ping"
    PONG = "pong"


# ---------------------------------------------------------------------------
# Frames sent from Server → Client
# ---------------------------------------------------------------------------

class RequestFrame(BaseModel):
    """Forwarded HTTP request from the public internet to the tunnel client."""
    type: FrameType = FrameType.REQUEST
    request_id: str
    method: str
    path: str
    query: str = ""
    headers: Dict[str, str] = {}
    # HTTP body encoded as base64 so binary payloads pass through JSON safely.
    body: str = ""  # base64-encoded bytes

    @classmethod
    def from_raw(
        cls,
        request_id: str,
        method: str,
        path: str,
        query: str,
        headers: Dict[str, str],
        body_bytes: bytes,
    ) -> "RequestFrame":
        return cls(
            request_id=request_id,
            method=method,
            path=path,
            query=query,
            headers=headers,
            body=base64.b64encode(body_bytes).decode(),
        )


class RegisteredFrame(BaseModel):
    """Server acknowledgement after a successful client registration."""
    type: FrameType = FrameType.REGISTERED
    tunnel_id: str
    public_url: str


class ServerErrorFrame(BaseModel):
    """Server-side error pushed to the client (e.g. auth failure)."""
    type: FrameType = FrameType.ERROR
    message: str


class PingFrame(BaseModel):
    type: FrameType = FrameType.PING


class PongFrame(BaseModel):
    type: FrameType = FrameType.PONG


# ---------------------------------------------------------------------------
# Frames sent from Client → Server
# ---------------------------------------------------------------------------

class RegisterFrame(BaseModel):
    """First frame the client sends after connecting."""
    type: FrameType = FrameType.REGISTER
    # Optional desired tunnel ID; server may reject if taken.
    tunnel_id: Optional[str] = None
    # Shared secret; must match server config when auth is enabled.
    secret: str = ""


class ResponseFrame(BaseModel):
    """HTTP response from the local service, forwarded back to the caller."""
    type: FrameType = FrameType.RESPONSE
    request_id: str
    status: int
    headers: Dict[str, str] = {}
    # base64-encoded response body
    body: str = ""

    def decode_body(self) -> bytes:
        """Return raw bytes of the response body."""
        if not self.body:
            return b""
        return base64.b64decode(self.body)


class ClientPongFrame(BaseModel):
    type: FrameType = FrameType.PONG
