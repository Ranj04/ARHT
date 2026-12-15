# ARHT High-Level Architecture

ARHT has three runtime components:

1. **Streamlit UI (`app.py`)** presents the guest conversation, sends its
   OpenAI-style message history to the agent client, and displays UI telemetry.
2. **Gateway client (`src/agent.py`)** uses the OpenAI Python SDK with the
   TrueFoundry AI Gateway as its base URL. Requests target the virtual model
   `hospitality-triage-route/hospitality-triage-route`. When
   `MCP_INTEGRATION_FQN` is configured, the client includes that integration in
   `mcp_servers` so the gateway can expose and execute the MCP tools. Missing
   gateway configuration, gateway errors, and empty replies are handled with
   user-facing fallback messages.
3. **MCP server (`src/mcp_server.py`)** is a streamable-HTTP MCP server exposing
   `get_reservation(room_number)` and `process_refund(room_number, amount)`.
   The HTTP endpoint uses bearer-token authentication, which is required (the
   server refuses to start without it) unless bound to a loopback host. Refund processing
   rejects unknown rooms, non-positive or non-finite amounts, and amounts over
   $500. A simulated PMS failure occurs about 30% of the time in
   `process_refund` only; `get_reservation` does not use the chaos behavior.

The `archive/` directory contains older guardrail and orchestrator reference
code. It is not part of the runtime path described above.
