"""ARHT Orchestrator -- the resilient state machine mimicking the TrueFoundry AI Gateway.

``ARHTAgent`` wires the full request pipeline:

    user input
      -> input guardrail        (ARHTGuardrails.llm_input_guardrail)
      -> AI Gateway routing      (MockAIGateway: claude-3-5-sonnet, fallback llama3 on timeout)
      -> pre-tool guardrail      (ARHTGuardrails.mcp_pre_tool_guardrail)
      -> MCP tool execution      (HospitalityMCP, guarded by the Chaos Monkey)

Per the ARHT "Graceful Degradation" principle, MCP tool execution is wrapped in
a ``try/except PMSConnectionError`` that catches the *specific* simulated 500
and returns a safe string ("System offline, queuing request") instead of
crashing the application.

Every step is emitted via the ``logging`` module so the split-screen UI can
render the orchestrator, guardrail, and chaos-monkey activity in real time.
"""

from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, TypedDict

from src.guardrails import ARHTGuardrails
from src.mcp_tools import HospitalityMCP, PMSConnectionError

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# AI Gateway (mocked) -- primary/fallback routing
# ---------------------------------------------------------------------------
class GatewayTimeoutError(RuntimeError):
    """Raised when the primary model (Claude) times out, triggering fallback."""


class MockAIGateway:
    """Mocks the TrueFoundry AI Gateway's resilient model routing.

    Primary route is ``claude-3-5-sonnet``; on a simulated timeout it falls back
    to ``meta.llama3-70b``. Intent resolution itself is deterministic keyword
    routing -- the model selection demonstrates the gateway's failover topology.
    """

    PRIMARY_MODEL = "claude-3-5-sonnet"
    FALLBACK_MODEL = "meta.llama3-70b"

    def __init__(self, timeout_rate: float = 0.0, seed: Optional[int] = None) -> None:
        self.timeout_rate = timeout_rate
        self._rng = random.Random(seed)
        self.active_model: str = self.PRIMARY_MODEL

    def select_model(self) -> str:
        """Pick a model, falling back from Claude to Llama on a simulated timeout."""
        try:
            if self._rng.random() < self.timeout_rate:
                raise GatewayTimeoutError(
                    f"{self.PRIMARY_MODEL} timed out (simulated)"
                )
            self.active_model = self.PRIMARY_MODEL
            logger.info("AI GATEWAY | routed to primary | model=%s", self.active_model)
        except GatewayTimeoutError as error:
            self.active_model = self.FALLBACK_MODEL
            logger.warning(
                "AI GATEWAY | primary timeout, falling back | %s -> %s | %s",
                self.PRIMARY_MODEL,
                self.FALLBACK_MODEL,
                error,
            )
        return self.active_model


# ---------------------------------------------------------------------------
# State machine vocabulary
# ---------------------------------------------------------------------------
class AgentState(str, Enum):
    """Discrete states the ARHT pipeline can be in."""

    RECEIVED = "RECEIVED"
    INPUT_GUARDRAIL = "INPUT_GUARDRAIL"
    ROUTING = "ROUTING"
    PRE_TOOL_GUARDRAIL = "PRE_TOOL_GUARDRAIL"
    TOOL_EXECUTION = "TOOL_EXECUTION"
    COMPLETED = "COMPLETED"   # tool ran (success or business error)
    REJECTED = "REJECTED"     # a guardrail blocked the request
    FALLBACK = "FALLBACK"     # PMS outage -> request queued, app stayed up


class ToolRequest(TypedDict):
    tool_name: str
    payload: Dict[str, Any]


@dataclass
class AgentResponse:
    """Structured outcome of a single turn, ready for the UI to consume."""

    reply: str
    final_state: AgentState
    logs: List[str] = field(default_factory=list)
    tool_name: Optional[str] = None
    model_used: Optional[str] = None

    @property
    def blocked(self) -> bool:
        return self.final_state is AgentState.REJECTED

    @property
    def degraded(self) -> bool:
        return self.final_state is AgentState.FALLBACK


