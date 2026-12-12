#!/bin/bash
# Refreshes the small dogs page from BigQuery and pushes it live.
# Run manually, or via the com.apa.small-dogs LaunchAgent (every 30 min).
set -e
cd "$(dirname "$0")"
FETCH_TIMEOUT=300
.venv/bin/python fetch_data.py &
FETCH_PID=$!
( sleep $FETCH_TIMEOUT && kill -9 $FETCH_PID 2>/dev/null ) &
WATCHER_PID=$!
if wait $FETCH_PID; then kill $WATCHER_PID 2>/dev/null; else kill $WATCHER_PID 2>/dev/null; echo "fetch failed $(date)"; exit 1; fi
git add data/dogs.json
git diff --staged --quiet && echo "No changes $(date)" && exit 0
git commit -q -m "Update small dogs $(date +'%Y-%m-%d %H:%M')"
git push -q origin main
echo "Pushed $(date)"
