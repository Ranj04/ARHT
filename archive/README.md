# archive/ — superseded prototype

These three modules are from an **early in-process mock** of the ARHT system,
**not** part of the live application. They are kept only for reference.

| File | What it was |
|---|---|
| `mcp_tools.py` | In-process mock PMS tools (`HospitalityMCP`) with a method-based chaos monkey. |
| `guardrails.py` | `ARHTGuardrails` — input-injection blocking + a $50 refund cap. |
| `orchestrator.py` | `ARHTAgent` state machine with a `MockAIGateway` (Claude→Llama failover mock). |

The live system replaced all of this with the real stack:

```
app.py → src/agent.py → TrueFoundry AI Gateway (Virtual Model) → MCP Gateway → src/mcp_server.py
```

Nothing in the running app imports these files.
