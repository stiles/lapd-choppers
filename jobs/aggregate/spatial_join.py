#!/usr/bin/env python3
"""
Spatial join helicopter track points to H3 hexagons and LAPD divisions.

Assigns each helicopter position to:
- H3 hexagon (resolution 7 or 8)
- LAPD division

Then creates aggregated statistics per hex/division.

Usage:
    python jobs/aggregate/spatial_join.py --month 2025-09 --resolution 7
    python jobs/aggregate/spatial_join.py --date 2025-09-15 --divisions
    python jobs/aggregate/spatial_join.py --month 2025-09 --resolution 8 --divisions
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

import geopandas as gpd
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from shapely.geometry import Point


# Directories
PROJECT_ROOT = Path(__file__).resolve().parents[2]
POINTS_DIR = PROJECT_ROOT / "data" / "processed" / "points"
REFERENCE_DIR = PROJECT_ROOT / "data" / "reference"
AGGREGATES_DIR = PROJECT_ROOT / "data" / "aggregates"

# Create output directories
(AGGREGATES_DIR / "h3").mkdir(parents=True, exist_ok=True)
(AGGREGATES_DIR / "divisions").mkdir(parents=True, exist_ok=True)


def load_points_for_month(year: int, month: int) -> gpd.GeoDataFrame:
    """
    Load all points for a given month and convert to GeoDataFrame.
    
    Args:
        year: Year
        month: Month (1-12)
    
    Returns:
        GeoDataFrame with point geometries
    """
    print(f"Loading points for {year}-{month:02d}...")
    
    points_dir = POINTS_DIR / str(year) / f"{month:02d}"
    
    if not points_dir.exists():
        raise ValueError(f"No data found for {year}-{month:02d}")
    
    # Load all parquet files for the month
    files = sorted(points_dir.glob("points_*.parquet"))
    
    if not files:
        raise ValueError(f"No point files found in {points_dir}")
    
    print(f"  Found {len(files)} point files")
    
    # Load and concatenate
    dfs = []
    for file in files:
        df = pd.read_parquet(file)
        dfs.append(df)
    
    points_df = pd.concat(dfs, ignore_index=True)
    
    print(f"  Loaded {len(points_df):,} points")
    
    # Convert to GeoDataFrame
    print("  Converting to GeoDataFrame...")
    points_gdf = gpd.GeoDataFrame(
        points_df,
        geometry=gpd.points_from_xy(points_df.lon, points_df.lat),
        crs="EPSG:4326"
    )
    
    # Ensure timestamp is datetime
    points_gdf["timestamp"] = pd.to_datetime(points_gdf["timestamp"])
    
    return points_gdf


def load_h3_grid(resolution: int, city_only: bool = True) -> gpd.GeoDataFrame:
    """
    Load H3 hexagon grid.
    
    Args:
        resolution: H3 resolution (7 or 8)
        city_only: If True, use City boundary, else County
    
    Returns:
        GeoDataFrame with H3 hexagons
    """
    boundary_name = "la_city_boundary" if city_only else "la_county_boundary"
    grid_file = REFERENCE_DIR / f"{boundary_name}_h3_res{resolution}.geojson"
    
    if not grid_file.exists():
        raise ValueError(f"H3 grid not found: {grid_file}")
    
    print(f"Loading H3 grid (res {resolution}, {'city' if city_only else 'county'})...")
    grid_gdf = gpd.read_file(grid_file)
    
    print(f"  Loaded {len(grid_gdf)} hexagons")
    
    return grid_gdf


def load_divisions() -> gpd.GeoDataFrame:
    """
    Load LAPD divisions.
    
    Returns:
        GeoDataFrame with division polygons
    """
    divisions_file = REFERENCE_DIR / "lapd_divisions.geojson"
    
    if not divisions_file.exists():
        raise ValueError(f"Divisions file not found: {divisions_file}")
    
    print("Loading LAPD divisions...")
    divisions_gdf = gpd.read_file(divisions_file)
    
    print(f"  Loaded {len(divisions_gdf)} divisions")
    
    return divisions_gdf


def spatial_join_h3(points_gdf: gpd.GeoDataFrame, h3_grid: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Spatial join points to H3 hexagons.
    
    Args:
        points_gdf: Points GeoDataFrame
        h3_grid: H3 grid GeoDataFrame
    
    Returns:
        Points with H3 cell assignments
    """
    print("\nPerforming spatial join: points → H3...")
    
    # Spatial join (within predicate)
    points_with_h3 = gpd.sjoin(
        points_gdf,
        h3_grid[["h3_id", "geometry"]],
        how="left",
        predicate="within"
    )
    
    # Count how many points were assigned
    assigned = points_with_h3["h3_id"].notna().sum()
    print(f"  ✓ Assigned {assigned:,} / {len(points_with_h3):,} points ({assigned/len(points_with_h3)*100:.1f}%)")
    
    return points_with_h3


