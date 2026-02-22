#!/bin/bash
# Batch capture for date range
# Usage: ./scripts/batch_capture.sh 2025-01-01 2025-10-12

set -e

# Compute today/yesterday in a cross-platform way (GNU/BSD)
TODAY=$(date "+%Y-%m-%d")
YESTERDAY=$(date -I -d "yesterday" 2>/dev/null || date -v-1d "+%Y-%m-%d")

# Args (default END to yesterday to avoid future dates)
START_DATE=${1:-2025-01-01}
END_DATE_INPUT=${2:-$YESTERDAY}

# Clamp end to most recent completed day (yesterday)
if [[ "$END_DATE_INPUT" > "$YESTERDAY" ]]; then
    EFFECTIVE_END="$YESTERDAY"
else
    EFFECTIVE_END="$END_DATE_INPUT"
fi

# If start is after effective end, nothing to do
if [[ "$START_DATE" > "$EFFECTIVE_END" ]]; then
    echo "========================================"
    echo "LAPD Helicopters - Batch Capture"
    echo "========================================"
    echo "Requested range: $START_DATE to $END_DATE_INPUT"
    echo "Most recent completed date: $YESTERDAY"
    echo ""
    echo "Nothing to capture: start date is after most recent completed date."
    exit 0
fi

echo "========================================"
echo "LAPD Helicopters - Batch Capture"
echo "========================================"
echo "Requested range: $START_DATE to $END_DATE_INPUT"
echo "Effective end date: $EFFECTIVE_END (most recent completed day)"
echo ""

# Activate venv
source .venv/bin/activate

# Generate date range
current=$START_DATE
end=$EFFECTIVE_END

total=0
captured=0
skipped=0

while [ "$current" != $(date -I -d "$end + 1 day" 2>/dev/null || date -j -v+1d -f "%Y-%m-%d" "$end" "+%Y-%m-%d") ]; do
    total=$((total + 1))
    
    LOG_FILE="logs/capture/$current.jsonl"
    # Determine if raw data exists for this date (any tail with this date directory)
    if find data/raw/flights -type d -mindepth 2 -maxdepth 2 -name "$current" | grep -q . 2>/dev/null; then
        HAS_DATA=1
    else
        HAS_DATA=0
    fi
    
    # Skip only if both a completed log exists AND raw data exists.
    if [ -f "$LOG_FILE" ] && grep -q '"overall"' "$LOG_FILE" 2>/dev/null && [ "$HAS_DATA" -eq 1 ]; then
        echo "[$total] $current - SKIP (already captured)"
        skipped=$((skipped + 1))
    else
        if [ -f "$LOG_FILE" ] && grep -q '"overall"' "$LOG_FILE" 2>/dev/null && [ "$HAS_DATA" -eq 0 ]; then
            echo "[$total] $current - CAPTURING... (stale log found; no raw data)"
        else
            echo "[$total] $current - CAPTURING..."
        fi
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

