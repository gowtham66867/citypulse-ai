#!/bin/bash
set -e

cd "$(dirname "$0")"

# Load env
if [ -f .env ]; then
  export $(grep -v '^#' .env | xargs)
fi

if [ -z "$ANTHROPIC_API_KEY" ]; then
  echo "❌  Set ANTHROPIC_API_KEY in .env first"
  exit 1
fi

# Create venv and install deps if needed
if [ ! -d ".venv" ]; then
  echo "📦 Creating virtualenv and installing dependencies..."
  python3.11 -m venv .venv
  .venv/bin/pip install -q -r backend/requirements.txt
fi

echo "🏙️  CityPulse AI starting..."
echo "   Backend : http://localhost:8000"
echo "   Frontend: open frontend/index.html in your browser"
echo ""

.venv/bin/uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
