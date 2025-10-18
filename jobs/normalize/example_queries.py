#!/usr/bin/env python3
"""
Example queries on normalized flight data.

Demonstrates how to:
- Load and filter parquet files
- Join flights and points tables
- Calculate aggregates
- Use DuckDB for fast SQL queries

Usage:
    python jobs/normalize/example_queries.py
"""

from pathlib import Path
import pandas as pd
import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[2]
POINTS_DIR = PROJECT_ROOT / "data" / "processed" / "points"
FLIGHTS_DIR = PROJECT_ROOT / "data" / "processed" / "flights"


def example_1_load_single_month():
    """Load all flights for a single month."""
    print("\n" + "="*60)
    print("EXAMPLE 1: Load September 2025 flights")
    print("="*60)
    
    # Load all September flight files
    sept_files = list(FLIGHTS_DIR.glob("2025/09/*.parquet"))
    df = pd.concat([pd.read_parquet(f) for f in sept_files])
    
    print(f"Total flights: {len(df)}")
    print(f"Total flight time: {df['duration_s'].sum()/3600:.1f} hours")
    print(f"Total distance: {df['distance_km'].sum():,.0f} km")
    print(f"\nTop 5 helicopters:")
    print(df.groupby('n_number')['flight_id'].count().sort_values(ascending=False).head())


def example_2_filter_long_flights():
    """Find all flights longer than 2 hours."""
    print("\n" + "="*60)
    print("EXAMPLE 2: Flights longer than 2 hours")
    print("="*60)
    
    # Use DuckDB to query parquet files directly (very fast!)
    con = duckdb.connect()
    
    query = """
    SELECT 
        n_number,
        first_seen,
        duration_s / 3600.0 as duration_hours,
        distance_km,
        median_alt
    FROM read_parquet('data/processed/flights/2025/*/*.parquet')
    WHERE duration_s > 7200
    ORDER BY duration_s DESC
    LIMIT 10
    """
    
    result = con.execute(query).df()
    print(result.to_string())


def example_3_daily_activity():
    """Aggregate flights by day."""
    print("\n" + "="*60)
    print("EXAMPLE 3: Daily flight activity (September)")
    print("="*60)
    
    con = duckdb.connect()
    
    query = """
    SELECT 
        DATE_TRUNC('day', first_seen) as date,
        COUNT(*) as num_flights,
        COUNT(DISTINCT icao24) as num_helicopters,
        SUM(duration_s) / 3600.0 as total_hours,
        SUM(distance_km) as total_distance_km
    FROM read_parquet('data/processed/flights/2025/09/*.parquet')
    GROUP BY date
    ORDER BY date
    """
    
    result = con.execute(query).df()
    print(result.to_string())


def example_4_helicopter_stats():
    """Stats by helicopter (all time)."""
    print("\n" + "="*60)
    print("EXAMPLE 4: Per-helicopter statistics (all time)")
    print("="*60)
    
    con = duckdb.connect()
    
    query = """
    SELECT 
        n_number,
        COUNT(*) as flights,
        SUM(duration_s) / 3600.0 as total_hours,
        AVG(duration_s) / 60.0 as avg_duration_min,
        SUM(distance_km) as total_distance_km,
        AVG(median_speed) as avg_speed_kts,
        AVG(median_alt) as avg_altitude_ft
    FROM read_parquet('data/processed/flights/2025/*/*.parquet')
    GROUP BY n_number
    ORDER BY flights DESC
    """
    
    result = con.execute(query).df()
    print(result.to_string())


def example_5_nighttime_flights():
    """Find flights during nighttime hours (10pm - 6am local)."""
    print("\n" + "="*60)
    print("EXAMPLE 5: Nighttime flights (10pm - 6am Pacific)")
    print("="*60)
    
    con = duckdb.connect()
    
    # Convert UTC to Pacific and filter by hour
    query = """
    SELECT 
        n_number,
        first_seen AT TIME ZONE 'America/Los_Angeles' as first_seen_pst,
        duration_s / 60.0 as duration_min,
        distance_km
    FROM read_parquet('data/processed/flights/2025/*/*.parquet')
    WHERE 
        EXTRACT(hour FROM (first_seen AT TIME ZONE 'America/Los_Angeles')) >= 22
        OR EXTRACT(hour FROM (first_seen AT TIME ZONE 'America/Los_Angeles')) < 6
    ORDER BY first_seen DESC
    LIMIT 20
    """
    
    result = con.execute(query).df()
    print(result.to_string())
    print(f"\nTotal nighttime flights: {len(result)}")


def example_6_join_points_flights():
    """Join points and flights to get detailed track data."""
    print("\n" + "="*60)
    print("EXAMPLE 6: Sample track data with flight metadata")
    print("="*60)
    
    con = duckdb.connect()
    
    # Get a single flight's complete track with metadata
    query = """
    SELECT 
        f.n_number,
        f.first_seen,
        f.duration_s / 60.0 as duration_min,
        f.distance_km,
        p.timestamp,
        p.lat,
        p.lon,
        p.altitude_ft,
        p.groundspeed_kts
    FROM read_parquet('data/processed/flights/2025/09/flights_2025-09-01.parquet') f
    JOIN read_parquet('data/processed/points/2025/09/points_2025-09-01.parquet') p
        ON f.flight_id = p.flight_id
    ORDER BY p.timestamp
    LIMIT 100
    """
    
    result = con.execute(query).df()
    print(result.head(10).to_string())
    print(f"\n... (showing 10 of {len(result)} track points)")


def example_7_spatial_bounding_box():
    """Find flights within a geographic bounding box (e.g., Downtown LA)."""
    print("\n" + "="*60)
    print("EXAMPLE 7: Flights in Downtown LA area")
    print("="*60)
    
    con = duckdb.connect()
    
    # Downtown LA approximate bounds
    lat_min, lat_max = 34.02, 34.08
    lon_min, lon_max = -118.30, -118.23
    
    query = f"""
    SELECT 
        n_number,
        first_seen,
        duration_s / 60.0 as duration_min,
        min_lat,
        max_lat,
        min_lon,
        max_lon,
        median_alt
    FROM read_parquet('data/processed/flights/2025/*/*.parquet')
    WHERE 
        min_lat <= {lat_max} AND max_lat >= {lat_min}
        AND min_lon <= {lon_max} AND max_lon >= {lon_min}
    ORDER BY first_seen DESC
    LIMIT 20
    """
    
    result = con.execute(query).df()
    print(result.to_string())
    print(f"\nFlights intersecting Downtown LA: {len(result)}")


def main():
    """Run all examples."""
    examples = [
        example_1_load_single_month,
        example_2_filter_long_flights,
        example_3_daily_activity,
        example_4_helicopter_stats,
        example_5_nighttime_flights,
        example_6_join_points_flights,
        example_7_spatial_bounding_box,
    ]
    
    for i, example in enumerate(examples, 1):
        try:
            example()
        except Exception as e:
            print(f"\nExample {i} failed: {e}")
    
    print("\n" + "="*60)
    print("Examples complete!")
    print("="*60)


if __name__ == "__main__":
    main()

