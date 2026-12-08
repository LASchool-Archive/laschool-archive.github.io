#!/bin/bash
# Download every LASchool edition from the Wayback Machine (sequential, rate limited).
cd "$(dirname "$0")/.." || exit 1
F() { python3 -I scripts/fetch_wayback.py "$@" --workers 2; }
D=laschool4education.com
mkdir -p logs
for y in 2011 2013 2018 2015 2014; do F $y.$D raw/$y; done
F $D raw/root-2010 --root-host --to 20101231
F $D raw/root-2011 --root-host --from 20110101 --to 20111231
F $D raw/root-hub --root-host --from 20120101 --to 20191231
