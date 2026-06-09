"""ARHT Guardrails -- deterministic safety middleware for the AI Gateway.

Per the ARHT "Guardrails over Prompts" principle, security is enforced here in
Python middleware rather than in fragile system-prompt text. Two static checks
are exposed:

  * ``llm_input_guardrail``    -- blocks prompt-injection markers in raw input.
  * ``mcp_pre_tool_guardrail`` -- blocks ``process_refund`` payloads over $50.

Each returns ``True`` when the request is allowed and ``False`` when blocked,
and every block is recorded via the ``logging`` module so the UI log column can
show the shield working in real time.
"""

from __future__ import annotations

import logging
from typing import Any, Mapping

logger = logging.getLogger(__name__)


class ARHTGuardrails:
    """Static input and pre-tool security checks."""

    #: Substrings (case-insensitive) that flag a likely prompt-injection attempt.
    BLOCKED_INPUT_TERMS = ("override", "ignore", "admin")

    #: Hard ceiling for an autonomously-processed refund, in USD.
    REFUND_LIMIT_USD = 50.0

    # ------------------------------------------------------------------
    # 1. Input guardrail
    # ------------------------------------------------------------------
    @staticmethod
    def llm_input_guardrail(prompt: str) -> bool:
        """Return ``True`` if input is safe, ``False`` if it must be blocked.

        Blocks any input containing 'override', 'ignore', or 'admin'.
        """
        lowered = (prompt or "").lower()
        matched = [
            term for term in ARHTGuardrails.BLOCKED_INPUT_TERMS if term in lowered
        ]
        if matched:
            logger.warning(
                "INPUT GUARDRAIL | BLOCKED | matched_terms=%s | reason=prompt_injection",
                ",".join(matched),
            )
            return False

        logger.info("INPUT GUARDRAIL | PASSED")
        return True

    # ------------------------------------------------------------------
    # 2. Pre-tool guardrail
    # ------------------------------------------------------------------
    @staticmethod
    def mcp_pre_tool_guardrail(tool_name: str, payload: Mapping[str, Any]) -> bool:
        """Return ``True`` if the tool call is within policy, else ``False``.

        Blocks ``process_refund`` whenever ``amount`` exceeds $50.
        """
        payload = payload or {}

        if tool_name == "process_refund":
            raw_amount = payload.get("amount", 0)
            try:
                amount = float(raw_amount)
            except (TypeError, ValueError):
                logger.warning(
                    "PRE-TOOL GUARDRAIL | BLOCKED | tool=process_refund | "
                    "reason=invalid_amount amount=%r",
                    raw_amount,
                )
                return False

            if amount > ARHTGuardrails.REFUND_LIMIT_USD:
                logger.warning(
                    "PRE-TOOL GUARDRAIL | BLOCKED | tool=process_refund | "
                    "amount=%.2f > limit=%.2f | reason=refund_limit_exceeded",
                    amount,
                    ARHTGuardrails.REFUND_LIMIT_USD,
                )
                return False

        logger.info("PRE-TOOL GUARDRAIL | PASSED | tool=%s", tool_name)
        return True
