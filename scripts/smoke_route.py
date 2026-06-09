"""Phase 3 smoke test -- prove the TrueFoundry route is reachable.

Reuses src/agent.py's configured OpenAI client (base_url + api_key), sends one
plain "ping", and prints the raw result so we can tell route-missing (404) from
bad-key (401) from a real reply.

Usage:  python scripts/smoke_route.py [model_id]   # default: hospitality-triage-route
"""
import os
import sys

from dotenv import load_dotenv

# Make the repo root importable so `src.agent` resolves regardless of CWD.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

load_dotenv()
load_dotenv(os.path.join(os.path.dirname(__file__), "..", "doc", ".env"))

from src.agent import client, TRIAGE_MODEL  # noqa: E402  (env must load first)

model = sys.argv[1] if len(sys.argv) > 1 else TRIAGE_MODEL
print(f"-> {client.base_url}chat/completions  model={model!r}")
try:
    resp = client.chat.completions.create(
        model=model, messages=[{"role": "user", "content": "ping"}]
    )
    print("OK reply:", resp.choices[0].message.content)
except Exception as e:  # noqa: BLE001 -- smoke test: report any failure verbatim
    print(f"ERROR type={type(e).__name__} status={getattr(e, 'status_code', None)}")
    print(str(e)[:600])
