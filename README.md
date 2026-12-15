<div align="center">

# 🛎️ ARHT — The Resilient Nightdesk Concierge

**An AI hotel front-desk agent that stays composed when its backend doesn't.**

Built for the **TrueFoundry Resilient Agents Hackathon**.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-UI-FF4B4B?logo=streamlit&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-mcp%202.x-111111)
![TrueFoundry](https://img.shields.io/badge/TrueFoundry-AI%20Gateway-5b3df5)
![AWS Bedrock](https://img.shields.io/badge/AWS-Bedrock-FF9900?logo=amazonaws&logoColor=white)

</div>

---

## Table of Contents

- [What is ARHT?](#what-is-arht)
- [Why it's "resilient"](#why-its-resilient)
- [Architecture](#architecture)
- [Request lifecycle](#request-lifecycle)
- [Project structure](#project-structure)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [TrueFoundry setup (one-time)](#truefoundry-setup-one-time)
- [Running the demo](#running-the-demo)
- [Verifying it works](#verifying-it-works)
- [Troubleshooting](#troubleshooting)
- [Limitations & notes](#limitations--notes)
- [Tech stack](#tech-stack)

---

## What is ARHT?

ARHT is a hotel front-desk assistant. Guests chat with it to **look up reservations**
and **process refunds**. Behind the friendly concierge is a deliberately *flaky*
Property Management System (PMS) — and the whole point of the project is to show
that the agent **degrades gracefully** instead of crashing or leaking raw errors.

It's a **real** integration, not a mock:

- The tools run in a real **MCP server** (official `mcp` SDK 2.x, `MCPServer`).
- The LLM is reached through the real **TrueFoundry AI Gateway** (OpenAI-compatible),
  which routes to **AWS Bedrock** and executes the MCP tools server-side.
- Resilience is configured at the gateway (model failover) and proven at runtime
  (chaos-injected tool failures).

The UI is a split-screen **"Nightdesk"** dashboard: a hushed concierge chat on the
left, and a live amber-phosphor **system telemetry terminal** on the right so you can
*watch* the architecture catch failures in real time.

## Why it's "resilient"

Two **independent** resilience layers:

| Layer | Failure | Behavior |
|---|---|---|
| **Tool failure** | The Chaos Monkey raises a `500` in `process_refund` (~30% of calls) | The gateway returns the error to the model, which **apologizes and says the refund was safely queued**. The raw 500 never reaches the guest; the app never crashes. |
| **Model / provider failure** | The primary model errors or times out | The TrueFoundry **Virtual Model** fails over from **Mistral Large → Llama 3 8B** on status codes `[401,403,404,408,429,500,502,503]`. |

> Verified at runtime: across 20+ chaos-injected refunds, **0 raw errors leaked** and
> **0 crashes** — every failure became a graceful "your request has been queued" reply.

## Architecture

```
┌────────────┐  OpenAI SDK   ┌──────────────────────────┐  mcp_servers  ┌──────────────┐  HTTPS  ┌──────────────────┐
│ Streamlit  │ ───────────▶ │ TrueFoundry AI Gateway    │ ────────────▶ │ MCP Gateway  │ ──────▶ │ ARHT MCP server  │
│  app.py    │              │ Virtual Model:            │  (extra_body)  │ (registry +  │ (tunnel)│ src/mcp_server   │
│ "Nightdesk"│ ◀─────────── │  hospitality-triage-route │ ◀──────────── │  proxy)      │ ◀────── │ + Chaos Monkey   │
└────────────┘    reply     │  Mistral Large → Llama 3  │  tool result  └──────────────┘         └──────────────────┘
                            └──────────────────────────┘
                                       │
                                  AWS Bedrock
```

- **MCP server** (`src/mcp_server.py`) — `MCPServer` over **streamable-HTTP** (`0.0.0.0:8000/mcp`),
  guarded by a bearer token (it refuses to start on a non-loopback host without one).
  Tools: `get_reservation`, `process_refund` (with the Chaos Monkey). `process_refund`
  rejects unknown rooms, amounts that are zero, negative or not finite, and anything over
  a **$500** per-refund cap.
- **Agent client** (`src/agent.py`) — `openai` SDK pointed at the gateway. Calls the Virtual
  Model and passes the MCP server via `extra_body={"mcp_servers":[…]}`; the gateway executes
  tools server-side and returns the final answer.
- **UI** (`app.py`) — Streamlit dashboard; the right panel color-codes every event
  (🟢 gateway replied · ✦ PMS disruption inferred from the reply · 🔴 gateway down).

## Request lifecycle

```
guest types  →  app.py  →  chat_with_agent(messages)   # MCP server comes from MCP_INTEGRATION_FQN
   →  TrueFoundry AI Gateway resolves Virtual Model → Mistral Large
   →  model decides to call a tool  →  gateway calls MCP Gateway
   →  MCP Gateway proxies (over the tunnel) to the ARHT MCP server
   →  get_reservation / process_refund runs  (process_refund may 500 — Chaos Monkey)
   →  tool result (or error) returned to the model  →  model writes the final reply
   →  reply streamed back to app.py  →  rendered + classified into the telemetry log
```

## Project structure

```
ARHT/
├── app.py                 # Streamlit "Nightdesk" UI (chat + live telemetry)
├── src/
│   ├── agent.py           # TrueFoundry AI Gateway client (OpenAI SDK + mcp_servers)
│   └── mcp_server.py      # MCP streamable-HTTP server + Chaos Monkey + bearer auth
├── scripts/
│   └── smoke_route.py     # isolate gateway/route reachability from the UI
├── archive/               # superseded in-process mock (reference only — not live)
├── tests/                 # pytest suite (no network): `make test`
├── doc/                   # arch.md, claude.md, and .env (gitignored)
├── requirements.txt       # runtime deps (bounded versions)
├── requirements-dev.txt   # + pytest
├── setup.sh               # uv-based one-command setup (needs uv installed)
├── Makefile               # install / mcp / tunnel / ui / check / test / ping / token
├── .env.example
└── README.md
```

## Quick start

```bash
# 1. install
make install            # creates .venv (python3.12 if present) and installs requirements-dev.txt
#   (or: ./setup.sh     # uv-based: Python 3.12 + deps)

# 2. configure  (see "Configuration" below)
make token              # generates a random MCP_AUTH_TOKEN into doc/.env
#   …then add your TrueFoundry URL, PAT, and the MCP FQN to doc/.env

# 3. run (3 terminals)
make mcp                # A — MCP server on 0.0.0.0:8000/mcp (bearer auth ON; won't start without MCP_AUTH_TOKEN)
make tunnel             # B — cloudflared → public https://<id>.trycloudflare.com
make ui                 # C — Streamlit UI at http://localhost:8501
```

> The first run also needs the one-time **TrueFoundry dashboard setup** below
> (register the MCP server + create the Virtual Model).

## Configuration

`doc/.env` (gitignored — never commit it):

| Variable | What it is |
|---|---|
| `TRUEFOUNDRY_GATEWAY_URL` | OpenAI-compatible base URL, e.g. `https://gateway.truefoundry.ai/api/inference/openai` |
| `TRUEFOUNDRY_API_KEY` | Your TrueFoundry PAT (JWT) |
| `MCP_AUTH_TOKEN` | Bearer token protecting the MCP endpoint (`make token` generates one). Required unless `MCP_HOST` is loopback (`127.0.0.1`, `localhost`, `::1`) |
| `MCP_INTEGRATION_FQN` | FQN of the registered MCP server, `<tenant>:<group>:<name>` |
| `MCP_HOST` / `MCP_PORT` | *(optional)* MCP bind host/port (defaults `0.0.0.0` : `8000`) |

A template lives in [`.env.example`](.env.example).

## TrueFoundry setup (one-time)

1. **AWS Bedrock provider** — ensure your Bedrock integration has valid IAM
   **Access Key + Secret + Region** (the gateway signs requests with SigV4).
2. **Register the MCP server** — MCP Gateway → *Connect any Remote MCP Server*:
   - URL: `https://<id>.trycloudflare.com/mcp`
   - Auth: **Static Header** → `Authorization` = `Bearer <MCP_AUTH_TOKEN>`
   - Resync → confirm it discovers `get_reservation` and `process_refund`
   - Copy its **FQN** into `MCP_INTEGRATION_FQN`
3. **Create the Virtual Model** — Model Gateway → Virtual Models →
   `hospitality-triage-route`, **Priority** mode:
   - Priority `0` → `aws-bedrock/mistral.mistral-large-2402-v1-0` *(primary, tool-capable)*
   - Priority `1` → `aws-bedrock/meta.llama3-8b-instruct-v1-0` *(fallback)*

   > Virtual Models are namespaced `<group>/<name>`, so the callable id is
   > `hospitality-triage-route/hospitality-triage-route` (see `TRIAGE_MODEL` in `src/agent.py`).

## Running the demo

Open **http://localhost:8501** and try:

| Type into the chat | Guest sees | Telemetry panel |
|---|---|---|
| `Show me the reservation for room 101` | "Ada Lovelace, checked in, $660 balance" | 🟢 gateway replied |
| `Process a $25 refund for room 102` | "Refund processed" | 🟢 gateway replied |
| `Process a $40 refund for room 101` *(resend a few times)* | "the PMS is temporarily offline — your refund has been safely queued" | ✦ PMS disruption inferred from reply text |

Reservation lookups never trip the chaos (it lives only in `process_refund`), so they're
always clean; resend the refund until the ✦ chaos line appears (~30% per call). The
telemetry panel classifies the model's reply text (it doesn't see the gateway's tool
calls), so the ✦ line is inferred from words like "offline" or "queued". Refunds over
$500, for unknown rooms, or for zero/negative amounts are rejected by the MCP server.

## Verifying it works

```bash
make check                                  # all source files byte-compile
make test                                   # pytest: tools, refund validation, chaos, auth (no network)
make ping                                   # GET /mcp -> 401 (server up, auth enforced)
.venv/bin/python scripts/smoke_route.py     # one "ping" to the gateway route -> real reply
```

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| UI sidebar shows 🔴 Disconnected / "Gateway Not Configured" | `TRUEFOUNDRY_GATEWAY_URL` missing in `doc/.env` (the pill only checks it is set, not that the gateway is up) |
| Chat returns *"Gateway connection failed…"* | `TRUEFOUNDRY_GATEWAY_URL` or `TRUEFOUNDRY_API_KEY` unset, bad PAT/URL, or the Virtual Model id is wrong |
| `422 model does not exist` | Virtual Model not created, or wrong namespaced id |
| `422 This model doesn't support tool use` | Primary model isn't tool-capable (use Mistral Large) |
| `make mcp` exits with *"Refusing to start…"* | `MCP_AUTH_TOKEN` unset while bound to `0.0.0.0`: run `make token`, or set `MCP_HOST=127.0.0.1` for local-only use |
| Tools tab shows `401` in TrueFoundry | Static header missing the `Bearer ` prefix |
| Tools tab shows `502` | Tunnel can't hold the MCP SSE stream (use cloudflared, not localtunnel) |
| `Bearer Token has expired` (from `aws-bedrock`) | Bedrock provider creds expired — refresh IAM key/secret |
| Model replies but invents data | MCP server not passed in the request, or not granted to the model |

## Limitations & notes

- **Ephemeral tunnel** — a `trycloudflare.com` URL changes on restart. If it rotates,
  re-register the new URL in the TF MCP server and Resync.
- **Tool-blind fallback** — only Mistral Large is tool-capable in this account, so the
  Llama 3 fallback is a degraded "keep-the-lights-on" net (no tool use).
- **Secrets** — `doc/.env` is gitignored. Rotate the AWS IAM key and TrueFoundry PAT
  after the event.
- **`archive/`** — early in-process mock kept for reference; nothing live imports it.

## Tech stack

**MCP** (`mcp` SDK 2.x, `MCPServer`) · **TrueFoundry AI Gateway** (OpenAI-compatible routing +
model failover) · **AWS Bedrock** (Mistral Large, Llama 3) · **OpenAI Python SDK** ·
**Streamlit** · **Starlette / Uvicorn** (MCP HTTP transport + auth) · **cloudflared** (tunnel).

---

<div align="center">
<sub>Built for the TrueFoundry Resilient Agents Hackathon · graceful degradation over happy paths.</sub>
</div>