def spatial_join_divisions(points_gdf: gpd.GeoDataFrame, divisions_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Spatial join points to LAPD divisions.
    
    Args:
        points_gdf: Points GeoDataFrame
        divisions_gdf: Divisions GeoDataFrame
    
    Returns:
        Points with division assignments
    """
    print("\nPerforming spatial join: points → divisions...")
    
    # Select relevant columns from divisions
    # Use aprec as the division ID (e.g., "01", "02", etc.)
    divisions_subset = divisions_gdf[["aprec", "prec", "geometry"]].copy()
    divisions_subset = divisions_subset.rename(columns={"aprec": "division_id", "prec": "division_name"})
    
    # Spatial join
    points_with_div = gpd.sjoin(
        points_gdf,
        divisions_subset,
        how="left",
        predicate="within"
    )
    
    # Count how many points were assigned
    assigned = points_with_div["division_id"].notna().sum()
    print(f"  ✓ Assigned {assigned:,} / {len(points_with_div):,} points ({assigned/len(points_with_div)*100:.1f}%)")
    
    return points_with_div


def aggregate_h3(points_with_h3: gpd.GeoDataFrame, resolution: int) -> pd.DataFrame:
    """
    Aggregate statistics per H3 hexagon.
    
    Args:
        points_with_h3: Points with H3 assignments
        resolution: H3 resolution
    
    Returns:
        DataFrame with hex-level statistics
    """
    print("\nAggregating by H3 hexagon...")
    
    # Remove unassigned points
    assigned = points_with_h3[points_with_h3["h3_id"].notna()].copy()
    
    # Add time-based features
    assigned["date"] = assigned["timestamp"].dt.date
    assigned["hour"] = assigned["timestamp"].dt.hour
    
    # Time gap for calculating dwell time (in seconds)
    # Sort by flight and timestamp, then calculate time since previous point
    assigned = assigned.sort_values(["flight_id", "timestamp"])
    assigned["time_delta"] = assigned.groupby("flight_id")["timestamp"].diff().dt.total_seconds()
    # Cap at 60 seconds (assume gaps >60s are between separate passes)
    assigned["time_delta"] = assigned["time_delta"].clip(upper=60).fillna(4)  # Default 4s for first point
    
    # Aggregate by hex
    hex_agg = assigned.groupby("h3_id").agg({
        "flight_id": "nunique",          # unique flights
        "icao24": "nunique",             # unique helicopters
        "timestamp": "count",            # total points
        "time_delta": "sum",             # total time overhead (seconds)
        "altitude_ft": "median",         # median altitude
        "groundspeed_kts": "median",     # median speed
        "date": "nunique",               # number of days with activity
    }).reset_index()
    
    hex_agg.columns = [
        "h3_id",
        "unique_flights",
        "unique_helicopters",
        "total_points",
        "time_overhead_s",
        "median_altitude_ft",
        "median_speed_kts",
        "days_with_activity"
    ]
    
    # Add resolution
    hex_agg["h3_resolution"] = resolution
    
    # Time overhead in minutes and hours
    hex_agg["time_overhead_min"] = hex_agg["time_overhead_s"] / 60
    hex_agg["time_overhead_hr"] = hex_agg["time_overhead_s"] / 3600
    
    print(f"  ✓ Aggregated {len(hex_agg)} hexagons")
    print(f"  Total time overhead: {hex_agg['time_overhead_hr'].sum():.1f} hours")
    
    return hex_agg


def aggregate_divisions(points_with_div: gpd.GeoDataFrame) -> pd.DataFrame:
    """
    Aggregate statistics per LAPD division.
    
    Args:
        points_with_div: Points with division assignments
    
    Returns:
        DataFrame with division-level statistics
    """
    print("\nAggregating by LAPD division...")
    
    # Remove unassigned points
    assigned = points_with_div[points_with_div["division_id"].notna()].copy()
    
    # Add time-based features
    assigned["date"] = assigned["timestamp"].dt.date
    assigned["hour"] = assigned["timestamp"].dt.hour
    
    # Time gap for calculating dwell time
    assigned = assigned.sort_values(["flight_id", "timestamp"])
    assigned["time_delta"] = assigned.groupby("flight_id")["timestamp"].diff().dt.total_seconds()
    assigned["time_delta"] = assigned["time_delta"].clip(upper=60).fillna(4)
    
    # Aggregate by division
    div_agg = assigned.groupby(["division_id", "division_name"]).agg({
        "flight_id": "nunique",
        "icao24": "nunique",
        "timestamp": "count",
        "time_delta": "sum",
        "altitude_ft": "median",
        "groundspeed_kts": "median",
        "date": "nunique",
    }).reset_index()
    
    div_agg.columns = [
        "division_id",
        "division_name",
        "unique_flights",
        "unique_helicopters",
        "total_points",
        "time_overhead_s",
        "median_altitude_ft",
        "median_speed_kts",
        "days_with_activity"
    ]
    
    # Time overhead in minutes and hours
    div_agg["time_overhead_min"] = div_agg["time_overhead_s"] / 60
    div_agg["time_overhead_hr"] = div_agg["time_overhead_s"] / 3600
    
    # Sort by time overhead descending
    div_agg = div_agg.sort_values("time_overhead_hr", ascending=False)
    
    print(f"  ✓ Aggregated {len(div_agg)} divisions")
    print(f"  Total time overhead: {div_agg['time_overhead_hr'].sum():.1f} hours")
    
    return div_agg


def main():
    parser = argparse.ArgumentParser(
        description="Spatial join helicopter points to H3 and divisions"
    )
    parser.add_argument(
        "--month",
        help="Process month (YYYY-MM)"
    )
    parser.add_argument(
        "--date",
        help="Process single date (YYYY-MM-DD)"
    )
    parser.add_argument(
        "--resolution",
        "-r",
        type=int,
        choices=[7, 8],
        help="H3 resolution (7=~1 mile, 8=neighborhood)"
    )
    parser.add_argument(
        "--divisions",
        action="store_true",
        help="Also aggregate by LAPD divisions"
    )
    parser.add_argument(
        "--county",
        action="store_true",
        help="Use County boundary instead of City (for H3)"
    )
    
    args = parser.parse_args()
    
    if not args.month and not args.date:
        parser.error("Must specify --month or --date")
    
    if not args.resolution and not args.divisions:
        parser.error("Must specify --resolution and/or --divisions")
    
    # Parse month or date
    if args.month:
        year, month = map(int, args.month.split("-"))
        period_str = args.month
    else:
        # TODO: Implement single date processing
        raise NotImplementedError("Single date processing not yet implemented, use --month")
    
    try:
        # Load points
        points_gdf = load_points_for_month(year, month)
        
        # Process H3 aggregation
        if args.resolution:
            h3_grid = load_h3_grid(args.resolution, city_only=not args.county)
            points_with_h3 = spatial_join_h3(points_gdf, h3_grid)
            hex_agg = aggregate_h3(points_with_h3, args.resolution)
            
            # Save
            output_dir = AGGREGATES_DIR / "h3" / str(year) / f"{month:02d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"h3_res{args.resolution}_{period_str}.parquet"
            
            print(f"\nSaving H3 aggregates to {output_file}...")
            hex_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(hex_agg)} hexagons")
        
        # Process divisions aggregation
        if args.divisions:
            divisions_gdf = load_divisions()
            points_with_div = spatial_join_divisions(points_gdf, divisions_gdf)
            div_agg = aggregate_divisions(points_with_div)
            
            # Save
            output_dir = AGGREGATES_DIR / "divisions" / str(year) / f"{month:02d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"divisions_{period_str}.parquet"
            
            print(f"\nSaving division aggregates to {output_file}...")
            div_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(div_agg)} divisions")
            
            # Print top 10 divisions
            print(f"\nTop 10 divisions by time overhead:")
            print(div_agg[["division_name", "time_overhead_hr", "unique_flights", "days_with_activity"]].head(10).to_string(index=False))
        
        print("\n✓ Spatial join complete!")
    
    except Exception as e:
        print(f"\n✗ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