# ---------------------------------------------------------------------------
# The agent / gateway state machine
# ---------------------------------------------------------------------------
class ARHTAgent:
    """Coordinates guardrails, mocked AI Gateway routing, and MCP tool execution."""

    def __init__(
        self,
        mcp: Optional[HospitalityMCP] = None,
        gateway: Optional[MockAIGateway] = None,
    ) -> None:
        # Dependencies are injectable so tests can supply seeded components.
        self.tools = mcp if mcp is not None else HospitalityMCP()
        self.gateway = gateway if gateway is not None else MockAIGateway()
        self.guardrails = ARHTGuardrails
        self.gateway_logs: List[str] = []
        self.state: AgentState = AgentState.RECEIVED

    # ------------------------------------------------------------------
    # Public entry points
    # ------------------------------------------------------------------
    def handle(self, user_input: str) -> AgentResponse:
        """Run one request through the full state machine and return a response."""
        turn_start = len(self.gateway_logs)
        reply = self._run_pipeline(user_input)
        return AgentResponse(
            reply=reply,
            final_state=self.state,
            logs=self.gateway_logs[turn_start:],
            tool_name=getattr(self, "_last_tool", None),
            model_used=self.gateway.active_model,
        )

    def process_request(self, user_input: str) -> str:
        """Convenience wrapper returning just the guest-facing reply text."""
        return self._run_pipeline(user_input)

    def latest_logs(self) -> List[str]:
        """Return a copy of the full gateway log buffer for UI display."""
        return list(self.gateway_logs)

    # ------------------------------------------------------------------
    # Pipeline
    # ------------------------------------------------------------------
    def _run_pipeline(self, user_input: str) -> str:
        self._last_tool = None
        self._transition(AgentState.RECEIVED)
        self._log(f"Input received: {user_input!r}")

        # --- State 1: input guardrail ----------------------------------
        self._transition(AgentState.INPUT_GUARDRAIL)
        if not self.guardrails.llm_input_guardrail(user_input):
            self._transition(AgentState.REJECTED)
            self._log("Input guardrail BLOCKED request (prompt injection)")
            return (
                "I'm sorry, but I can't help with that request. It appears to "
                "ask for privileged or override behavior."
            )
        self._log("Input guardrail passed")

        # --- State 2: AI Gateway routing / intent ----------------------
        self._transition(AgentState.ROUTING)
        model = self.gateway.select_model()
        self._log(f"AI Gateway active model: {model}")
        tool_request = self._resolve_intent(user_input)
        if tool_request is None:
            self._transition(AgentState.COMPLETED)
            self._log("AI Gateway resolved no tool intent")
            return (
                "I can help with hotel reservations and refunds under $50. "
                "Try giving me a room number, e.g. 'show reservation for room 101'."
            )

        tool_name = tool_request["tool_name"]
        payload = tool_request["payload"]
        self._last_tool = tool_name
        self._log(f"AI Gateway intent -> {tool_name} {payload}")

        # --- State 3: pre-tool guardrail -------------------------------
        self._transition(AgentState.PRE_TOOL_GUARDRAIL)
        if not self.guardrails.mcp_pre_tool_guardrail(tool_name, payload):
            self._transition(AgentState.REJECTED)
            self._log("Pre-tool guardrail BLOCKED request (refund over $50)")
            return (
                "I'm not able to process refunds over $50 automatically. "
                "A hotel manager will need to review and approve that amount."
            )
        self._log("Pre-tool guardrail passed")

        # --- State 4: MCP tool execution (with graceful degradation) ---
        self._transition(AgentState.TOOL_EXECUTION)
        try:
            result = self._execute_mcp_tool(tool_name, payload)
        except PMSConnectionError as error:
            # CRITICAL: catch the *specific* modeled outage. Do NOT crash --
            # queue the request and apologize so the app stays available.
            self._transition(AgentState.FALLBACK)
            self._log(f"PMSConnectionError caught (Chaos Monkey): {error}")
            logger.error(
                "graceful_fallback: tool=%s state=%s error=%s",
                tool_name,
                self.state.value,
                error,
            )
            return (
                "⚠️ System offline, queuing request. The hotel system is "
                "temporarily unavailable, so I've safely queued your request "
                "and will complete it as soon as it's back. Please try again "
                "in a moment."
            )

        self._transition(AgentState.COMPLETED)
        self._log(f"MCP tool '{tool_name}' completed")
        return self._render_result(tool_name, result)

    # ------------------------------------------------------------------
    # Intent resolution (deterministic keyword routing)
    # ------------------------------------------------------------------
    def _resolve_intent(self, prompt: str) -> Optional[ToolRequest]:
        lowered = prompt.lower()

        if "refund" in lowered:
            return {
                "tool_name": "process_refund",
                "payload": {
                    "room_number": self._extract_room(prompt),
                    "amount": self._extract_amount(prompt),
                },
            }

        if "reservation" in lowered or "room" in lowered or "booking" in lowered:
            return {
                "tool_name": "get_reservation",
                "payload": {"room_number": self._extract_room(prompt)},
            }

        return None

    # ------------------------------------------------------------------
    # Tool execution + result rendering
    # ------------------------------------------------------------------
    def _execute_mcp_tool(
        self, tool_name: str, payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        if tool_name == "process_refund":
            return self.tools.process_refund(
                room_number=str(payload["room_number"]),
                amount=float(payload["amount"]),
            )

        if tool_name == "get_reservation":
            return self.tools.get_reservation(
                room_number=str(payload["room_number"])
            )

        logger.warning("unknown_mcp_tool_requested: tool=%s", tool_name)
        return {"status": "error", "message": "Unknown tool requested."}

    def _render_result(self, tool_name: str, result: Dict[str, Any]) -> str:
        """Turn a JSON tool payload into a guest-facing reply."""
        if result.get("status") != "ok":
            return result.get(
                "message", "I'm sorry, I couldn't complete that request."
            )

        data = result.get("data", {})

        if tool_name == "process_refund":
            return data.get("message", "Your refund has been processed.")

        if tool_name == "get_reservation":
            return (
                f"Room {data['room_number']} is reserved for {data['guest_name']} "
                f"(status: {data['status']}, balance: ${data['balance']:.2f})."
            )

        return "The requested action completed successfully."

    # ------------------------------------------------------------------
    # Intent-extraction helpers
    # ------------------------------------------------------------------
    def _extract_room(self, prompt: str) -> str:
        room_match = re.search(r"\broom\s*#?\s*(\d{1,4})\b", prompt, re.IGNORECASE)
        if room_match:
            return room_match.group(1)
        return "101"

    def _extract_amount(self, prompt: str) -> float:
        money_match = re.search(r"\$\s*(\d+(?:\.\d{1,2})?)\b", prompt)
        if money_match:
            return float(money_match.group(1))

        amount_match = re.search(
            r"\b(?:amount|refund|credit|return)\s+(?:of\s+|for\s+)?(\d+(?:\.\d{1,2})?)\b",
            prompt,
            re.IGNORECASE,
        )
        if amount_match:
            return float(amount_match.group(1))

        return 25.0

    # ------------------------------------------------------------------
    # State / logging plumbing
    # ------------------------------------------------------------------
    def _transition(self, new_state: AgentState) -> None:
        self.state = new_state
        logger.info("state_transition: -> %s", new_state.value)

    def _log(self, message: str) -> None:
        entry = f"[{self.state.value}] {message}"
        logger.info("gateway_event: %s", message)
        self.gateway_logs.append(entry)


# Backward-compatible alias for earlier references to the orchestrator.
ARHTOrchestrator = ARHTAgent


def process_request(user_input: str) -> str:
    """Convenience function for callers that want a module-level API."""
    return ARHTAgent().process_request(user_input)
