@echo off
python -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt
rem For the local MobileNetV2 engine also run: pip install -r requirements-ml.txt
python manage.py makemigrations accounts engines detection alerts modelops
python manage.py migrate
echo Create the first administrator:
python manage.py createsuperuser
echo Done. Start with: .venv\Scripts\activate ^&^& python manage.py runserver
