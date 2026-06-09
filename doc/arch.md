# ARHT High-Level Architecture

1. **Guest UI (Streamlit):** Split-screen. Chat on the left, live system/gateway logs on the right.
2. **Input Guardrail:** Scans user input for "override", "ignore instructions", or "admin". Blocks if found.
3. **AI Gateway Orchestrator:**
   - Evaluates intent.
   - Primary Route: `claude-3-5-sonnet`.
   - Fallback Route: `meta.llama3-70b`.
4. **Pre-Tool Guardrail:** Intercepts LLM JSON tool requests. If `process_refund` is called with `amount > 50`, it blocks execution and returns a policy error to the LLM.
5. **MCP Gateway (Tool Execution):**
   - Tool: `get_reservation(room_number)`
   - Tool: `process_refund(room_number, amount)`
   - **Chaos Monkey:** Both tools have a 30% chance to raise a `PMSConnectionError` (simulating a 500 Internal Server Error).