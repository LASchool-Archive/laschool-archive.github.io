#!/bin/bash
# Wait for archive.org to accept connections again, then run the full download.
cd "$(dirname "$0")/.." || exit 1
until curl -sf -o /dev/null --max-time 30 "https://web.archive.org/cdx/search/cdx?url=laschool4education.com&limit=1"; do
  echo "$(date +%H:%M) archive.org still blocking; waiting 5 min"; sleep 300
done
echo "$(date +%H:%M) unblocked, starting"
export WAYBACK_INTERVAL=4
./scripts/fetch_all.sh
