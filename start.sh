#!/bin/sh
set -eu

flask --app run db upgrade
exec gunicorn wsgi:app \
  --bind "0.0.0.0:${PORT:-5000}" \
  --workers "${WEB_CONCURRENCY:-1}" \
  --threads 2 \
  --timeout 120
