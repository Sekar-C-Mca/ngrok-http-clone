"""
tests/test_models.py — Unit tests for protocol frame models.
"""
from __future__ import annotations

import base64
import json

import pytest

from server.models import (
    FrameType,
    RegisterFrame,
    RegisteredFrame,
    RequestFrame,
    ResponseFrame,
)


class TestRequestFrame:
    def test_from_raw_encodes_body(self):
        frame = RequestFrame.from_raw(
            request_id="abc",
            method="POST",
            path="/api/data",
            query="x=1",
            headers={"Content-Type": "application/json"},
            body_bytes=b'{"value": 42}',
        )
        assert frame.type == FrameType.REQUEST
        assert frame.request_id == "abc"
        assert frame.method == "POST"
        decoded = base64.b64decode(frame.body)
        assert decoded == b'{"value": 42}'

    def test_empty_body_is_empty_string(self):
        frame = RequestFrame.from_raw(
            request_id="x", method="GET", path="/", query="", headers={}, body_bytes=b""
        )
        assert frame.body == ""

    def test_json_serialisation_round_trip(self):
        frame = RequestFrame.from_raw(
            request_id="r1", method="PUT", path="/items/1", query="",
            headers={"Accept": "*/*"}, body_bytes=b"hello"
        )
        serialised = frame.model_dump_json()
        restored = RequestFrame.model_validate_json(serialised)
        assert restored.request_id == "r1"
        assert restored.method == "PUT"
        assert base64.b64decode(restored.body) == b"hello"


class TestResponseFrame:
    def test_decode_body(self):
        raw_body = b"binary\x00\x01\x02"
        encoded = base64.b64encode(raw_body).decode()
        frame = ResponseFrame(
            request_id="resp1",
            status=200,
            headers={"content-type": "application/octet-stream"},
            body=encoded,
        )
        assert frame.decode_body() == raw_body

    def test_empty_body_decode(self):
        frame = ResponseFrame(request_id="r", status=204, body="")
        assert frame.decode_body() == b""

    def test_status_preserved(self):
        frame = ResponseFrame(request_id="r", status=404, headers={}, body="")
        assert frame.status == 404


class TestRegisterFrame:
    def test_defaults(self):
        frame = RegisterFrame()
        assert frame.type == FrameType.REGISTER
        assert frame.secret == ""
        assert frame.tunnel_id is None

    def test_with_id_and_secret(self):
        frame = RegisterFrame(tunnel_id="esp32", secret="s3cret")
        data = json.loads(frame.model_dump_json())
        assert data["tunnel_id"] == "esp32"
        assert data["secret"] == "s3cret"


class TestRegisteredFrame:
    def test_fields(self):
        frame = RegisteredFrame(tunnel_id="abc12345", public_url="https://example.com/t/abc12345")
        assert frame.type == FrameType.REGISTERED
        assert "abc12345" in frame.public_url
