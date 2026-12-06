#!/bin/sh
# Container start: data folder, public address, the shipped events and catalog, the message sender, then the web server.
set -e

export FORAGE_DATA_DIR="${BOTTLE_APP_DATA_DIR:-/data/app_data/forage}"
export FORAGE_PUBLIC_URL="${FORAGE_PUBLIC_URL:-https://${BOTTLE_APP_NAME}.${BOTTLE_ZONE_DOMAIN}}"
export FORAGE_SECURE_COOKIES=1

python -m forage.jobs snapshot load

# Send the welcome emails and texts that have come due, every 15 minutes.
( while true; do sleep 900; python -m forage.jobs drip-run || true; done ) &

exec waitress-serve --host=0.0.0.0 --port=8080 --threads=8 wsgi:app
