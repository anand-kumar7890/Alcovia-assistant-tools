# One command: ./run.sh  -> installs deps and serves on http://localhost:8000
set -e
cd "$(dirname "$0")"
pip install -q -r requirements.txt
exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"