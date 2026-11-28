#!/usr/bin/env python3
"""
Quality assurance checks for normalized flight data.

Checks:
- Completeness: which dates/helicopters are missing?
- Anomalies: suspicious speeds, altitudes, durations
- Gaps: time gaps within flights
- Statistics: flights per day, points per flight, etc.

Usage:
    python jobs/normalize/qa_flights.py --date 2025-01-15
    python jobs/normalize/qa_flights.py --month 2025-01
    python jobs/normalize/qa_flights.py --summary
"""

import argparse
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
POINTS_DIR = PROCESSED_DIR / "points"
FLIGHTS_DIR = PROCESSED_DIR / "flights"
REFERENCE_DIR = PROJECT_ROOT / "data" / "reference"


def check_date(date_str: str) -> None:
    """Check that normalized parquet files exist for a single date and print counts."""
    print(f"\n{'='*60}")
    print(f"QA CHECK: {date_str}")
    print(f"{'='*60}")

    year, month, _ = date_str.split("-")
    points_file = POINTS_DIR / year / month / f"points_{date_str}.parquet"
    flights_file = FLIGHTS_DIR / year / month / f"flights_{date_str}.parquet"

    ok = True
    if not points_file.exists():
        print(f"❌ Missing points file: {points_file}")
        ok = False
    else:
        points_df = pd.read_parquet(points_file)
        print(f"✓ Points: {len(points_df):,} rows ({points_file.name})")

    if not flights_file.exists():
        print(f"❌ Missing flights file: {flights_file}")
        ok = False
    else:
        flights_df = pd.read_parquet(flights_file)
        hours = flights_df["duration_s"].sum() / 3600 if len(flights_df) else 0
        print(f"✓ Flights: {len(flights_df):,} ({hours:.1f} hours) ({flights_file.name})")
        if len(flights_df):
            by_tail = flights_df.groupby("n_number")["flight_id"].count().sort_values(ascending=False)
            print("\nFlights by tail:")
            for n_number, count in by_tail.items():
                print(f"  {n_number}: {count}")

    if not ok:
        sys.exit(1)


def load_aircraft_master():
    """Load aircraft master to get list of all helicopters."""
    import json
    
    master_file = REFERENCE_DIR / "aircraft_master.json"
    with open(master_file) as f:
        aircraft = json.load(f)
    
    return {a["icao24"]: a["n_number"] for a in aircraft}


def check_completeness(year: int, month: int):
    """Check which dates have data and which helicopters are represented."""
    print(f"\n{'='*60}")
    print(f"COMPLETENESS CHECK: {year}-{month:02d}")
    print(f"{'='*60}")
    
    # Load all flights for the month
    month_dir = FLIGHTS_DIR / str(year) / f"{month:02d}"
    
    if not month_dir.exists():
        print(f"❌ No data found for {year}-{month:02d}")
        return
    
    flight_files = sorted(month_dir.glob("flights_*.parquet"))
    
    if not flight_files:
        print(f"❌ No flight files found in {month_dir}")
        return
    
    print(f"✓ Found {len(flight_files)} flight files")
    
    # Load all flights
    dfs = []
    for file in flight_files:
        df = pd.read_parquet(file)
        dfs.append(df)
    
    flights_df = pd.concat(dfs, ignore_index=True)
    
    # Get aircraft master
    aircraft_master = load_aircraft_master()
    
    print(f"\nTotal flights: {len(flights_df):,}")
    print(f"Total points: {flights_df['num_points_filtered'].sum():,}")
    print(f"Date range: {flights_df['first_seen'].min()} to {flights_df['last_seen'].max()}")
    
    # Flights by helicopter
    print(f"\n{'Helicopter':<12} {'Flights':<10} {'Total Points':<15}")
    print("-" * 40)
    
    by_icao = flights_df.groupby("icao24").agg({
        "flight_id": "count",
        "num_points_filtered": "sum"
    }).sort_values("flight_id", ascending=False)
    
    for icao24, row in by_icao.iterrows():
        n_number = aircraft_master.get(icao24, "???")
        print(f"{n_number:<12} {int(row['flight_id']):<10} {int(row['num_points_filtered']):>14,}")
    
    # Check for missing helicopters
    tracked_icao = set(by_icao.index)
    expected_icao = set(aircraft_master.keys())
    missing_icao = expected_icao - tracked_icao
    
    if missing_icao:
        print(f"\n⚠️  Missing helicopters ({len(missing_icao)}):")
        for icao24 in sorted(missing_icao):
            print(f"   - {aircraft_master[icao24]} ({icao24})")
    
    # Daily activity
    flights_df["date"] = pd.to_datetime(flights_df["first_seen"]).dt.date
    daily = flights_df.groupby("date").agg({
        "flight_id": "count",
        "icao24": "nunique"
    }).rename(columns={"flight_id": "flights", "icao24": "helicopters"})
    
    print(f"\nDaily statistics:")
    print(f"  Avg flights/day: {daily['flights'].mean():.1f}")
    print(f"  Max flights/day: {daily['flights'].max()} on {daily['flights'].idxmax()}")
    print(f"  Min flights/day: {daily['flights'].min()} on {daily['flights'].idxmin()}")
    print(f"  Avg helicopters/day: {daily['helicopters'].mean():.1f}")


