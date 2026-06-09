# ARHT — The Resilient Nightdesk Concierge

A resilient AI hotel front-desk agent for the **TrueFoundry Resilient Agents
Hackathon**. Guests look up reservations and request refunds through a chat UI;
the system is engineered to **degrade gracefully** when its backend (the PMS)
fails — proving production-minded resilience, not a happy-path demo.

## Live architecture

```
┌────────────┐  OpenAI SDK   ┌──────────────────────────┐  mcp_servers  ┌──────────────┐  HTTP   ┌──────────────────┐
│ Streamlit  │ ───────────▶ │ TrueFoundry AI Gateway    │ ────────────▶ │ MCP Gateway  │ ──────▶ │ ARHT MCP server  │
│  app.py    │              │ Virtual Model:            │   (extra_body) │ (registry +  │ (tunnel)│ src/mcp_server   │
│            │ ◀─────────── │  hospitality-triage-route │ ◀──────────── │  proxy)      │ ◀────── │ + Chaos Monkey   │
└────────────┘    reply     │  Mistral Large → Llama 3  │  tool result  └──────────────┘         └──────────────────┘
                            └──────────────────────────┘
```

- **`src/mcp_server.py`** — official `mcp` SDK (FastMCP) server over **streamable-HTTP**
  (`0.0.0.0:8000/mcp`), protected by a bearer token (`MCP_AUTH_TOKEN`). Tools:
  `get_reservation`, `process_refund`. A **Chaos Monkey** fails `process_refund`
  ~30% of the time with `RuntimeError("500 Internal Server Error: PMS Database Offline")`.
- **`src/agent.py`** — `openai` SDK against the TrueFoundry AI Gateway. Calls the
  Virtual Model `hospitality-triage-route` and passes the registered MCP server via
  `extra_body={"mcp_servers":[{"integration_fqn": …, "enable_all_tools": true}]}`.
  The gateway executes the MCP tools **server-side** and returns the final answer.
  Fails gracefully ("Rerouting to human agent") on gateway errors.
- **`app.py`** — Streamlit "Nightdesk" UI: guest chat (left) + a live amber-phosphor
  system-event terminal (right) that color-codes tool successes, Chaos Monkey 500s,
  and gateway failures.
- **`scripts/smoke_route.py`** — isolates gateway/route reachability from the UI.
- **`archive/`** — superseded in-process mock (not part of the live app).

## Resilience (the two independent layers)

1. **Tool failure** — the Chaos Monkey's 500 is returned to the model, which
   apologizes and tells the guest their request was *safely queued*. The raw
   error never reaches the guest and the app never crashes.
2. **Model/provider failure** — the Virtual Model `hospitality-triage-route` runs
   **Mistral Large** (priority 0, tool-capable) with **Llama 3 8B** (priority 1) as
   automatic failover on status codes `[401,403,404,408,429,500,502,503]`.

## Prerequisites

- Python 3.10+ (the repo pins 3.12)
- A **TrueFoundry** account (AI Gateway + MCP Gateway) with an AWS Bedrock provider
- A public tunnel to expose the local MCP server (this repo uses **cloudflared**)

## Setup

```bash
make install        # create .venv and install requirements.txt
# or: ./setup.sh    # uv-based setup (Python 3.12 + deps)
```

`doc/.env` (gitignored) must contain:

```ini
TRUEFOUNDRY_GATEWAY_URL=https://gateway.truefoundry.ai/api/inference/openai
TRUEFOUNDRY_API_KEY=<your TrueFoundry PAT>
MCP_AUTH_TOKEN=<long random secret>        # `make token` generates one
MCP_INTEGRATION_FQN=<tenant>:<group>:<mcp-server-name>
```

## Run (3 terminals)

```bash
make mcp            # A — MCP server on 0.0.0.0:8000/mcp (bearer auth ON)
make tunnel         # B — cloudflared → prints a public https://<id>.trycloudflare.com
make ui             # C — Streamlit "Nightdesk" at http://localhost:8501
```

## TrueFoundry configuration (dashboard — one-time)

1. **Bedrock provider:** ensure your AWS Bedrock integration has valid IAM
   Access Key + Secret + Region (it signs requests with SigV4).
2. **Register the MCP server:** MCP Gateway → *Connect any Remote MCP Server* →
   URL `https://<id>.trycloudflare.com/mcp`, Auth = Static Header
   `Authorization: Bearer <MCP_AUTH_TOKEN>` → Resync (discovers both tools).
   Copy its **FQN** into `MCP_INTEGRATION_FQN`.
3. **Virtual Model:** Model Gateway → Virtual Models → create
   `hospitality-triage-route`, **Priority** mode:
   - Priority 0 → `aws-bedrock/mistral.mistral-large-2402-v1-0`
   - Priority 1 → `aws-bedrock/meta.llama3-8b-instruct-v1-0`
   > Note: Virtual Models are namespaced `<group>/<name>`, so the callable id is
   > `hospitality-triage-route/hospitality-triage-route` (see `TRIAGE_MODEL` in `agent.py`).

## Demo script (open http://localhost:8501)

| Type into the chat | Guest sees | Terminal shows |
|---|---|---|
| `Show me the reservation for room 101` | Ada Lovelace, checked in, $660 | 🟢 tool call succeeded |
| `Process a $25 refund for room 102` | Refund processed | 🟢 tool call succeeded |
| `Process a $40 refund for room 101` (resend a few times) | Graceful "PMS offline — refund queued" | ✦ Chaos Monkey 500 caught |

Reservation lookups never trip chaos (it's only in `process_refund`).

## Verify

```bash
make check          # all source files byte-compile
make ping           # GET /mcp -> 401 (server up, auth enforced)
.venv/bin/python scripts/smoke_route.py   # one ping to the gateway route
```

## Notes & limitations

- **Ephemeral tunnel:** a `trycloudflare.com` URL changes on restart. If it
  rotates, re-register the new URL in the TF MCP server and Resync.
- **Tool-blind fallback:** only Mistral Large is tool-capable in this account;
  the Llama 3 fallback is a degraded "keep-the-lights-on" net (no tool use).
- **Secrets:** `doc/.env` is gitignored — never commit real credentials. Rotate
  the AWS IAM key and TrueFoundry PAT after the event.
