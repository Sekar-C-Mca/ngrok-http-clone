"""
tests/test_tunnel_manager.py — Unit tests for TunnelManager.
"""
from __future__ import annotations

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock

from server.tunnel_manager import TunnelManager


@pytest.fixture
def manager():
    return TunnelManager()


@pytest.fixture
def mock_ws():
    ws = MagicMock()
    ws.send_text = AsyncMock()
    return ws


class TestRegistration:
    @pytest.mark.asyncio
    async def test_register_assigns_id(self, manager, mock_ws):
        session = await manager.register(mock_ws)
        assert session.tunnel_id is not None
        assert len(session.tunnel_id) == 8

    @pytest.mark.asyncio
    async def test_register_with_requested_id(self, manager, mock_ws):
        session = await manager.register(mock_ws, requested_id="mydevice")
        assert session.tunnel_id == "mydevice"

    @pytest.mark.asyncio
    async def test_register_duplicate_id_raises(self, manager, mock_ws):
        await manager.register(mock_ws, requested_id="taken")
        ws2 = MagicMock()
        with pytest.raises(ValueError, match="already in use"):
            await manager.register(ws2, requested_id="taken")

    @pytest.mark.asyncio
    async def test_register_exceeds_limit_raises(self, manager, mock_ws):
        for i in range(3):
            ws = MagicMock()
            await manager.register(ws, max_tunnels=3)
        with pytest.raises(ValueError, match="limit"):
            await manager.register(MagicMock(), max_tunnels=3)

    @pytest.mark.asyncio
    async def test_active_count(self, manager, mock_ws):
        assert manager.active_count == 0
        s1 = await manager.register(mock_ws)
        assert manager.active_count == 1
        await manager.unregister(s1.tunnel_id)
        assert manager.active_count == 0


class TestPendingRequests:
    @pytest.mark.asyncio
    async def test_resolve_pending(self, manager, mock_ws):
        session = await manager.register(mock_ws)
        loop = asyncio.get_event_loop()
        fut = loop.create_future()
        manager.add_pending(session, "req-1", fut)

        result = object()
        resolved = manager.resolve_pending(session, "req-1", result)
        assert resolved is True
        assert fut.result() is result

    @pytest.mark.asyncio
    async def test_resolve_unknown_request(self, manager, mock_ws):
        session = await manager.register(mock_ws)
        resolved = manager.resolve_pending(session, "nonexistent", None)
        assert resolved is False

    @pytest.mark.asyncio
    async def test_cancel_on_unregister(self, manager, mock_ws):
        session = await manager.register(mock_ws)
        loop = asyncio.get_event_loop()
        fut = loop.create_future()
        manager.add_pending(session, "req-cancel", fut)

        await manager.unregister(session.tunnel_id)
        assert fut.cancelled()

    @pytest.mark.asyncio
    async def test_get_returns_session(self, manager, mock_ws):
        session = await manager.register(mock_ws)
        assert manager.get(session.tunnel_id) is session
        await manager.unregister(session.tunnel_id)
        assert manager.get(session.tunnel_id) is None
