"""Tests for src/mcp_server.py: tools, refund validation, chaos and HTTP auth.

No network: the HTTP tests drive the ASGI app in-process with Starlette's
TestClient.
"""

from __future__ import annotations

import json

import pytest
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from starlette.testclient import TestClient

import src.mcp_server as server

MCP_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/event-stream",
}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "1"},
    },
}


@pytest.fixture
def no_chaos(monkeypatch):
    monkeypatch.setattr(server, "CHAOS_FAILURE_RATE", 0.0)


@pytest.fixture
def always_chaos(monkeypatch):
    monkeypatch.setattr(server, "CHAOS_FAILURE_RATE", 1.0)


# --- get_reservation -------------------------------------------------------


def test_get_reservation_known_room():
    data = json.loads(server.get_reservation(" 101 "))
    assert data == {
        "room_number": "101",
        "guest_name": "Ada Lovelace",
        "status": "CHECKED_IN",
        "balance_due": 660.0,
    }


def test_get_reservation_unknown_room():
    data = json.loads(server.get_reservation("999"))
    assert data["status"] == "NO_RECORD"
    assert data["guest_name"] == "Unknown Guest"


# --- process_refund --------------------------------------------------------


@pytest.mark.parametrize("amount", [25, 25.5, "40", server.MAX_REFUND_USD])
def test_refund_succeeds(no_chaos, amount):
    result = server.process_refund("101", amount)
    assert result.startswith("SUCCESS: Refund of $")
    assert "room 101" in result


def test_refund_unknown_room_rejected(no_chaos):
    with pytest.raises(ToolError, match="no reservation"):
        server.process_refund("999", 10)


@pytest.mark.parametrize(
    "amount",
    [0, 0.001, -0.01, -500, float("nan"), float("inf"), float("-inf"), "nan"],
)
def test_refund_invalid_amount_rejected(no_chaos, amount):
    with pytest.raises(ToolError, match="positive number"):
        server.process_refund("101", amount)


@pytest.mark.parametrize("amount", [500.01, 1_000_000_000])
def test_refund_over_cap_rejected(no_chaos, amount):
    with pytest.raises(ToolError, match="per-refund limit"):
        server.process_refund("101", amount)


def test_refund_validation_runs_before_chaos(always_chaos):
    # Invalid input is rejected deterministically, never masked as an outage.
    with pytest.raises(ToolError, match="no reservation"):
        server.process_refund("999", 10)


def test_refund_chaos_raises_simulated_500(always_chaos):
    with pytest.raises(ToolError, match="500 Internal Server Error"):
        server.process_refund("101", 25)


async def test_chaos_message_reaches_the_model(always_chaos):
    # Through the MCP layer the outage is an anticipated ToolError that keeps
    # its message (a crash would be an UnexpectedToolError with a generic one).
    with pytest.raises(ToolError) as excinfo:
        await server.mcp.call_tool(
            "process_refund", {"room_number": "101", "amount": 25}
        )
    assert not isinstance(excinfo.value, UnexpectedToolError)
    assert "PMS Database Offline" in str(excinfo.value)


async def test_tools_registered():
    names = {tool.name for tool in await server.mcp.list_tools()}
    assert names == {"get_reservation", "process_refund"}


# --- startup and auth ------------------------------------------------------


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "::1"])
def test_loopback_hosts(host):
    assert server.is_loopback_host(host)


@pytest.mark.parametrize(
    "host", ["0.0.0.0", "::", "192.168.1.10", "example.com", "127.0.0.2"]
)
def test_non_loopback_hosts(host):
    assert not server.is_loopback_host(host)


@pytest.mark.parametrize("token", [None, ""])
def test_public_bind_without_token_refuses_to_start(token):
    with pytest.raises(SystemExit, match="MCP_AUTH_TOKEN"):
        server.build_app("0.0.0.0", token)


@pytest.mark.parametrize("token", ["change-me-to-a-long-random-secret", "short"])
def test_placeholder_or_short_token_refuses_to_start(token):
    with pytest.raises(SystemExit, match="make token"):
        server.build_app("0.0.0.0", token)


def test_loopback_without_token_is_allowed():
    assert not isinstance(
        server.build_app("127.0.0.1", None), server.BearerAuthMiddleware
    )


def test_tokenless_loopback_rejects_rebound_host_header():
    # DNS-rebinding protection: a foreign Host header is refused even though
    # this local server has no token.
    app = server.build_app("127.0.0.1", None)
    with TestClient(app, base_url="http://evil.example") as client:
        response = client.post("/mcp", json=INITIALIZE, headers=MCP_HEADERS)
    assert response.status_code == 421


def test_middleware_rejects_empty_token():
    with pytest.raises(ValueError):
        server.BearerAuthMiddleware(object(), "")


@pytest.fixture
def authed_client():
    app = server.build_app("0.0.0.0", "s3cret-test-token-0123456789")
    with TestClient(app, base_url="http://testserver") as client:
        yield client


@pytest.mark.parametrize(
    "auth_headers",
    [
        [],
        [("Authorization", "Bearer wrong")],
        [("Authorization", "s3cret-test-token-0123456789")],
        [("Authorization", "Bearer s3cret-test-token-0123456789"), ("Authorization", "Bearer x")],
    ],
)
def test_http_rejects_bad_auth(authed_client, auth_headers):
    headers = list(MCP_HEADERS.items()) + auth_headers
    response = authed_client.post("/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized"}


def test_http_initialize_with_token(authed_client):
    headers = {**MCP_HEADERS, "Authorization": "Bearer s3cret-test-token-0123456789"}
    response = authed_client.post("/mcp", json=INITIALIZE, headers=headers)
    assert response.status_code == 200
    assert "ARHT_Hospitality_PMS" in response.text
