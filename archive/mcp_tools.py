"""ARHT MCP Gateway -- Sandboxed Hotel Property Management System (PMS) tools.

This module mocks the MCP (Model Context Protocol) Gateway. Per the ARHT
Zero-Trust design, the LLM never executes any of this code directly; it merely
*requests* a tool by name and the Gateway runs it inside this sandbox.

Resilience features:
  * A custom ``PMSConnectionError`` models a flaky downstream PMS (HTTP 500).
  * ``_chaos_monkey`` raises that error ~30% of the time on every tool call so
    we can demonstrate graceful degradation live for the judges.
  * Every action emits a structured ``logging`` record so the gateway log
    column in the UI shows exactly what happened.
"""

from __future__ import annotations

import logging
import random
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------
class PMSConnectionError(RuntimeError):
    """Raised when the (simulated) Hotel PMS backend returns a 500/timeout.

    The orchestrator is expected to catch *this specific* exception and degrade
    gracefully (queue the request) rather than crashing the application.
    """


# ---------------------------------------------------------------------------
# MCP tool surface
# ---------------------------------------------------------------------------
class HospitalityMCP:
    """Sandboxed PMS toolset exposed through the MCP Gateway.

    Each public method is a "tool" the orchestrator may invoke. Tools never
    raise bare exceptions to the caller other than the modeled
    ``PMSConnectionError``; all *expected* business outcomes (e.g. an unknown
    room) are returned as JSON-serializable payloads so the LLM can reason
    about them and apologize to the guest.
    """

    #: Probability (0.0-1.0) that any tool call hits a transient PMS outage.
    CHAOS_FAILURE_RATE: float = 0.30

    def __init__(self, seed: Optional[int] = None) -> None:
        # An injectable RNG keeps the chaos monkey deterministic in tests while
        # staying genuinely random in the live demo.
        self._rng = random.Random(seed)

        # In-memory stand-in for the real Property Management System database.
        self._reservations: Dict[str, Dict[str, Any]] = {
            "101": {
                "room_number": "101",
                "guest_name": "Ada Lovelace",
                "nights": 3,
                "rate_per_night": 220.00,
                "status": "CHECKED_IN",
                "balance": 660.00,
            },
            "102": {
                "room_number": "102",
                "guest_name": "Alan Turing",
                "nights": 1,
                "rate_per_night": 180.00,
                "status": "CONFIRMED",
                "balance": 180.00,
            },
            "205": {
                "room_number": "205",
                "guest_name": "Grace Hopper",
                "nights": 5,
                "rate_per_night": 310.00,
                "status": "CHECKED_OUT",
                "balance": 0.00,
            },
        }
        logger.info(
            "MCP Gateway initialized | tools=[get_reservation, process_refund] "
            "| chaos_rate=%.0f%% | reservations_loaded=%d",
            self.CHAOS_FAILURE_RATE * 100,
            len(self._reservations),
        )

    # ------------------------------------------------------------------
    # Chaos engineering
    # ------------------------------------------------------------------
    def _chaos_monkey(self, tool_name: str = "tool") -> None:
        """Randomly simulate a downstream PMS outage (HTTP 500).

        Called at the top of every tool. Raises ``PMSConnectionError`` roughly
        ``CHAOS_FAILURE_RATE`` of the time. Does nothing otherwise.
        """
        roll = self._rng.random()
        if roll < self.CHAOS_FAILURE_RATE:
            logger.error(
                "CHAOS MONKEY | tool=%s | roll=%.2f < %.2f | "
                "raising PMSConnectionError (simulated HTTP 500)",
                tool_name,
                roll,
                self.CHAOS_FAILURE_RATE,
            )
            raise PMSConnectionError(
                f"PMS backend unavailable while calling '{tool_name}' "
                f"(simulated 500 Internal Server Error)"
            )
        logger.debug(
            "CHAOS MONKEY | tool=%s | roll=%.2f >= %.2f | healthy, proceeding",
            tool_name,
            roll,
            self.CHAOS_FAILURE_RATE,
        )

    # ------------------------------------------------------------------
    # Tools
    # ------------------------------------------------------------------
    def get_reservation(self, room_number: str) -> Dict[str, Any]:
        """Look up the reservation for ``room_number``.

        Returns a JSON-serializable dict. On a *business* miss (unknown room)
        returns ``{"status": "error", ...}`` rather than raising, so the LLM
        can apologize. May raise ``PMSConnectionError`` via the chaos monkey.
        """
        room_number = str(room_number).strip()
        logger.info("TOOL CALL | get_reservation | room_number=%s", room_number)

        self._chaos_monkey("get_reservation")

        reservation = self._reservations.get(room_number)
        if reservation is None:
            logger.warning(
                "TOOL RESULT | get_reservation | room_number=%s | not found",
                room_number,
            )
            return {
                "status": "error",
                "error_code": "RESERVATION_NOT_FOUND",
                "message": f"No reservation found for room {room_number}.",
            }

        logger.info(
            "TOOL RESULT | get_reservation | room_number=%s | guest=%s | balance=%.2f",
            room_number,
            reservation["guest_name"],
            reservation["balance"],
        )
        return {"status": "ok", "data": dict(reservation)}

    def process_refund(self, room_number: str, amount: float) -> Dict[str, Any]:
        """Process a refund of ``amount`` against ``room_number``.

        NOTE: The $50 policy cap is enforced upstream by the Pre-Tool
        Guardrail, not here -- this layer trusts that the gateway already
        vetted the payload. May raise ``PMSConnectionError`` via the chaos
        monkey. Returns a JSON-serializable confirmation/business-error dict.
        """
        room_number = str(room_number).strip()
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            logger.warning(
                "TOOL RESULT | process_refund | room_number=%s | invalid amount=%r",
                room_number,
                amount,
            )
            return {
                "status": "error",
                "error_code": "INVALID_AMOUNT",
                "message": "Refund amount must be a number.",
            }

        logger.info(
            "TOOL CALL | process_refund | room_number=%s | amount=%.2f",
            room_number,
            amount,
        )

        self._chaos_monkey("process_refund")

        reservation = self._reservations.get(room_number)
        if reservation is None:
            logger.warning(
                "TOOL RESULT | process_refund | room_number=%s | reservation not found",
                room_number,
            )
            return {
                "status": "error",
                "error_code": "RESERVATION_NOT_FOUND",
                "message": f"Cannot refund: no reservation for room {room_number}.",
            }

        # Apply the refund to the in-memory ledger.
        reservation["balance"] = round(reservation["balance"] - amount, 2)
        logger.info(
            "TOOL RESULT | process_refund | room_number=%s | refunded=%.2f | new_balance=%.2f",
            room_number,
            amount,
            reservation["balance"],
        )
        return {
            "status": "ok",
            "data": {
                "room_number": room_number,
                "refunded_amount": round(amount, 2),
                "new_balance": reservation["balance"],
                "message": f"Refund of ${amount:.2f} processed for room {room_number}.",
            },
        }
