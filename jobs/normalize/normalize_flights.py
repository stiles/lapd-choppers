#!/usr/bin/env python3
"""
Normalize raw FlightRadar24 JSON data to parquet tables.

Creates two tables:
- points: time-series position data (flight_id, timestamp, lat, lon, alt, speed, etc.)
- flights: per-flight summaries (flight_id, icao24, duration, distance, bbox, stats)

Usage:
    python jobs/normalize/normalize_flights.py --date 2025-01-01
    python jobs/normalize/normalize_flights.py --month 2025-01
    python jobs/normalize/normalize_flights.py --all

Output:
    data/processed/points/{year}/{month}/points.parquet
    data/processed/flights/{year}/{month}/flights.parquet
"""

import argparse
import json
import logging
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from pyarrow import fs


# Directories
PROJECT_ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_ROOT / "data" / "raw" / "flights"
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
POINTS_DIR = PROCESSED_DIR / "points"
FLIGHTS_DIR = PROCESSED_DIR / "flights"
LOG_DIR = PROJECT_ROOT / "logs" / "normalize"

# Create directories
POINTS_DIR.mkdir(parents=True, exist_ok=True)
FLIGHTS_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.FileHandler(LOG_DIR / f"{datetime.now().strftime('%Y-%m-%d')}.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)


# Data quality thresholds
MAX_SPEED_KTS = 200  # Max ground speed in knots (reasonable for helicopters)
MAX_ALT_FT = 20000   # Max altitude in feet
MIN_POINTS = 5       # Minimum points for a valid flight
MIN_DURATION_S = 60  # Minimum flight duration in seconds


@dataclass
class FlightStats:
    """Per-flight statistics"""
    flight_id: str
    icao24: str
    n_number: str
    callsign: Optional[str]
    aircraft_type: Optional[str]
    
    # Temporal
    first_seen: datetime
    last_seen: datetime
    takeoff: Optional[datetime]
    landed: Optional[datetime]
    duration_s: float
    
    # Spatial
    min_lat: float
    max_lat: float
    min_lon: float
    max_lon: float
    
    # Altitude (feet)
    min_alt: float
    max_alt: float
    median_alt: float
    
    # Speed (knots)
    min_speed: float
    max_speed: float
    median_speed: float
    
    # Distance (km)
    distance_km: float
    
    # Quality
    num_points: int
    num_points_filtered: int
    sources: str
    flight_ended: bool
    
    # Source
    src: str = "flightradar24"


def haversine_distance(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """
    Calculate great circle distance between two points in km.
    Uses the haversine formula.
    """
    from math import radians, sin, cos, sqrt, atan2
    
    R = 6371  # Earth radius in km
    
    lat1, lon1, lat2, lon2 = map(radians, [lat1, lon1, lat2, lon2])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    c = 2 * atan2(sqrt(a), sqrt(1-a))
    
    return R * c


def parse_timestamp(ts_str: str) -> datetime:
    """Parse ISO timestamp string to datetime."""
    return datetime.fromisoformat(ts_str.replace('Z', '+00:00'))


def load_flight_metadata(flight_path: Path) -> Optional[Dict]:
    """Load flight metadata JSON."""
    try:
        with open(flight_path) as f:
            return json.load(f)
    except Exception as e:
        logger.error(f"Failed to load {flight_path}: {e}")
        return None


def load_flight_tracks(tracks_path: Path) -> Optional[List[Dict]]:
    """Load flight tracks JSON."""
    try:
        with open(tracks_path) as f:
            data = json.load(f)
            # Handle nested structure: data[0]["tracks"]
            if isinstance(data, dict) and "data" in data:
                if data["data"] and "tracks" in data["data"][0]:
                    return data["data"][0]["tracks"]
            return None
    except Exception as e:
        logger.error(f"Failed to load {tracks_path}: {e}")
        return None


def filter_tracks(tracks: List[Dict]) -> Tuple[List[Dict], Dict]:
    """
    Filter tracks for quality issues.
    
    Returns: (filtered_tracks, qa_stats)
    """
    qa_stats = {
        "total": len(tracks),
        "invalid_coords": 0,
        "invalid_speed": 0,
        "invalid_altitude": 0,
        "missing_timestamp": 0,
        "passed": 0
    }
    
    filtered = []
    
    for track in tracks:
        # Check required fields
        if not track.get("timestamp"):
            qa_stats["missing_timestamp"] += 1
            continue
            
        # Check coordinates
        lat = track.get("lat")
        lon = track.get("lon")
        if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
            qa_stats["invalid_coords"] += 1
            continue
        
        # Check speed
        speed = track.get("gspeed", 0)
        if speed > MAX_SPEED_KTS:
            qa_stats["invalid_speed"] += 1
            continue
        
        # Check altitude
        alt = track.get("alt", 0)
        if alt > MAX_ALT_FT or alt < -500:  # Allow some below sea level
            qa_stats["invalid_altitude"] += 1
            continue
        
        qa_stats["passed"] += 1
        filtered.append(track)
    
    return filtered, qa_stats


def calculate_flight_distance(tracks: List[Dict]) -> float:
    """Calculate total flight distance in km."""
    if len(tracks) < 2:
        return 0.0
    
    total_distance = 0.0
    for i in range(1, len(tracks)):
        prev = tracks[i-1]
        curr = tracks[i]
        
        distance = haversine_distance(
            prev["lat"], prev["lon"],
            curr["lat"], curr["lon"]
        )
        total_distance += distance
    
    return total_distance


def process_flight(icao24: str, date_str: str, flight_file: Path) -> Optional[Tuple[List[Dict], FlightStats]]:
    """
    Process a single flight: load metadata and tracks, calculate stats.
    
    Returns: (points_records, flight_stats) or None if invalid
    """
    flight_id = flight_file.stem  # e.g., "flight_3ca07630"
    tracks_file = flight_file.parent / f"{flight_id}_tracks.json"
    
    # Load metadata
    metadata = load_flight_metadata(flight_file)
    if not metadata:
        return None
    
    # Load tracks
    tracks = load_flight_tracks(tracks_file)
    if not tracks:
        logger.warning(f"No tracks found for {flight_id}")
        return None
    
    # Filter tracks
    filtered_tracks, qa_stats = filter_tracks(tracks)
    
    if len(filtered_tracks) < MIN_POINTS:
        logger.warning(f"Flight {flight_id} has only {len(filtered_tracks)} valid points (min={MIN_POINTS})")
        return None
    
    # Parse timestamps
    first_seen = parse_timestamp(filtered_tracks[0]["timestamp"])
    last_seen = parse_timestamp(filtered_tracks[-1]["timestamp"])
    duration_s = (last_seen - first_seen).total_seconds()
    
    if duration_s < MIN_DURATION_S:
        logger.warning(f"Flight {flight_id} too short: {duration_s}s (min={MIN_DURATION_S})")
        return None
    
    # Calculate distance
    distance_km = calculate_flight_distance(filtered_tracks)
    
    # Spatial bounds
    lats = [t["lat"] for t in filtered_tracks]
    lons = [t["lon"] for t in filtered_tracks]
    
    # Altitude stats
    alts = [t.get("alt", 0) for t in filtered_tracks]
    
    # Speed stats
    speeds = [t.get("gspeed", 0) for t in filtered_tracks]
    
    # Sources
    sources = set(t.get("source", "UNKNOWN") for t in filtered_tracks)
    
    # Build flight stats
    flight_stats = FlightStats(
        flight_id=metadata.get("fr24_id"),
        icao24=icao24,
        n_number=metadata.get("reg", ""),
        callsign=metadata.get("callsign"),
        aircraft_type=metadata.get("type"),
        first_seen=first_seen,
        last_seen=last_seen,
        takeoff=parse_timestamp(metadata["datetime_takeoff"]) if metadata.get("datetime_takeoff") else None,
        landed=parse_timestamp(metadata["datetime_landed"]) if metadata.get("datetime_landed") else None,
        duration_s=duration_s,
        min_lat=min(lats),
        max_lat=max(lats),
        min_lon=min(lons),
        max_lon=max(lons),
        min_alt=min(alts),
        max_alt=max(alts),
        median_alt=pd.Series(alts).median(),
        min_speed=min(speeds),
        max_speed=max(speeds),
        median_speed=pd.Series(speeds).median(),
        distance_km=distance_km,
        num_points=qa_stats["total"],
        num_points_filtered=qa_stats["passed"],
        sources=",".join(sorted(sources)),
        flight_ended=metadata.get("flight_ended", False)
    )
    
    # Build points records
    points_records = []
    for track in filtered_tracks:
        # Ensure callsign has "N" prefix if it's a known LAPD tail
        callsign = track.get("callsign", "")
        if callsign and not callsign.startswith("N"):
            # Add "N" prefix to match standard format
            callsign = f"N{callsign}"
        
        points_records.append({
            "flight_id": metadata.get("fr24_id"),
            "icao24": icao24,
            "timestamp": track["timestamp"],
            "lat": track["lat"],
            "lon": track["lon"],
            "altitude_ft": track.get("alt", 0),
            "groundspeed_kts": track.get("gspeed", 0),
            "vertical_speed_fpm": track.get("vspeed", 0),
            "heading_deg": track.get("track", 0),
            "squawk": track.get("squawk"),
            "callsign": callsign,
            "source": track.get("source", "UNKNOWN")
        })
    
    return points_records, flight_stats


def process_date(date_str: str) -> Tuple[int, int, int]:
    """
    Process all flights for a given date.
    
    Returns: (num_flights_processed, num_points_total, num_flights_skipped)
    """
    logger.info(f"Processing date: {date_str}")
    
    all_points = []
    all_flights = []
    num_skipped = 0
    
    # Find all flights for this date across all helicopters
    for icao_dir in RAW_DIR.iterdir():
        if not icao_dir.is_dir():
            continue
        
        icao24 = icao_dir.name
        date_dir = icao_dir / date_str
        
        if not date_dir.exists():
            continue
        
        # Process each flight in this date directory
        flight_files = sorted(date_dir.glob("flight_*.json"))
        # Exclude tracks files
        flight_files = [f for f in flight_files if not f.stem.endswith("_tracks")]
        
        for flight_file in flight_files:
            result = process_flight(icao24, date_str, flight_file)
            
            if result:
                points, flight_stats = result
                all_points.extend(points)
                all_flights.append(flight_stats)
            else:
                num_skipped += 1
    
    if not all_points:
        logger.warning(f"No valid flights found for {date_str}")
        return 0, 0, num_skipped
    
    # Determine year/month for partitioning
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    year = dt.year
    month = dt.month
    
    # Save points
    points_df = pd.DataFrame(all_points)
    points_df["timestamp"] = pd.to_datetime(points_df["timestamp"])
    points_df = points_df.sort_values(["icao24", "flight_id", "timestamp"])
    
    points_output_dir = POINTS_DIR / str(year) / f"{month:02d}"
    points_output_dir.mkdir(parents=True, exist_ok=True)
    points_output_file = points_output_dir / f"points_{date_str}.parquet"
    
    points_df.to_parquet(
        points_output_file,
        engine="pyarrow",
        compression="snappy",
        index=False
    )
    
    # Save flights
    flights_df = pd.DataFrame([vars(f) for f in all_flights])
    flights_df = flights_df.sort_values(["icao24", "first_seen"])
    
    flights_output_dir = FLIGHTS_DIR / str(year) / f"{month:02d}"
    flights_output_dir.mkdir(parents=True, exist_ok=True)
    flights_output_file = flights_output_dir / f"flights_{date_str}.parquet"
    
    flights_df.to_parquet(
        flights_output_file,
        engine="pyarrow",
        compression="snappy",
        index=False
    )
    
    logger.info(f"✓ {date_str}: {len(all_flights)} flights, {len(all_points):,} points, {num_skipped} skipped")
    
    return len(all_flights), len(all_points), num_skipped


def process_month(year: int, month: int) -> Dict:
    """Process all dates in a given month."""
    logger.info(f"Processing month: {year}-{month:02d}")
    
    # Find all dates in this month
    dates = set()
    for icao_dir in RAW_DIR.iterdir():
        if not icao_dir.is_dir():
            continue
        
        for date_dir in icao_dir.iterdir():
            if not date_dir.is_dir():
                continue
            
            date_str = date_dir.name
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
                if dt.year == year and dt.month == month:
                    dates.add(date_str)
            except ValueError:
                continue
    
    if not dates:
        logger.warning(f"No dates found for {year}-{month:02d}")
        return {"dates": 0, "flights": 0, "points": 0, "skipped": 0}
    
    # Process each date
    total_flights = 0
    total_points = 0
    total_skipped = 0
    
    for date_str in sorted(dates):
        num_flights, num_points, num_skipped = process_date(date_str)
        total_flights += num_flights
        total_points += num_points
        total_skipped += num_skipped
    
    logger.info(f"✓ Month {year}-{month:02d}: {len(dates)} dates, {total_flights} flights, {total_points:,} points")
    
    return {
        "dates": len(dates),
        "flights": total_flights,
        "points": total_points,
        "skipped": total_skipped
    }


def process_all() -> Dict:
    """Process all available data."""
    logger.info("Processing all data")
    
    # Find all unique year/month combinations
    year_months = set()
    
    for icao_dir in RAW_DIR.iterdir():
        if not icao_dir.is_dir():
            continue
        
        for date_dir in icao_dir.iterdir():
            if not date_dir.is_dir():
                continue
            
            date_str = date_dir.name
            try:
                dt = datetime.strptime(date_str, "%Y-%m-%d")
                year_months.add((dt.year, dt.month))
            except ValueError:
                continue
    
    if not year_months:
        logger.error("No data found to process")
        return {"months": 0, "flights": 0, "points": 0}
    
    logger.info(f"Found {len(year_months)} unique months to process")
    
    # Process each month
    total_dates = 0
    total_flights = 0
    total_points = 0
    total_skipped = 0
    
    for year, month in sorted(year_months):
        stats = process_month(year, month)
        total_dates += stats["dates"]
        total_flights += stats["flights"]
        total_points += stats["points"]
        total_skipped += stats["skipped"]
    
    logger.info(f"✓ ALL: {len(year_months)} months, {total_dates} dates, {total_flights} flights, {total_points:,} points")
    
    return {
        "months": len(year_months),
        "dates": total_dates,
        "flights": total_flights,
        "points": total_points,
        "skipped": total_skipped
    }


def main():
    parser = argparse.ArgumentParser(description="Normalize raw flight data to parquet")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--date", help="Process single date (YYYY-MM-DD)")
    group.add_argument("--month", help="Process single month (YYYY-MM)")
    group.add_argument("--all", action="store_true", help="Process all available data")
    
    args = parser.parse_args()
    
    try:
        if args.date:
            num_flights, num_points, num_skipped = process_date(args.date)
            logger.info(f"Summary: {num_flights} flights, {num_points:,} points, {num_skipped} skipped")
            
        elif args.month:
            year, month = map(int, args.month.split("-"))
            stats = process_month(year, month)
            logger.info(f"Summary: {stats}")
            
        elif args.all:
            stats = process_all()
            logger.info(f"Summary: {stats}")
    
    except Exception as e:
        logger.error(f"Processing failed: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()

