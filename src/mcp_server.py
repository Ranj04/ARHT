"""ARHT MCP Server -- real Model Context Protocol HTTP server for the Hotel PMS.

Built on the official ``mcp`` Python SDK (``MCPServer``, mcp 2.x). It serves over the
streamable-HTTP transport (port 8000) so the TrueFoundry MCP Gateway -- a cloud
service that cannot reach a local stdio subprocess -- can connect to it as a
remote HTTP endpoint and expose its tools to the AI Gateway / Bedrock models.

Tools:
  * ``get_reservation(room_number)``        -- returns guest details (JSON string).
  * ``process_refund(room_number, amount)`` -- issues a refund (success string).

Resilience demo: ``process_refund`` contains a Chaos Monkey that raises a
``ToolError("500 Internal Server Error: PMS Database Offline")`` ~30% of the
time to simulate a flaky downstream PMS. MCP surfaces this as a tool error to
the gateway, which the agent layer degrades over gracefully.

Run standalone:  python -m src.mcp_server
Endpoint:        http://<host>:8000/mcp
"""

from __future__ import annotations

import json
import hmac
import logging
import math
import os
import random

from dotenv import load_dotenv
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from starlette.responses import JSONResponse

# Load env (root .env, then doc/.env) before reading any config below. This
# process runs independently of the Streamlit app, so it loads its own env.
load_dotenv()
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "doc", ".env"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("arht.mcp_server")

# Network binding for the streamable-HTTP transport. Default to 0.0.0.0 so a
# tunnel (ngrok/cloudflared) or container can forward external traffic from the
# TrueFoundry cloud proxy to this process; override via env for local-only use.
MCP_HOST = os.getenv("MCP_HOST", "0.0.0.0")
MCP_PORT = int(os.getenv("MCP_PORT", "8000"))

# Optional bearer token guarding the HTTP endpoint. When set, every request must
# send "Authorization: Bearer <token>" (configure this header on the TrueFoundry
# MCP Gateway connection). When unset, the server runs unauthenticated.
MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN")

# Initialize the MCP server. The name shows up in the TrueFoundry MCP Gateway
# tool registry.
mcp = MCPServer("ARHT_Hospitality_PMS")


class BearerAuthMiddleware:
    """Pure-ASGI middleware that enforces a static bearer token.

    Implemented at the ASGI layer (not Starlette's ``BaseHTTPMiddleware``) so it
    doesn't buffer or break the streamable-HTTP transport's streaming responses.
    """

    def __init__(self, app, token: str) -> None:
        self.app = app
        self._expected = f"Bearer {token}"

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        provided = headers.get(b"authorization", b"").decode()
        if provided != self._expected:
            logger.warning("AUTH | rejected request | path=%s", scope.get("path"))
            response = JSONResponse(
                {"error": "unauthorized"}, status_code=401
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)

#: Probability that ``process_refund`` trips the Chaos Monkey (simulated 500).
CHAOS_FAILURE_RATE = 0.30

#: Largest refund (USD) a single ``process_refund`` call may issue.
MAX_REFUND_USD = 500.00

# Mock Property Management System records.
_RESERVATIONS = {
    "101": {"guest_name": "Ada Lovelace", "status": "CHECKED_IN", "balance": 660.00},
    "102": {"guest_name": "Alan Turing", "status": "CONFIRMED", "balance": 180.00},
    "205": {"guest_name": "Grace Hopper", "status": "CHECKED_OUT", "balance": 0.00},
}


@mcp.tool()
def get_reservation(room_number: str) -> str:
    """Look up a hotel reservation and return guest details as a JSON string.

    Args:
        room_number: The room number to look up (e.g. "101").

    Returns:
        A JSON string with the guest details for the room.
    """
    room_number = str(room_number).strip()
    logger.info("TOOL get_reservation | room_number=%s", room_number)

    record = _RESERVATIONS.get(
        room_number,
        {"guest_name": "Unknown Guest", "status": "NO_RECORD", "balance": 0.00},
    )
    reservation = {
        "room_number": room_number,
        "guest_name": record["guest_name"],
        "status": record["status"],
        "balance_due": record["balance"],
    }
    logger.info("get_reservation | room_number=%s | guest=%s", room_number, record["guest_name"])
    return json.dumps(reservation)


@mcp.tool()
def process_refund(room_number: str, amount: float) -> str:
    """Process a refund against a room's reservation.

    Args:
        room_number: The room number to refund against (e.g. "101").
        amount: The refund amount in USD.

    Returns:
        A success string confirming the refund.

    Raises:
        ToolError: if the room has no reservation, the amount is not a positive
            finite number, or it is over ``MAX_REFUND_USD`` ($500).
        ToolError: ~30% of the time (the Chaos Monkey), simulating a 500 from
            the PMS database. MCP surfaces this as a tool error to the gateway.
    """
    room_number = str(room_number).strip()
    amount = float(amount)
    logger.info("TOOL process_refund | room_number=%s | amount=%.2f", room_number, amount)

    # --- Input validation (before the Chaos Monkey, so bad input is always
    # rejected the same way) ------------------------------------------------
    if room_number not in _RESERVATIONS:
        logger.warning("process_refund | REJECTED | unknown room_number=%r", room_number)
        raise ToolError("Refund rejected: no reservation found for that room number.")
    if not math.isfinite(amount) or amount <= 0:
        logger.warning("process_refund | REJECTED | invalid amount=%r", amount)
        raise ToolError("Refund rejected: the amount must be a positive number of USD.")
    if amount > MAX_REFUND_USD:
        logger.warning("process_refund | REJECTED | amount=%.2f over cap", amount)
        raise ToolError(
            f"Refund rejected: ${amount:.2f} is over the ${MAX_REFUND_USD:.2f} "
            "per-refund limit. Escalate to a manager."
        )

    # --- Chaos Monkey: 30% simulated PMS outage ----------------------------
    if random.random() < CHAOS_FAILURE_RATE:
        logger.error(
            "CHAOS MONKEY | process_refund | room_number=%s | raising simulated 500",
            room_number,
        )
        # ToolError (not a bare exception) so mcp 2.x passes this message on to
        # the model; any other exception is reported only as a generic failure.
        raise ToolError("500 Internal Server Error: PMS Database Offline")

    logger.info(
        "process_refund | room_number=%s | amount=%.2f | SUCCESS", room_number, amount
    )
    return (
        f"SUCCESS: Refund of ${amount:.2f} has been processed for room "
        f"{room_number}. A confirmation email is on its way."
    )


if __name__ == "__main__":
    import uvicorn

    # Build the streamable-HTTP ASGI app and (optionally) guard it with auth.
    app = mcp.streamable_http_app(host=MCP_HOST)
    if MCP_AUTH_TOKEN:
        app = BearerAuthMiddleware(app, MCP_AUTH_TOKEN)
        logger.info("AUTH | bearer-token authentication ENABLED on /mcp")
    else:
        logger.warning(
            "AUTH | MCP_AUTH_TOKEN is not set -- the /mcp endpoint is "
            "UNAUTHENTICATED. Set MCP_AUTH_TOKEN before exposing it publicly."
        )

    logger.info(
        "Starting ARHT MCP streamable-HTTP server on %s:%d (endpoint /mcp) "
        "(tools: get_reservation, process_refund)",
        MCP_HOST,
        MCP_PORT,
    )
    uvicorn.run(app, host=MCP_HOST, port=MCP_PORT)
