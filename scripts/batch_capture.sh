#!/bin/bash
# Batch capture for date range
# Usage: ./scripts/batch_capture.sh 2025-01-01 2025-10-12

set -e

START_DATE=${1:-2025-01-01}
END_DATE=${2:-2025-10-12}

echo "========================================"
echo "LAPD Helicopters - Batch Capture"
echo "========================================"
echo "Date range: $START_DATE to $END_DATE"
echo ""

# Activate venv
source .venv/bin/activate

# Generate date range
current=$START_DATE
end=$END_DATE

total=0
captured=0
skipped=0

while [ "$current" != $(date -I -d "$end + 1 day" 2>/dev/null || date -j -v+1d -f "%Y-%m-%d" "$end" "+%Y-%m-%d") ]; do
    total=$((total + 1))
    
    # Check if already captured (log exists with overall summary)
    if [ -f "logs/capture/$current.jsonl" ] && grep -q '"overall"' "logs/capture/$current.jsonl" 2>/dev/null; then
        echo "[$total] $current - SKIP (already captured)"
        skipped=$((skipped + 1))
    else
        echo "[$total] $current - CAPTURING..."
        python jobs/capture/capture_flights.py --date "$current"
        captured=$((captured + 1))
        
        # Small delay to be polite to API
        sleep 0.5
    fi
    
    # Next day
    current=$(date -I -d "$current + 1 day" 2>/dev/null || date -j -v+1d -f "%Y-%m-%d" "$current" "+%Y-%m-%d")
done

echo ""
echo "========================================"
echo "Batch Capture Complete"
echo "========================================"
echo "Total days: $total"
echo "Captured: $captured"
echo "Skipped: $skipped"
echo ""
echo "Storage usage:"
du -sh data/raw/flights
echo ""
echo "Total flights:"
find data/raw/flights -name "*_tracks.json" | wc -l

