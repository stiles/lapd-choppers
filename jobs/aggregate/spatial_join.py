#!/usr/bin/env python3
"""
Spatial join helicopter track points to H3 hexagons and LAPD divisions.

Assigns each helicopter position to:
- H3 hexagon (resolution 7 or 8)
- LAPD division
- LAPD reporting district

Then creates aggregated statistics per geographic unit.

By default, filters out all points in LAPD Reporting District 119, which contains
the Air Support Division heliport (555 Ramirez St). This district is primarily
industrial/warehouse area and activity is dominated by heliport operations.

Usage:
    # Monthly aggregates
    python jobs/aggregate/spatial_join.py --month 2025-09 --resolution 7 --divisions
    python jobs/aggregate/spatial_join.py --month 2025-09 --resolution 7 --divisions --geojson
    
    # Year-level aggregates (all months combined)
    python jobs/aggregate/spatial_join.py --year 2025 --resolution 7 --divisions --reporting-districts
    python jobs/aggregate/spatial_join.py --year 2025 --resolution 7 --divisions --geojson
    
    # Include heliport activity (no filter)
    python jobs/aggregate/spatial_join.py --year 2025 --resolution 7 --divisions --no-heliport-filter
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

# LAPD Air Support Division heliport (555 Ramirez St)
# Located in Reporting District 119 (Central Division)
HELIPORT_LAT = 34.0542322
HELIPORT_LON = -118.2307283
HELIPORT_REPORTING_DISTRICT = 119  # Exclude entire district (integer)

# Create output directories
(AGGREGATES_DIR / "h3").mkdir(parents=True, exist_ok=True)
(AGGREGATES_DIR / "divisions").mkdir(parents=True, exist_ok=True)
(AGGREGATES_DIR / "reporting_districts").mkdir(parents=True, exist_ok=True)
(AGGREGATES_DIR / "neighborhoods").mkdir(parents=True, exist_ok=True)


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


def load_points_for_year(year: int) -> gpd.GeoDataFrame:
    """
    Load all points for a given year (all months) and convert to GeoDataFrame.
    
    Args:
        year: Year
    
    Returns:
        GeoDataFrame with point geometries
    """
    print(f"Loading points for {year} (all months)...")
    
    year_dir = POINTS_DIR / str(year)
    
    if not year_dir.exists():
        raise ValueError(f"No data found for {year}")
    
    # Find all month directories
    month_dirs = sorted([d for d in year_dir.iterdir() if d.is_dir()])
    
    if not month_dirs:
        raise ValueError(f"No month directories found in {year_dir}")
    
    print(f"  Found {len(month_dirs)} months")
    
    # Load all parquet files across all months
    all_dfs = []
    total_files = 0
    
    for month_dir in month_dirs:
        files = sorted(month_dir.glob("points_*.parquet"))
        total_files += len(files)
        
        for file in files:
            df = pd.read_parquet(file)
            all_dfs.append(df)
    
    print(f"  Found {total_files} point files across {len(month_dirs)} months")
    
    # Concatenate all data
    points_df = pd.concat(all_dfs, ignore_index=True)
    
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


def filter_heliport_district(points_gdf: gpd.GeoDataFrame, exclude: bool = True) -> gpd.GeoDataFrame:
    """
    Filter out points in LAPD Reporting District 119 (heliport district).
    
    District 119 contains the Air Support Division heliport and is primarily
    industrial/warehouse area. Activity here is dominated by heliport operations
    (takeoffs, landings, maintenance, loitering) rather than patrol activity.
    
    Conservative approach: Exclude entire district rather than just a radius.
    
    Args:
        points_gdf: Points GeoDataFrame
        exclude: If True, exclude district 119 points. If False, return all points.
    
    Returns:
        Filtered GeoDataFrame
    """
    if not exclude:
        return points_gdf
    
    print(f"\nFiltering heliport district (RD {HELIPORT_REPORTING_DISTRICT})...")
    original_count = len(points_gdf)
    
    # Load reporting districts
    districts_file = REFERENCE_DIR / "lapd_reporting_districts.geojson"
    if not districts_file.exists():
        print(f"  ⚠ Warning: Reporting districts file not found, skipping heliport filter")
        return points_gdf
    
    districts_gdf = gpd.read_file(districts_file)
    
    # Get district 119 geometry
    district_119 = districts_gdf[districts_gdf["repdist"] == HELIPORT_REPORTING_DISTRICT]
    
    if len(district_119) == 0:
        print(f"  ⚠ Warning: District {HELIPORT_REPORTING_DISTRICT} not found, skipping filter")
        return points_gdf
    
    # Spatial join to find points in district 119
    points_with_rd = gpd.sjoin(
        points_gdf,
        district_119[["repdist", "geometry"]],
        how="left",
        predicate="within"
    )
    
    # Filter out points that are in district 119
    points_filtered = points_gdf[points_with_rd["repdist"].isna()].copy()
    
    excluded_count = original_count - len(points_filtered)
    print(f"  ✓ Excluded {excluded_count:,} points in RD {HELIPORT_REPORTING_DISTRICT} ({excluded_count/original_count*100:.2f}%)")
    print(f"  Remaining: {len(points_filtered):,} points")
    
    return points_filtered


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

def load_reporting_districts() -> gpd.GeoDataFrame:
    """
    Load LAPD reporting districts.
    
    Returns:
        GeoDataFrame with reporting district polygons
    """
    reporting_districts_file = REFERENCE_DIR / "lapd_reporting_districts.geojson"
    
    if not reporting_districts_file.exists():
        raise ValueError(f"Reporting districts file not found: {reporting_districts_file}")
    
    print("Loading LAPD reporting districts...")
    reporting_districts_gdf = gpd.read_file(reporting_districts_file)
    
    print(f"  Loaded {len(reporting_districts_gdf)} reporting districts")
    
    return reporting_districts_gdf


def load_neighborhoods() -> gpd.GeoDataFrame:
    """
    Load LA City neighborhoods.
    
    Returns:
        GeoDataFrame with neighborhood polygons
    """
    neighborhoods_file = REFERENCE_DIR / "la_city_neighborhoods.geojson"
    
    if not neighborhoods_file.exists():
        raise ValueError(f"Neighborhoods file not found: {neighborhoods_file}")
    
    print("Loading LA City neighborhoods...")
    neighborhoods_gdf = gpd.read_file(neighborhoods_file)
    
    print(f"  Loaded {len(neighborhoods_gdf)} neighborhoods")
    
    return neighborhoods_gdf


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
    
    # Select relevant columns from divisions (include area_sqmi if available)
    # Use aprec as the division ID (e.g., "01", "02", etc.)
    columns_to_keep = ["aprec", "prec", "geometry"]
    if "area_sqmi" in divisions_gdf.columns:
        columns_to_keep.append("area_sqmi")
    
    divisions_subset = divisions_gdf[columns_to_keep].copy()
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


def spatial_join_reporting_districts(points_gdf: gpd.GeoDataFrame, districts_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Spatial join points to LAPD reporting districts.
    
    Args:
        points_gdf: Points GeoDataFrame
        districts_gdf: Reporting districts GeoDataFrame
    
    Returns:
        Points with reporting district assignments
    """
    print("\nPerforming spatial join: points → reporting districts...")
    
    # Select relevant columns from reporting districts (include area_sqmi if available)
    # Use repdist as the district ID
    columns_to_keep = ["repdist", "aprec", "prec", "geometry"]
    if "area_sqmi" in districts_gdf.columns:
        columns_to_keep.append("area_sqmi")
    
    districts_subset = districts_gdf[columns_to_keep].copy()
    districts_subset = districts_subset.rename(columns={
        "repdist": "rd_id",
        "aprec": "rd_division_id", 
        "prec": "rd_division_name"
    })
    
    # Spatial join
    points_with_rd = gpd.sjoin(
        points_gdf,
        districts_subset,
        how="left",
        predicate="within"
    )
    
    # Count how many points were assigned
    assigned = points_with_rd["rd_id"].notna().sum()
    print(f"  ✓ Assigned {assigned:,} / {len(points_with_rd):,} points ({assigned/len(points_with_rd)*100:.1f}%)")
    
    return points_with_rd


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
    
    # Aggregate by division (include area_sqmi if available)
    groupby_cols = ["division_id", "division_name"]
    agg_dict = {
        "flight_id": "nunique",
        "icao24": "nunique",
        "timestamp": "count",
        "time_delta": "sum",
        "altitude_ft": "median",
        "groundspeed_kts": "median",
        "date": "nunique",
    }
    
    # Include area if available (take first value since it's constant per division)
    if "area_sqmi" in assigned.columns:
        agg_dict["area_sqmi"] = "first"
    
    div_agg = assigned.groupby(groupby_cols).agg(agg_dict).reset_index()
    
    # Rename columns
    col_names = [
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
    if "area_sqmi" in assigned.columns:
        col_names.append("area_sqmi")
    
    div_agg.columns = col_names
    
    # Time overhead in minutes and hours
    div_agg["time_overhead_min"] = div_agg["time_overhead_s"] / 60
    div_agg["time_overhead_hr"] = div_agg["time_overhead_s"] / 3600
    
    # Calculate normalized metrics if area is available
    if "area_sqmi" in div_agg.columns:
        div_agg["time_overhead_hr_per_sqmi"] = div_agg["time_overhead_hr"] / div_agg["area_sqmi"]
        div_agg["flights_per_sqmi"] = div_agg["unique_flights"] / div_agg["area_sqmi"]
        print(f"  ✓ Calculated normalized metrics (per square mile)")
    
    # Sort by time overhead descending
    div_agg = div_agg.sort_values("time_overhead_hr_per_sqmi", ascending=False)
    
    print(f"  ✓ Aggregated {len(div_agg)} divisions")
    print(f"  Total time overhead: {div_agg['time_overhead_hr'].sum():.1f} hours")
    
    return div_agg


def aggregate_reporting_districts(points_with_rd: gpd.GeoDataFrame) -> pd.DataFrame:
    """
    Aggregate statistics per LAPD reporting district.
    
    Args:
        points_with_rd: Points with reporting district assignments
    
    Returns:
        DataFrame with reporting district-level statistics
    """
    print("\nAggregating by LAPD reporting district...")
    
    # Remove unassigned points
    assigned = points_with_rd[points_with_rd["rd_id"].notna()].copy()
    
    # Add time-based features
    assigned["date"] = assigned["timestamp"].dt.date
    assigned["hour"] = assigned["timestamp"].dt.hour
    
    # Time gap for calculating dwell time
    assigned = assigned.sort_values(["flight_id", "timestamp"])
    assigned["time_delta"] = assigned.groupby("flight_id")["timestamp"].diff().dt.total_seconds()
    assigned["time_delta"] = assigned["time_delta"].clip(upper=60).fillna(4)
    
    # Aggregate by reporting district (include area_sqmi if available)
    agg_dict = {
        "flight_id": "nunique",
        "icao24": "nunique",
        "timestamp": "count",
        "time_delta": "sum",
        "altitude_ft": "median",
        "groundspeed_kts": "median",
        "date": "nunique",
    }
    
    # Include area if available
    if "area_sqmi" in assigned.columns:
        agg_dict["area_sqmi"] = "first"
    
    rd_agg = assigned.groupby(["rd_id", "rd_division_id", "rd_division_name"]).agg(agg_dict).reset_index()
    
    # Rename columns
    col_names = [
        "rd_id",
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
    if "area_sqmi" in assigned.columns:
        col_names.append("area_sqmi")
    
    rd_agg.columns = col_names
    
    # Time overhead in minutes and hours
    rd_agg["time_overhead_min"] = rd_agg["time_overhead_s"] / 60
    rd_agg["time_overhead_hr"] = rd_agg["time_overhead_s"] / 3600
    
    # Calculate normalized metrics if area is available
    if "area_sqmi" in rd_agg.columns:
        rd_agg["time_overhead_hr_per_sqmi"] = rd_agg["time_overhead_hr"] / rd_agg["area_sqmi"]
        rd_agg["flights_per_sqmi"] = rd_agg["unique_flights"] / rd_agg["area_sqmi"]
        print(f"  ✓ Calculated normalized metrics (per square mile)")
    
    # Sort by time overhead descending
    rd_agg = rd_agg.sort_values("time_overhead_hr_per_sqmi", ascending=False)
    
    print(f"  ✓ Aggregated {len(rd_agg)} reporting districts")
    print(f"  Total time overhead: {rd_agg['time_overhead_hr'].sum():.1f} hours")
    
    return rd_agg


def spatial_join_neighborhoods(points_gdf: gpd.GeoDataFrame, neighborhoods_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Spatial join points to LA City neighborhoods.
    
    Args:
        points_gdf: Points GeoDataFrame
        neighborhoods_gdf: Neighborhoods GeoDataFrame
    
    Returns:
        Points with neighborhood assignments
    """
    print("\nPerforming spatial join: points → neighborhoods...")
    
    # Select relevant columns from neighborhoods (include area_sqmi if available)
    columns_to_keep = ["name", "geometry"]
    if "area_sqmi" in neighborhoods_gdf.columns:
        columns_to_keep.append("area_sqmi")
    
    neighborhoods_subset = neighborhoods_gdf[columns_to_keep].copy()
    
    # Spatial join
    points_with_hood = gpd.sjoin(
        points_gdf,
        neighborhoods_subset,
        how="left",
        predicate="within"
    )
    
    # Count how many points were assigned
    assigned = points_with_hood["name"].notna().sum()
    print(f"  ✓ Assigned {assigned:,} / {len(points_with_hood):,} points ({assigned/len(points_with_hood)*100:.1f}%)")
    
    return points_with_hood


def aggregate_neighborhoods(points_with_hood: gpd.GeoDataFrame) -> pd.DataFrame:
    """
    Aggregate statistics per LA City neighborhood.
    
    Args:
        points_with_hood: Points with neighborhood assignments
    
    Returns:
        DataFrame with neighborhood-level statistics
    """
    print("\nAggregating by LA City neighborhood...")
    
    # Remove unassigned points
    assigned = points_with_hood[points_with_hood["name"].notna()].copy()
    
    # Add time-based features
    assigned["date"] = assigned["timestamp"].dt.date
    assigned["hour"] = assigned["timestamp"].dt.hour
    
    # Time gap for calculating dwell time
    assigned = assigned.sort_values(["flight_id", "timestamp"])
    assigned["time_delta"] = assigned.groupby("flight_id")["timestamp"].diff().dt.total_seconds()
    assigned["time_delta"] = assigned["time_delta"].clip(upper=60).fillna(4)
    
    # Aggregate by neighborhood (include area_sqmi if available)
    agg_dict = {
        "flight_id": "nunique",
        "icao24": "nunique",
        "timestamp": "count",
        "time_delta": "sum",
        "altitude_ft": "median",
        "groundspeed_kts": "median",
        "date": "nunique",
    }
    
    # Include area if available
    if "area_sqmi" in assigned.columns:
        agg_dict["area_sqmi"] = "first"
    
    hood_agg = assigned.groupby("name").agg(agg_dict).reset_index()
    
    # Rename columns
    col_names = [
        "neighborhood",
        "unique_flights",
        "unique_helicopters",
        "total_points",
        "time_overhead_s",
        "median_altitude_ft",
        "median_speed_kts",
        "days_with_activity"
    ]
    if "area_sqmi" in assigned.columns:
        col_names.append("area_sqmi")
    
    hood_agg.columns = col_names
    
    # Time overhead in minutes and hours
    hood_agg["time_overhead_min"] = hood_agg["time_overhead_s"] / 60
    hood_agg["time_overhead_hr"] = hood_agg["time_overhead_s"] / 3600
    
    # Calculate normalized metrics if area is available
    if "area_sqmi" in hood_agg.columns:
        hood_agg["time_overhead_hr_per_sqmi"] = hood_agg["time_overhead_hr"] / hood_agg["area_sqmi"]
        hood_agg["flights_per_sqmi"] = hood_agg["unique_flights"] / hood_agg["area_sqmi"]
        print(f"  ✓ Calculated normalized metrics (per square mile)")
    
    # Sort by time overhead descending
    hood_agg = hood_agg.sort_values("time_overhead_hr_per_sqmi", ascending=False)
    
    print(f"  ✓ Aggregated {len(hood_agg)} neighborhoods")
    print(f"  Total time overhead: {hood_agg['time_overhead_hr'].sum():.1f} hours")
    
    return hood_agg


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
        "--year",
        help="Process entire year (YYYY)"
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
        "--reporting-districts",
        action="store_true",
        help="Also aggregate by LAPD reporting districts"
    )
    parser.add_argument(
        "--neighborhoods",
        action="store_true",
        help="Also aggregate by LA City neighborhoods"
    )
    parser.add_argument(
        "--county",
        action="store_true",
        help="Use County boundary instead of City (for H3)"
    )
    parser.add_argument(
        "--geojson",
        action="store_true",
        help="Also export aggregates as GeoJSON (for QGIS/mapping)"
    )
    parser.add_argument(
        "--no-heliport-filter",
        action="store_true",
        help="Include Reporting District 119 (heliport district) - default: exclude entire district"
    )
    
    args = parser.parse_args()
    
    if not args.month and not args.date and not args.year:
        parser.error("Must specify --month, --date, or --year")
    
    if args.month and args.year:
        parser.error("Cannot specify both --month and --year")
    
    if not args.resolution and not args.divisions and not args.reporting_districts and not args.neighborhoods:
        parser.error("Must specify --resolution, --divisions, --reporting-districts, and/or --neighborhoods")
    
    # Parse time period
    if args.year:
        year = int(args.year)
        month = None
        period_str = args.year
        is_year = True
    elif args.month:
        year, month = map(int, args.month.split("-"))
        period_str = args.month
        is_year = False
    else:
        # TODO: Implement single date processing
        raise NotImplementedError("Single date processing not yet implemented, use --month or --year")
    
    try:
        # Load points
        if is_year:
            points_gdf = load_points_for_year(year)
        else:
            points_gdf = load_points_for_month(year, month)
        
        # Filter out heliport district (unless disabled)
        points_gdf = filter_heliport_district(points_gdf, exclude=not args.no_heliport_filter)
        
        # Process H3 aggregation
        if args.resolution:
            h3_grid = load_h3_grid(args.resolution, city_only=not args.county)
            points_with_h3 = spatial_join_h3(points_gdf, h3_grid)
            hex_agg = aggregate_h3(points_with_h3, args.resolution)
            
            # Save Parquet (always)
            if is_year:
                output_dir = AGGREGATES_DIR / "h3" / str(year)
            else:
                output_dir = AGGREGATES_DIR / "h3" / str(year) / f"{month:02d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"h3_res{args.resolution}_{period_str}.parquet"
            
            print(f"\nSaving H3 aggregates to {output_file}...")
            hex_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(hex_agg)} hexagons (Parquet)")
            
            # Also save GeoJSON if requested
            if args.geojson:
                # Merge with geometries
                h3_with_geom = h3_grid[["h3_id", "geometry"]].merge(hex_agg, on="h3_id", how="right")
                h3_gdf = gpd.GeoDataFrame(h3_with_geom, geometry="geometry", crs="EPSG:4326")
                
                geojson_file = output_dir / f"h3_res{args.resolution}_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                h3_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(h3_gdf)} hexagons (GeoJSON)")
        
        # Process divisions aggregation
        if args.divisions:
            divisions_gdf = load_divisions()
            points_with_div = spatial_join_divisions(points_gdf, divisions_gdf)
            div_agg = aggregate_divisions(points_with_div)
            
            # Save Parquet (always)
            if is_year:
                output_dir = AGGREGATES_DIR / "divisions" / str(year)
            else:
                output_dir = AGGREGATES_DIR / "divisions" / str(year) / f"{month:02d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"divisions_{period_str}.parquet"
            
            print(f"\nSaving division aggregates to {output_file}...")
            div_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(div_agg)} divisions (Parquet)")
            
            # Also save GeoJSON if requested
            if args.geojson:
                # Merge with geometries (use aprec and prec to join)
                divisions_subset = divisions_gdf[["aprec", "prec", "geometry"]].rename(
                    columns={"aprec": "division_id", "prec": "division_name"}
                )
                div_with_geom = divisions_subset.merge(div_agg, on=["division_id", "division_name"], how="right")
                div_gdf = gpd.GeoDataFrame(div_with_geom, geometry="geometry", crs="EPSG:4326")
                
                geojson_file = output_dir / f"divisions_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                div_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(div_gdf)} divisions (GeoJSON)")
            
            # Print top 10 divisions
            print(f"\nTop 10 divisions by time overhead:")
            print(div_agg[["division_name", "time_overhead_hr", "unique_flights", "days_with_activity"]].head(10).to_string(index=False))
        
        # Process reporting districts aggregation
        if args.reporting_districts:
            districts_gdf = load_reporting_districts()
            points_with_rd = spatial_join_reporting_districts(points_gdf, districts_gdf)
            rd_agg = aggregate_reporting_districts(points_with_rd)
            
            # Save Parquet (always)
            if is_year:
                output_dir = AGGREGATES_DIR / "reporting_districts" / str(year)
            else:
                output_dir = AGGREGATES_DIR / "reporting_districts" / str(year) / f"{month:02d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"reporting_districts_{period_str}.parquet"
            
            print(f"\nSaving reporting district aggregates to {output_file}...")
            rd_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(rd_agg)} reporting districts (Parquet)")
            
            # Also save GeoJSON if requested
            if args.geojson:
                # Merge with geometries
                districts_subset = districts_gdf[["repdist", "aprec", "prec", "geometry"]].rename(
                    columns={"repdist": "rd_id", "aprec": "rd_division_id", "prec": "rd_division_name"}
                )
                rd_with_geom = districts_subset.merge(
                    rd_agg, 
                    left_on=["rd_id", "rd_division_id", "rd_division_name"],
                    right_on=["rd_id", "division_id", "division_name"],
                    how="right"
                )
                # Drop duplicate columns from merge
                rd_with_geom = rd_with_geom.drop(columns=["rd_division_id", "rd_division_name"], errors="ignore")
                rd_gdf = gpd.GeoDataFrame(rd_with_geom, geometry="geometry", crs="EPSG:4326")
                
                geojson_file = output_dir / f"reporting_districts_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                rd_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(rd_gdf)} reporting districts (GeoJSON)")
            
            # Print top 10 reporting districts
            print(f"\nTop 10 reporting districts by time overhead:")
            print(rd_agg[["rd_id", "division_name", "time_overhead_hr", "unique_flights"]].head(10).to_string(index=False))
        
        # Process neighborhoods aggregation
        if args.neighborhoods:
            neighborhoods_gdf = load_neighborhoods()
            points_with_hood = spatial_join_neighborhoods(points_gdf, neighborhoods_gdf)
            hood_agg = aggregate_neighborhoods(points_with_hood)
            
            # Save Parquet (always)
            if is_year:
                output_dir = AGGREGATES_DIR / "neighborhoods" / str(year)
            else:
                output_dir = AGGREGATES_DIR / "neighborhoods" / str(year) / f"{month:02d}"
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"neighborhoods_{period_str}.parquet"
            
            print(f"\nSaving neighborhood aggregates to {output_file}...")
            hood_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(hood_agg)} neighborhoods (Parquet)")
            
            # Also save GeoJSON if requested
            if args.geojson:
                # Merge with geometries
                neighborhoods_subset = neighborhoods_gdf[["name", "geometry"]].copy()
                if "area_sqmi" in neighborhoods_gdf.columns:
                    neighborhoods_subset["area_sqmi"] = neighborhoods_gdf["area_sqmi"]
                
                hood_with_geom = neighborhoods_subset.merge(
                    hood_agg,
                    left_on="name",
                    right_on="neighborhood",
                    how="right"
                )
                hood_gdf = gpd.GeoDataFrame(hood_with_geom, geometry="geometry", crs="EPSG:4326")
                
                geojson_file = output_dir / f"neighborhoods_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                hood_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(hood_gdf)} neighborhoods (GeoJSON)")
            
            # Print top 10 neighborhoods
            print(f"\nTop 10 neighborhoods by time overhead per square mile:")
            print(hood_agg[["neighborhood", "time_overhead_hr", "unique_flights", "area_sqmi", "time_overhead_hr_per_sqmi", "flights_per_sqmi"]].head(10).to_string(index=False))
        
        print("\n✓ Spatial join complete!")
    
    except Exception as e:
        print(f"\n✗ Error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()

