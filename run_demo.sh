#!/usr/bin/env bash
# One-command demo: venv + install + migrate + demo data + server + live-tracking simulator.
set -e
cd "$(dirname "$0")"
[ -d venv ] || python3 -m venv venv
. venv/bin/activate
pip install -q -r requirements.txt
python manage.py migrate -v0
python manage.py seed_demo
echo
echo ">>> Open http://127.0.0.1:8000   (public animated demo: /demo/)"
python manage.py simulate_drivers --autopilot &
SIM=$!
trap "kill $SIM 2>/dev/null" EXIT
python manage.py runserver 0.0.0.0:8000