def check_anomalies(year: int, month: int):
    """Check for anomalous flights."""
    print(f"\n{'='*60}")
    print(f"ANOMALY CHECK: {year}-{month:02d}")
    print(f"{'='*60}")
    
    month_dir = FLIGHTS_DIR / str(year) / f"{month:02d}"
    
    if not month_dir.exists():
        print(f"❌ No data found for {year}-{month:02d}")
        return
    
    flight_files = sorted(month_dir.glob("flights_*.parquet"))
    dfs = [pd.read_parquet(f) for f in flight_files]
    flights_df = pd.concat(dfs, ignore_index=True)
    
    # Speed anomalies
    high_speed = flights_df[flights_df["max_speed"] > 150]
    if len(high_speed) > 0:
        print(f"\n⚠️  High speed flights (>150 kts): {len(high_speed)}")
        for _, row in high_speed.head(5).iterrows():
            print(f"   {row['n_number']}: {row['max_speed']:.0f} kts on {row['first_seen']}")
    else:
        print(f"\n✓ No high speed anomalies")
    
    # Altitude anomalies
    high_alt = flights_df[flights_df["max_alt"] > 10000]
    if len(high_alt) > 0:
        print(f"\n⚠️  High altitude flights (>10,000 ft): {len(high_alt)}")
        for _, row in high_alt.head(5).iterrows():
            print(f"   {row['n_number']}: {row['max_alt']:.0f} ft on {row['first_seen']}")
    else:
        print(f"\n✓ No high altitude anomalies")
    
    # Very short flights
    short = flights_df[flights_df["duration_s"] < 300]  # < 5 minutes
    if len(short) > 0:
        print(f"\n⚠️  Very short flights (<5 min): {len(short)}")
        for _, row in short.head(5).iterrows():
            print(f"   {row['n_number']}: {row['duration_s']:.0f}s on {row['first_seen']}")
    
    # Very long flights
    long = flights_df[flights_df["duration_s"] > 14400]  # > 4 hours
    if len(long) > 0:
        print(f"\n⚠️  Very long flights (>4 hours): {len(long)}")
        for _, row in long.head(5).iterrows():
            print(f"   {row['n_number']}: {row['duration_s']/3600:.1f}h on {row['first_seen']}")
    
    # Few points
    sparse = flights_df[flights_df["num_points_filtered"] < 20]
    if len(sparse) > 0:
        print(f"\n⚠️  Sparse flights (<20 points): {len(sparse)}")
    
    # Check filtering rate
    flights_df["filter_rate"] = 1 - (flights_df["num_points_filtered"] / flights_df["num_points"])
    high_filter = flights_df[flights_df["filter_rate"] > 0.1]  # >10% filtered
    if len(high_filter) > 0:
        print(f"\n⚠️  High point filtering (>10%): {len(high_filter)}")
        print(f"   Avg filter rate: {high_filter['filter_rate'].mean()*100:.1f}%")


