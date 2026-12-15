# ARHT -- Resilient Hospitality Agent | dev/demo shortcuts
# Usage: `make <target>`. Run `make help` to list targets.

VENV := .venv
PY   := $(VENV)/bin/python
PIP  := $(VENV)/bin/pip
PORT ?= 8000
# Prefer the Python in .python-version (3.12); fall back to python3.
PYTHON ?= $(shell command -v python3.12 2>/dev/null || echo python3)

.DEFAULT_GOAL := help

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

$(VENV): ## Create the virtualenv
	$(PYTHON) -m venv $(VENV)

.PHONY: install
install: $(VENV) ## Create venv and install dependencies (incl. pytest)
	$(PIP) install -U pip
	$(PIP) install -r requirements-dev.txt

.PHONY: token
token: ## Append a random MCP_AUTH_TOKEN to doc/.env (run once)
	@grep -q '^MCP_AUTH_TOKEN=' doc/.env 2>/dev/null \
		&& echo "MCP_AUTH_TOKEN already set in doc/.env" \
		|| { echo "MCP_AUTH_TOKEN=$$(openssl rand -hex 24)" >> doc/.env; echo "Added MCP_AUTH_TOKEN to doc/.env"; }

.PHONY: mcp
mcp: ## Run the MCP server (streamable-HTTP on 0.0.0.0:$(PORT)/mcp; needs MCP_AUTH_TOKEN)
	$(PY) -m src.mcp_server

.PHONY: tunnel
tunnel: ## Expose the MCP server publicly via cloudflared (bin/cloudflared)
	./bin/cloudflared tunnel --url http://localhost:$(PORT) --no-autoupdate

.PHONY: ui
ui: ## Run the Streamlit chat UI
	$(VENV)/bin/streamlit run app.py

.PHONY: check
check: ## Byte-compile all source files (syntax gate)
	$(PY) -m py_compile src/mcp_server.py src/agent.py app.py
	@echo "All source files compile."

.PHONY: test
test: ## Run the pytest suite (no network needed)
	$(PY) -m pytest

.PHONY: ping
ping: ## Verify the MCP endpoint is up and auth is enforced (expects HTTP 401)
	@curl -s -o /dev/null -w "GET /mcp -> HTTP %{http_code} (401 = auth enforced, server up)\n" \
		http://localhost:$(PORT)/mcp
