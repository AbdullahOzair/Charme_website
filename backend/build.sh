#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"
export DJANGO_SETTINGS_MODULE=config.settings.production
fail() { echo "Admin viewer build failed: $*" >&2; exit 1; }

for tool in node npm; do
  command -v "$tool" >/dev/null || fail "$tool is unavailable in the Render build environment"
done
echo "Admin viewer toolchain: Node $(node --version), npm $(npm --version)"
for source in package.json package-lock.json vite.admin.config.js src/components/viewer/OrderViewer.jsx; do
  test -s "../frontend/$source" || fail "Missing frontend/$source. Check the Render root and branch."
done

# The read-only viewer is built from the storefront source, then served by Django.
python -m pip install -r requirements.txt
npm --prefix ../frontend ci --include=dev --no-audit --no-fund
npm --prefix ../frontend run build:admin
viewer=orders/viewer/viewer.js
bundle="apps/orders/static/$viewer"
test -s "$bundle" || fail "Missing or empty $bundle"
node --input-type=module --check < "$bundle"
python manage.py check
found=$(python manage.py findstatic "$viewer" --first --verbosity 0)
test -n "$found" && test "$found" -ef "$bundle" || fail "findstatic did not resolve $bundle"
echo "Django found $found"
python manage.py collectstatic --noinput
python manage.py shell -c '
from django.contrib.staticfiles.storage import staticfiles_storage as storage
from pathlib import Path
assets = ["orders/inspection.js", "orders/inspection.css"]
assets.extend(str(path.relative_to("apps/orders/static"))
              for path in Path("apps/orders/static/orders/viewer").rglob("*") if path.is_file())
for asset in assets:
    name = storage.stored_name(asset)
    if not storage.exists(name) or not storage.size(name):
        raise SystemExit(f"Missing or empty collected asset: {name}")
    print("Collected", storage.url(asset))
'

# Apply additive migrations only after the release assets have been verified.
python manage.py migrate --noinput