def print_summary():
    """Print overall summary of all normalized data."""
    print(f"\n{'='*60}")
    print("NORMALIZED DATA SUMMARY")
    print(f"{'='*60}")
    
    # Find all flight files
    flight_files = sorted(FLIGHTS_DIR.rglob("flights_*.parquet"))
    
    if not flight_files:
        print("❌ No normalized data found")
        return
    
    print(f"✓ Found {len(flight_files)} flight files")
    
    # Load all
    dfs = []
    for file in flight_files:
        df = pd.read_parquet(file)
        dfs.append(df)
    
    flights_df = pd.concat(dfs, ignore_index=True)
    
    # Get aircraft master
    aircraft_master = load_aircraft_master()
    
    # Overall stats
    print(f"\nTotal flights: {len(flights_df):,}")
    print(f"Total points: {flights_df['num_points_filtered'].sum():,}")
    print(f"Date range: {flights_df['first_seen'].min()} to {flights_df['last_seen'].max()}")
    print(f"Helicopters tracked: {flights_df['icao24'].nunique()} / {len(aircraft_master)}")
    
    # Duration stats
    print(f"\nFlight durations:")
    print(f"  Mean: {flights_df['duration_s'].mean()/60:.1f} minutes")
    print(f"  Median: {flights_df['duration_s'].median()/60:.1f} minutes")
    print(f"  Total: {flights_df['duration_s'].sum()/3600:.1f} hours")
    
    # Distance stats
    print(f"\nDistance traveled:")
    print(f"  Mean: {flights_df['distance_km'].mean():.1f} km")
    print(f"  Median: {flights_df['distance_km'].median():.1f} km")
    print(f"  Total: {flights_df['distance_km'].sum():,.0f} km")
    
    # Altitude stats
    print(f"\nAltitude (feet):")
    print(f"  Mean median: {flights_df['median_alt'].mean():.0f} ft")
    print(f"  Max observed: {flights_df['max_alt'].max():.0f} ft")
    print(f"  Min observed: {flights_df['min_alt'].min():.0f} ft")
    
    # Speed stats
    print(f"\nSpeed (knots):")
    print(f"  Mean median: {flights_df['median_speed'].mean():.0f} kts")
    print(f"  Max observed: {flights_df['max_speed'].max():.0f} kts")
    
    # By helicopter
    print(f"\n{'Helicopter':<12} {'Flights':<10} {'Hours':<10} {'Distance (km)':<15}")
    print("-" * 50)
    
    by_icao = flights_df.groupby("icao24").agg({
        "flight_id": "count",
        "duration_s": "sum",
        "distance_km": "sum"
    }).sort_values("flight_id", ascending=False)
    
    for icao24, row in by_icao.iterrows():
        n_number = aircraft_master.get(icao24, "???")
        hours = row["duration_s"] / 3600
        print(f"{n_number:<12} {int(row['flight_id']):<10} {hours:<10.1f} {row['distance_km']:>14,.0f}")
    
    # Monthly breakdown
    flights_df["month"] = pd.to_datetime(flights_df["first_seen"]).dt.to_period("M")
    monthly = flights_df.groupby("month").agg({
        "flight_id": "count",
        "duration_s": "sum"
    })
    
    print(f"\n{'Month':<12} {'Flights':<10} {'Hours':<10}")
    print("-" * 35)
    
    for month, row in monthly.iterrows():
        hours = row["duration_s"] / 3600
        print(f"{str(month):<12} {int(row['flight_id']):<10} {hours:<10.1f}")


def main():
    parser = argparse.ArgumentParser(description="QA checks for normalized flight data")
    parser.add_argument("--date", help="Check specific date (YYYY-MM-DD)")
    parser.add_argument("--month", help="Check specific month (YYYY-MM)")
    parser.add_argument("--summary", action="store_true", help="Print overall summary")
    parser.add_argument("--completeness", action="store_true", help="Check completeness")
    parser.add_argument("--anomalies", action="store_true", help="Check anomalies")

    args = parser.parse_args()

    if args.date:
        check_date(args.date)

    elif args.summary:
        print_summary()

    elif args.month:
        year, month = map(int, args.month.split("-"))

        if args.anomalies or (not args.completeness and not args.anomalies):
            check_completeness(year, month)

        if args.completeness or (not args.completeness and not args.anomalies):
            check_anomalies(year, month)

    else:
        parser.print_help()


if __name__ == "__main__":
    main()

