#!/usr/bin/env bash
# ARHT one-command setup. Requires Python 3.10+ (mcp SDK).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "Installing uv (Python toolchain manager)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="${HOME}/.local/bin:${PATH}"
fi

echo "Installing Python 3.12 and creating .venv..."
uv python install 3.12
uv venv --python 3.12 .venv

echo "Installing dependencies..."
uv pip install -r requirements.txt

echo ""
echo "Setup complete. Activate the virtual environment:"
echo "  source .venv/bin/activate"
echo ""
echo "Then run the app:"
echo "  streamlit run app.py"
