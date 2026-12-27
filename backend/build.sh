#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export DJANGO_SETTINGS_MODULE=config.settings.production
python -m pip install -r requirements.txt

# The read-only viewer is built from the storefront source, then served by Django.
npm --prefix ../frontend ci --include=dev --no-audit --no-fund
npm --prefix ../frontend run build:admin
python manage.py check
python manage.py collectstatic --noinput
for asset in inspection.js inspection.css viewer/viewer.js; do
  test -s "staticfiles/orders/$asset" || { echo "Missing order asset: $asset" >&2; exit 1; }
done

# Apply additive migrations only after the release assets have been verified.
python manage.py migrate --noinput
