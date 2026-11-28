#!/usr/bin/env python3
"""
Capture FR24 flights for LAPD helicopters by registration (N-number) for a given date.

Workflow:
- Read aircraft list from data/reference/aircraft_master.json
- For each helicopter (registration, icao24):
  - Call get_flight_ids_by_registration(registration, date_from, date_to)
  - For each flight ID, call get_flight_tracks(fr24_id)
  - Save JSON outputs under data/raw/flights/{icao24}/{YYYY-MM-DD}/
  - Skip downloads that already exist
- Log capture results to logs/capture/{YYYY-MM-DD}.jsonl

Usage:
  export FLIGHTRADAR_API_KEY=your_token
  python jobs/capture/capture_flights.py --date 2025-10-10
  python jobs/capture/capture_flights.py --date 2025-10-10 --only N230LA

Notes:
- This script aims to be economical with requests: it skips existing flight tracks
- It operates on one date at a time (UTC day window)
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from pyfr24 import FR24API

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_PATH = ROOT / "data" / "reference" / "aircraft_master.json"
RAW_ROOT = ROOT / "data" / "raw" / "flights"
LOGS_ROOT = ROOT / "logs" / "capture"


def load_aircraft_master() -> List[Dict]:
    if not REFERENCE_PATH.exists():
        print(f"ERROR: Missing aircraft master at {REFERENCE_PATH}")
        sys.exit(1)
    with open(REFERENCE_PATH, "r") as f:
        return json.load(f)


def ensure_dirs(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def build_partition_dir(icao24: str, date_str: str) -> Path:
    return RAW_ROOT / icao24 / date_str


def write_json(path: Path, data: Dict) -> None:
    ensure_dirs(path.parent)
    with open(path, "w") as f:
        json.dump(data, f, indent=2)


def append_log(date_str: str, record: Dict) -> None:
    ensure_dirs(LOGS_ROOT)
    log_path = LOGS_ROOT / f"{date_str}.jsonl"
    with open(log_path, "a") as f:
        f.write(json.dumps(record) + "\n")


def get_env_token() -> str:
    token = os.getenv("FLIGHTRADAR_API_KEY")
    if not token:
        print("ERROR: FLIGHTRADAR_API_KEY environment variable not set")
        sys.exit(1)
    return token


def capture_for_registration(api: FR24API, registration: str, icao24: str, date_str: str) -> Dict:
    """
    Capture all flights for a single registration on a given date.
    Returns a summary record for logging.
    """
    # Build date window: [date_str, date_str + 1 day)
    date_from = date_str
    date_to = (datetime.strptime(date_str, "%Y-%m-%d") + timedelta(days=1)).strftime("%Y-%m-%d")

    partition_dir = build_partition_dir(icao24, date_str)
    ensure_dirs(partition_dir)

    flights_found = 0
    points_total = 0
    errors: List[str] = []
    saved_flights: List[str] = []

    try:
        # Ensure registration has leading 'N'
        reg = registration if registration.upper().startswith("N") else f"N{registration}"
        flights_resp = api.get_flight_ids_by_registration(
            registration=reg,
            date_from=date_from,
            date_to=date_to,
        )
    except Exception as e:
        errors.append(f"get_flight_ids_by_registration error: {repr(e)}")
        return {
            "icao24": icao24,
            "registration": registration,
            "date": date_str,
            "flights": 0,
            "points_total": 0,
            "saved_flights": [],
            "errors": errors,
        }

    # Expected shape: {"data": [ { "fr24_id": "...", ... ]}
    flights_list = []
    if isinstance(flights_resp, dict) and flights_resp.get("data"):
        flights_list = flights_resp["data"]
    elif isinstance(flights_resp, list):
        flights_list = flights_resp

    flights_found = len(flights_list)

    for flight in flights_list:
        # Try to extract FR24 ID from various possible keys
        fr24_id = None
        if isinstance(flight, dict):
            fr24_id = flight.get("fr24_id") or flight.get("id") or flight.get("flight_id")
        else:
            fr24_id = str(flight)

        if not fr24_id:
            errors.append("missing fr24_id in flight entry")
            continue

        # File paths
        summary_path = partition_dir / f"flight_{fr24_id}.json"
        tracks_path = partition_dir / f"flight_{fr24_id}_tracks.json"

        # Skip if tracks already exist
        if tracks_path.exists():
            saved_flights.append(fr24_id)
            continue

        # Save summary if we have it
        if isinstance(flight, dict):
            try:
                write_json(summary_path, flight)
            except Exception as e:
                errors.append(f"write summary error {fr24_id}: {repr(e)}")

        # Fetch tracks
        try:
            tracks = api.get_flight_tracks(fr24_id)
        except Exception as e:
            errors.append(f"get_flight_tracks error {fr24_id}: {repr(e)}")
            continue

        # Save tracks JSON and count points robustly
        try:
            # Normalize to a dict
            normalized = tracks if isinstance(tracks, dict) else {"data": tracks}
            write_json(tracks_path, normalized)
            saved_flights.append(fr24_id)

            # Robust point counting across possible shapes
            # Common structure: {"data": [{"fr24_id": "...", "tracks": [...]}]}
            points_count = 0
            
            if isinstance(normalized.get("data"), list):
                for item in normalized["data"]:
                    if isinstance(item, dict):
                        # Check for tracks array inside the flight object
                        if "tracks" in item and isinstance(item["tracks"], list):
                            points_count += len(item["tracks"])
                        # Or the item itself might be a track point
                        elif "timestamp" in item or "lat" in item:
                            points_count += 1
                    else:
                        points_count += 1
            elif isinstance(normalized.get("tracks"), list):
                # Direct tracks array
                points_count = len(normalized["tracks"])
            elif isinstance(normalized, list):
                points_count = len(normalized)

            points_total += points_count

            # Flag sparse tracks for recheck
            if points_count < 5:
                errors.append(f"sparse tracks {fr24_id}: {points_count} points")
        except Exception as e:
            errors.append(f"write tracks error {fr24_id}: {repr(e)}")

    return {
        "icao24": icao24,
        "registration": registration,
        "date": date_str,
        "flights": flights_found,
        "points_total": points_total,
        "saved_flights": saved_flights,
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture FR24 flights for LAPD helicopters by date")
    parser.add_argument("--date", help="Date (YYYY-MM-DD). Default: yesterday")
    parser.add_argument("--only", help="Optional: registration to restrict to a single helicopter (e.g., N230LA)")

    args = parser.parse_args()

    date_str = args.date or (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    token = get_env_token()

    api = FR24API(token)

    aircraft = load_aircraft_master()
    # Capture active tails only; retired entries stay in the master for history
    reg_to_icao = [
        (a.get("n_number"), a.get("icao24"))
        for a in aircraft
        if a.get("n_number") and a.get("icao24") and a.get("active", True)
    ]

    # Filter if --only provided (accept N233LA or 233LA)
    if args.only:
        only_reg = args.only.upper().lstrip("N")
        reg_to_icao = [x for x in reg_to_icao if x[0].upper().lstrip("N") == only_reg]
        if not reg_to_icao:
            print(f"No aircraft found matching registration {args.only}")
            return 1

    print(f"Capturing flights for {len(reg_to_icao)} aircraft on {date_str}...")

    overall = {
        "date": date_str,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "aircraft": len(reg_to_icao),
        "success": 0,
        "errors": 0,
    }

    for registration, icao24 in reg_to_icao:
        print(f"- {registration} ({icao24})")
        record = capture_for_registration(api, registration, icao24, date_str)
        append_log(date_str, record)
        if record.get("errors"):
            overall["errors"] += 1
        else:
            overall["success"] += 1

    overall["finished_at"] = datetime.now(timezone.utc).isoformat()
    append_log(date_str, {"overall": overall})

    print("Done.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
