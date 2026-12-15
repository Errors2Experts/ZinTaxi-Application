@echo off
cd /d %~dp0
if not exist venv python -m venv venv
call venv\Scripts\activate
pip install -q -r requirements.txt
python manage.py migrate -v0
python manage.py seed_demo
echo Open http://127.0.0.1:8000  (public animated demo: /demo/)
start "Zip Taxi simulator" cmd /k "venv\Scripts\activate && python manage.py simulate_drivers --autopilot"
python manage.py runserver 0.0.0.0:8000
