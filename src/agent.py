"""ARHT AI Gateway client -- talks to the real TrueFoundry AI Gateway.

The TrueFoundry AI Gateway is OpenAI-compatible, so we use the standard
``openai`` Python SDK pointed at the gateway base URL. The gateway handles model
routing (AWS Bedrock), MCP tool routing (get_reservation / process_refund), and
provider fallback -- this client simply forwards the chat ``messages``.

Required env vars (loaded from .env by the UI before this module is imported):
  * TRUEFOUNDRY_API_KEY     -- gateway API key / token.
  * TRUEFOUNDRY_GATEWAY_URL -- OpenAI-compatible base URL of the gateway.
"""

from __future__ import annotations

import logging
import os

from openai import OpenAI

logger = logging.getLogger("arht.agent")

#: The TrueFoundry Virtual Model the gateway routes to: Mistral Large (primary,
#: tool-capable) with Llama 3 8B as priority fallback on provider errors.
#: Virtual Models are namespaced as <group>/<name>.
TRIAGE_MODEL = "hospitality-triage-route/hospitality-triage-route"

#: FQN of the registered MCP server in the TrueFoundry MCP Gateway. When set,
#: its tools are exposed to the model so the gateway can execute them server-side.
MCP_INTEGRATION_FQN = os.getenv("MCP_INTEGRATION_FQN")

# Initialize the OpenAI SDK client against the TrueFoundry AI Gateway. The
# fallback API key keeps this module importable when configuration is absent;
# ``chat_with_agent`` checks the live environment before making any request.
client = OpenAI(
    api_key=os.getenv("TRUEFOUNDRY_API_KEY") or "not-configured",
    base_url=os.getenv("TRUEFOUNDRY_GATEWAY_URL"),
)


def chat_with_agent(messages: list) -> str:
    """Send ``messages`` to the TrueFoundry AI Gateway and return the reply text.

    Tool routing and Bedrock fallback are handled by the gateway, so we forward
    the conversation as-is.

    Args:
        messages: OpenAI-style chat messages (list of {"role", "content"}).

    Returns:
        The assistant's reply text, or a graceful error string if the gateway
        call fails (network timeout, auth error, etc.) -- never raises.
    """
    if not os.getenv("TRUEFOUNDRY_GATEWAY_URL") or not os.getenv(
        "TRUEFOUNDRY_API_KEY"
    ):
        logger.warning("Gateway call skipped: gateway URL or API key is not configured")
        return "Gateway connection failed. Rerouting to human agent."

    logger.info("Calling gateway | model=%s | messages=%d", TRIAGE_MODEL, len(messages))
    # Expose the registered MCP server so the gateway can call its tools
    # (get_reservation / process_refund) and execute them server-side.
    extra_body = {}
    if MCP_INTEGRATION_FQN:
        extra_body["mcp_servers"] = [
            {"integration_fqn": MCP_INTEGRATION_FQN, "enable_all_tools": True}
        ]
    try:
        completion = client.chat.completions.create(
            model=TRIAGE_MODEL,
            messages=messages,
            extra_body=extra_body,
        )
    except Exception as error:
        # Graceful degradation: do not crash on network/gateway failures --
        # reroute the guest to a human agent instead.
        logger.error("Gateway call failed: %s", error)
        return "Gateway connection failed. Rerouting to human agent."

    reply = (completion.choices[0].message.content or "").strip()
    logger.info("Gateway reply received | chars=%d", len(reply))
    return reply or "(The gateway returned an empty response.)"
