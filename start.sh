#!/bin/sh
set -eu
: "${MASKGUARD_DATA_DIR:?Set MASKGUARD_DATA_DIR to a persistent Railway volume mount}"
mkdir -p "$MASKGUARD_DATA_DIR/media"
python manage.py migrate --noinput
exec gunicorn config.wsgi:application --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile -
