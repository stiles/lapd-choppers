#!/bin/bash
# Batch capture for date range
# Usage:
#   ./scripts/batch_capture.sh 2025-01-01 2025-10-12
#   ./scripts/batch_capture.sh 2025-04-03 2026-11-26 --only N233LA

set -e

# Compute today/yesterday in a cross-platform way (GNU/BSD)
TODAY=$(date "+%Y-%m-%d")
YESTERDAY=$(date -I -d "yesterday" 2>/dev/null || date -v-1d "+%Y-%m-%d")

START_DATE=""
END_DATE_INPUT=""
ONLY_REG=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --only)
            ONLY_REG="${2:-}"
            if [[ -z "$ONLY_REG" ]]; then
                echo "Error: --only requires a registration (e.g. N233LA)"
                exit 1
            fi
            shift 2
            ;;
        --only=*)
            ONLY_REG="${1#--only=}"
            shift
            ;;
        -*)
            echo "Unknown option: $1"
            exit 1
            ;;
        *)
            if [[ -z "$START_DATE" ]]; then
                START_DATE="$1"
            elif [[ -z "$END_DATE_INPUT" ]]; then
                END_DATE_INPUT="$1"
            else
                echo "Unexpected argument: $1"
                exit 1
            fi
            shift
            ;;
    esac
done

START_DATE=${START_DATE:-2025-01-01}
END_DATE_INPUT=${END_DATE_INPUT:-$YESTERDAY}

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

# Activate venv
source .venv/bin/activate

ONLY_ARGS=()
ONLY_ICAO=""
if [[ -n "$ONLY_REG" ]]; then
    # Resolve icao24 and normalize registration (accept N233LA or 233LA)
    ONLY_INFO=$(python - <<PY
import json
from pathlib import Path
reg = "$ONLY_REG".upper().lstrip("N")
master = json.loads(Path("data/reference/aircraft_master.json").read_text())
match = next((a for a in master if a.get("n_number", "").upper() == reg), None)
if not match:
    raise SystemExit(f"No aircraft found matching registration {reg}")
print(match["n_number"])
print(match["icao24"])
PY
)
    ONLY_REG=$(echo "$ONLY_INFO" | sed -n '1p')
    ONLY_ICAO=$(echo "$ONLY_INFO" | sed -n '2p')
    ONLY_ARGS=(--only "$ONLY_REG")
fi

echo "========================================"
echo "LAPD Helicopters - Batch Capture"
echo "========================================"
echo "Requested range: $START_DATE to $END_DATE_INPUT"
echo "Effective end date: $EFFECTIVE_END (most recent completed day)"
if [[ -n "$ONLY_REG" ]]; then
    echo "Only: N${ONLY_REG} (${ONLY_ICAO})"
fi
echo ""

# Generate date range
current=$START_DATE
end=$EFFECTIVE_END

total=0
captured=0
skipped=0

while [ "$current" != $(date -I -d "$end + 1 day" 2>/dev/null || date -j -v+1d -f "%Y-%m-%d" "$end" "+%Y-%m-%d") ]; do
    total=$((total + 1))

    if [[ -n "$ONLY_ICAO" ]]; then
        # Single-tail backfill: skip only if this icao24 already has a date folder
        if [[ -d "data/raw/flights/${ONLY_ICAO}/${current}" ]]; then
            echo "[$total] $current - SKIP (N${ONLY_REG} already captured)"
            skipped=$((skipped + 1))
        else
            echo "[$total] $current - CAPTURING N${ONLY_REG}..."
            python jobs/capture/capture_flights.py --date "$current" "${ONLY_ARGS[@]}"
            captured=$((captured + 1))
            sleep 0.5
        fi
    else
        LOG_FILE="logs/capture/$current.jsonl"
        # Fleet run: skip only if both a completed log exists AND raw data exists.
        if find data/raw/flights -type d -mindepth 2 -maxdepth 2 -name "$current" | grep -q . 2>/dev/null; then
            HAS_DATA=1
        else
            HAS_DATA=0
        fi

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
            sleep 0.5
        fi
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
if [[ -n "$ONLY_ICAO" ]]; then
    echo "N${ONLY_REG} storage:"
    du -sh "data/raw/flights/${ONLY_ICAO}" 2>/dev/null || echo "(no data yet)"
    echo "N${ONLY_REG} track files:"
    find "data/raw/flights/${ONLY_ICAO}" -name "*_tracks.json" 2>/dev/null | wc -l
else
    echo "Storage usage:"
    du -sh data/raw/flights
    echo ""
    echo "Total flights:"
    find data/raw/flights -name "*_tracks.json" | wc -l
fi
