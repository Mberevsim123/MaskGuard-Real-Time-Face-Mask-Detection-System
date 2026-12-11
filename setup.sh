#!/usr/bin/env bash
# One-time setup: virtualenv, dependencies, database schema, first admin.
set -e
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# For the local MobileNetV2 engine (training + CPU inference) also run:
#   pip install -r requirements-ml.txt
python manage.py makemigrations accounts engines detection alerts modelops
python manage.py migrate
echo "Create the first administrator:"
python manage.py createsuperuser
echo "Done. Start with:  source .venv/bin/activate && python manage.py runserver"
