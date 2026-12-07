#!/usr/bin/env bash
# Background, resumable full pull. Safe to re-run; skips completed windows, dedupes by id.
cd "$(dirname "$0")"
mkdir -p logs
exec python3 src/godel_fetch.py --years 5 "$@" >> logs/godel_pull.log 2>&1
