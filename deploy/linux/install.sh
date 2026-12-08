#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
PYTHON="${PYTHON:-python3}"
"$PYTHON" -c 'import sys; assert (3,10) <= sys.version_info[:2] <= (3,12), "Use Python 3.10-3.12 (recommended: 3.11/3.12)"'
if [[ ! -d .venv ]]; then "$PYTHON" -m venv .venv; fi
source .venv/bin/activate
python -m pip install --upgrade pip wheel setuptools
python -m pip install torch==2.10.0 torchvision==0.25.0 --index-url https://download.pytorch.org/whl/cu128
python -m pip install -c deploy/linux/constraints.txt -r backend/requirements.txt gunicorn simple-websocket
python -m pip check
python deploy/linux/configure.py
python deploy/linux/preflight.py
python tools/verify_deployment.py --hash --output var/assets_check.json
echo 'Installation complete. Start with: .venv/bin/python deploy/linux/manage.py start'
