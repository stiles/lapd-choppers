#!/usr/bin/env python3
"""
Spatial join helicopter track points to H3 hexagons and LAPD geography.

Assigns each helicopter position to:
- H3 hexagon (resolution 7 or 8)
- LAPD division
- LAPD reporting district (agency == "PD" only)
- LA City neighborhood

Then creates aggregated statistics per geographic unit.

By default, filters out all points in LAPD Reporting District 119, which contains
the Air Support Division heliport (555 Ramirez St). This district is primarily
industrial/warehouse area and activity is dominated by heliport operations.

Time overhead method:
- Compute per-flight time_delta on the full track *before* dropping heliport
  points or points outside a layer. Otherwise a flight that leaves and
  re-enters (including via RD 119) is credited up to TIME_DELTA_CAP_S for the gap.
- Cap gaps at 60s: FR24 samples every few seconds; larger gaps are dropouts
  or separate passes, not continuous overhead in the current cell.
- First point of a flight defaults to 4s (~typical sample interval).

Usage:
    python jobs/aggregate/spatial_join.py --month 2025-09 --resolution 7 --divisions
    python jobs/aggregate/spatial_join.py --year 2025 --resolution 7 --divisions --geojson
    python jobs/aggregate/spatial_join.py --date 2025-09-15 --divisions --neighborhoods
"""

import argparse
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd


# Directories
PROJECT_ROOT = Path(__file__).resolve().parents[2]
POINTS_DIR = PROJECT_ROOT / "data" / "processed" / "points"
REFERENCE_DIR = PROJECT_ROOT / "data" / "reference"
AGGREGATES_DIR = PROJECT_ROOT / "data" / "aggregates"

# LAPD Air Support Division heliport (555 Ramirez St)
# Located in Reporting District 119 (Central Division)
HELIPORT_REPORTING_DISTRICT = 119

# Time-overhead defaults (see module docstring)
TIME_DELTA_CAP_S = 60
TIME_DELTA_FIRST_POINT_S = 4

# Create output directories
(AGGREGATES_DIR / "h3").mkdir(parents=True, exist_ok=True)
(AGGREGATES_DIR / "divisions").mkdir(parents=True, exist_ok=True)
(AGGREGATES_DIR / "reporting_districts").mkdir(parents=True, exist_ok=True)
(AGGREGATES_DIR / "neighborhoods").mkdir(parents=True, exist_ok=True)


def load_points_for_month(year: int, month: int) -> gpd.GeoDataFrame:
    """Load all points for a given month and convert to GeoDataFrame."""
    print(f"Loading points for {year}-{month:02d}...")

    points_dir = POINTS_DIR / str(year) / f"{month:02d}"

    if not points_dir.exists():
        raise ValueError(f"No data found for {year}-{month:02d}")

    files = sorted(points_dir.glob("points_*.parquet"))

    if not files:
        raise ValueError(f"No point files found in {points_dir}")

    print(f"  Found {len(files)} point files")

    dfs = [pd.read_parquet(file) for file in files]
    points_df = pd.concat(dfs, ignore_index=True)

    print(f"  Loaded {len(points_df):,} points")

    print("  Converting to GeoDataFrame...")
    points_gdf = gpd.GeoDataFrame(
        points_df,
        geometry=gpd.points_from_xy(points_df.lon, points_df.lat),
        crs="EPSG:4326",
    )
    points_gdf["timestamp"] = pd.to_datetime(points_gdf["timestamp"])

    return points_gdf


def load_points_for_date(date_str: str) -> gpd.GeoDataFrame:
    """Load points for a single date (YYYY-MM-DD)."""
    print(f"Loading points for {date_str}...")

    year, month, _ = date_str.split("-")
    points_file = POINTS_DIR / year / month / f"points_{date_str}.parquet"

    if not points_file.exists():
        raise ValueError(f"No point file found: {points_file}")

    points_df = pd.read_parquet(points_file)
    print(f"  Loaded {len(points_df):,} points")

    print("  Converting to GeoDataFrame...")
    points_gdf = gpd.GeoDataFrame(
        points_df,
        geometry=gpd.points_from_xy(points_df.lon, points_df.lat),
        crs="EPSG:4326",
    )
    points_gdf["timestamp"] = pd.to_datetime(points_gdf["timestamp"])

    return points_gdf


def load_points_for_year(year: int) -> gpd.GeoDataFrame:
    """Load all points for a given year (all months) and convert to GeoDataFrame."""
    print(f"Loading points for {year} (all months)...")

    year_dir = POINTS_DIR / str(year)

    if not year_dir.exists():
        raise ValueError(f"No data found for {year}")

    month_dirs = sorted([d for d in year_dir.iterdir() if d.is_dir()])

    if not month_dirs:
        raise ValueError(f"No month directories found in {year_dir}")

    print(f"  Found {len(month_dirs)} months")

    all_dfs = []
    total_files = 0

    for month_dir in month_dirs:
        files = sorted(month_dir.glob("points_*.parquet"))
        total_files += len(files)
        for file in files:
            all_dfs.append(pd.read_parquet(file))

    print(f"  Found {total_files} point files across {len(month_dirs)} months")

    points_df = pd.concat(all_dfs, ignore_index=True)
    print(f"  Loaded {len(points_df):,} points")

    print("  Converting to GeoDataFrame...")
    points_gdf = gpd.GeoDataFrame(
        points_df,
        geometry=gpd.points_from_xy(points_df.lon, points_df.lat),
        crs="EPSG:4326",
    )
    points_gdf["timestamp"] = pd.to_datetime(points_gdf["timestamp"])

    return points_gdf


def filter_heliport_district(
    points_gdf: gpd.GeoDataFrame, exclude: bool = True
) -> gpd.GeoDataFrame:
    """
    Filter out points in LAPD Reporting District 119 (heliport district).

    District 119 contains the Air Support Division heliport and is primarily
    industrial/warehouse area. Activity here is dominated by heliport operations
    (takeoffs, landings, maintenance, loitering) rather than patrol activity.
    """
    if not exclude:
        return points_gdf

    print(f"\nFiltering heliport district (RD {HELIPORT_REPORTING_DISTRICT})...")
    original_count = len(points_gdf)

    districts_file = REFERENCE_DIR / "lapd_reporting_districts.geojson"
    if not districts_file.exists():
        print("  ⚠ Warning: Reporting districts file not found, skipping heliport filter")
        return points_gdf

    districts_gdf = gpd.read_file(districts_file)
    # Match load_reporting_districts: only LAPD PD polygons
    if "agency" in districts_gdf.columns:
        districts_gdf = districts_gdf[districts_gdf["agency"] == "PD"]

    district_119 = districts_gdf[districts_gdf["repdist"] == HELIPORT_REPORTING_DISTRICT]

    if len(district_119) == 0:
        print(f"  ⚠ Warning: District {HELIPORT_REPORTING_DISTRICT} not found, skipping filter")
        return points_gdf

    points_with_rd = gpd.sjoin(
        points_gdf,
        district_119[["repdist", "geometry"]],
        how="left",
        predicate="within",
    )

    points_filtered = points_gdf[points_with_rd["repdist"].isna()].copy()

    excluded_count = original_count - len(points_filtered)
    print(
        f"  ✓ Excluded {excluded_count:,} points in RD {HELIPORT_REPORTING_DISTRICT} "
        f"({excluded_count / original_count * 100:.2f}%)"
    )
    print(f"  Remaining: {len(points_filtered):,} points")

    return points_filtered


def add_time_delta(points_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    Attach per-point time_delta (seconds) using the full flight track.

    Call this before dropping points outside a layer so leave/re-enter gaps
    are not credited to the destination cell.
    """
    out = points_gdf.sort_values(["flight_id", "timestamp"]).copy()
    out["time_delta"] = out.groupby("flight_id")["timestamp"].diff().dt.total_seconds()
    out["time_delta"] = (
        out["time_delta"].clip(upper=TIME_DELTA_CAP_S).fillna(TIME_DELTA_FIRST_POINT_S)
    )
    return out


def load_h3_grid(resolution: int, city_only: bool = True) -> gpd.GeoDataFrame:
    """Load H3 hexagon grid."""
    boundary_name = "la_city_boundary" if city_only else "la_county_boundary"
    grid_file = REFERENCE_DIR / f"{boundary_name}_h3_res{resolution}.geojson"

    if not grid_file.exists():
        raise ValueError(f"H3 grid not found: {grid_file}")

    print(f"Loading H3 grid (res {resolution}, {'city' if city_only else 'county'})...")
    grid_gdf = gpd.read_file(grid_file)
    print(f"  Loaded {len(grid_gdf)} hexagons")
    return grid_gdf


def load_divisions() -> gpd.GeoDataFrame:
    """Load LAPD divisions."""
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

    The source layer includes other agencies (agency == "OT"): sheriff stations,
    Long Beach, Simi Valley, etc. Keep only LAPD (agency == "PD").
    """
    reporting_districts_file = REFERENCE_DIR / "lapd_reporting_districts.geojson"

    if not reporting_districts_file.exists():
        raise ValueError(f"Reporting districts file not found: {reporting_districts_file}")

    print("Loading LAPD reporting districts...")
    reporting_districts_gdf = gpd.read_file(reporting_districts_file)
    source_count = len(reporting_districts_gdf)

    if "agency" not in reporting_districts_gdf.columns:
        raise ValueError("Reporting districts layer missing 'agency' field")

    reporting_districts_gdf = reporting_districts_gdf[
        reporting_districts_gdf["agency"] == "PD"
    ].copy()

    print(
        f"  Loaded {len(reporting_districts_gdf)} LAPD reporting districts "
        f"(filtered from {source_count}; dropped agency != PD)"
    )
    return reporting_districts_gdf


def load_neighborhoods() -> gpd.GeoDataFrame:
    """Load LA City neighborhoods."""
    neighborhoods_file = REFERENCE_DIR / "la_city_neighborhoods.geojson"

    if not neighborhoods_file.exists():
        raise ValueError(f"Neighborhoods file not found: {neighborhoods_file}")

    print("Loading LA City neighborhoods...")
    neighborhoods_gdf = gpd.read_file(neighborhoods_file)
    print(f"  Loaded {len(neighborhoods_gdf)} neighborhoods")
    return neighborhoods_gdf


def join_and_aggregate(
    points_gdf: gpd.GeoDataFrame,
    layer_gdf: gpd.GeoDataFrame,
    *,
    layer_cols: list,
    rename: dict | None = None,
    group_cols: list,
    output_id_cols: list,
    layer_label: str,
    include_area_metrics: bool = True,
) -> pd.DataFrame:
    """
    Spatial-join points to a polygon layer and aggregate overhead stats.

    points_gdf must already include time_delta (via add_time_delta).
    Points outside the layer are dropped only after time_delta is present.
    """
    rename = rename or {}

    print(f"\nPerforming spatial join: points → {layer_label}...")

    columns_to_keep = list(layer_cols) + ["geometry"]
    if include_area_metrics and "area_sqmi" in layer_gdf.columns:
        columns_to_keep.append("area_sqmi")

    layer_subset = layer_gdf[columns_to_keep].copy()
    if rename:
        layer_subset = layer_subset.rename(columns=rename)

    points_joined = gpd.sjoin(
        points_gdf,
        layer_subset,
        how="left",
        predicate="within",
    )

    # Drop index_right from sjoin if present
    if "index_right" in points_joined.columns:
        points_joined = points_joined.drop(columns=["index_right"])

    primary_id = group_cols[0]
    assigned_count = points_joined[primary_id].notna().sum()
    print(
        f"  ✓ Assigned {assigned_count:,} / {len(points_joined):,} points "
        f"({assigned_count / len(points_joined) * 100:.1f}%)"
    )

    print(f"\nAggregating by {layer_label}...")
    assigned = points_joined[points_joined[primary_id].notna()].copy()

    if assigned.empty:
        print(f"  ⚠ No points assigned to {layer_label}")
        return pd.DataFrame()

    assigned["date"] = assigned["timestamp"].dt.date

    if "time_delta" not in assigned.columns:
        raise ValueError("points_gdf must include time_delta; call add_time_delta first")

    agg_dict = {
        "flight_id": "nunique",
        "icao24": "nunique",
        "timestamp": "count",
        "time_delta": "sum",
        "altitude_ft": "median",
        "groundspeed_kts": "median",
        "date": "nunique",
    }
    has_area = include_area_metrics and "area_sqmi" in assigned.columns
    if has_area:
        agg_dict["area_sqmi"] = "first"

    agg = assigned.groupby(group_cols, dropna=False).agg(agg_dict).reset_index()

    rename_map = {
        group_cols[i]: output_id_cols[i] for i in range(len(group_cols))
    }
    metric_names = [
        "unique_flights",
        "unique_helicopters",
        "total_points",
        "time_overhead_s",
        "median_altitude_ft",
        "median_speed_kts",
        "days_with_activity",
    ]
    for old, new in zip(
        ["flight_id", "icao24", "timestamp", "time_delta", "altitude_ft", "groundspeed_kts", "date"],
        metric_names,
    ):
        rename_map[old] = new

    agg = agg.rename(columns=rename_map)

    agg["time_overhead_min"] = agg["time_overhead_s"] / 60
    agg["time_overhead_hr"] = agg["time_overhead_s"] / 3600

    if has_area:
        agg["time_overhead_hr_per_sqmi"] = agg["time_overhead_hr"] / agg["area_sqmi"]
        agg["flights_per_sqmi"] = agg["unique_flights"] / agg["area_sqmi"]
        print("  ✓ Calculated normalized metrics (per square mile)")
        agg = agg.sort_values("time_overhead_hr_per_sqmi", ascending=False)
    else:
        agg = agg.sort_values("time_overhead_hr", ascending=False)

    print(f"  ✓ Aggregated {len(agg)} {layer_label}")
    print(f"  Total time overhead: {agg['time_overhead_hr'].sum():.1f} hours")

    return agg


def aggregate_h3(points_gdf: gpd.GeoDataFrame, h3_grid: gpd.GeoDataFrame, resolution: int) -> pd.DataFrame:
    """Join and aggregate by H3 hexagon."""
    hex_agg = join_and_aggregate(
        points_gdf,
        h3_grid,
        layer_cols=["h3_id"],
        group_cols=["h3_id"],
        output_id_cols=["h3_id"],
        layer_label="H3",
        include_area_metrics=False,
    )
    if not hex_agg.empty:
        hex_agg["h3_resolution"] = resolution
    return hex_agg


def aggregate_divisions(points_gdf: gpd.GeoDataFrame, divisions_gdf: gpd.GeoDataFrame) -> pd.DataFrame:
    """Join and aggregate by LAPD division."""
    return join_and_aggregate(
        points_gdf,
        divisions_gdf,
        layer_cols=["aprec", "prec"],
        rename={"aprec": "division_id", "prec": "division_name"},
        group_cols=["division_id", "division_name"],
        output_id_cols=["division_id", "division_name"],
        layer_label="divisions",
    )


def aggregate_reporting_districts(
    points_gdf: gpd.GeoDataFrame, districts_gdf: gpd.GeoDataFrame
) -> pd.DataFrame:
    """Join and aggregate by LAPD reporting district."""
    return join_and_aggregate(
        points_gdf,
        districts_gdf,
        layer_cols=["repdist", "aprec", "prec"],
        rename={
            "repdist": "rd_id",
            "aprec": "division_id",
            "prec": "division_name",
        },
        group_cols=["rd_id", "division_id", "division_name"],
        output_id_cols=["rd_id", "division_id", "division_name"],
        layer_label="reporting districts",
    )


def aggregate_neighborhoods(
    points_gdf: gpd.GeoDataFrame, neighborhoods_gdf: gpd.GeoDataFrame
) -> pd.DataFrame:
    """Join and aggregate by LA City neighborhood."""
    return join_and_aggregate(
        points_gdf,
        neighborhoods_gdf,
        layer_cols=["name"],
        rename={"name": "neighborhood"},
        group_cols=["neighborhood"],
        output_id_cols=["neighborhood"],
        layer_label="neighborhoods",
    )


def _period_output_dir(base: Path, year: int, month: int | None, date_str: str | None) -> Path:
    if date_str is not None:
        # Daily aggregates live under the month folder
        y, m, _ = date_str.split("-")
        return base / y / m
    if month is None:
        return base / str(year)
    return base / str(year) / f"{month:02d}"


def main():
    parser = argparse.ArgumentParser(
        description="Spatial join helicopter points to H3 and divisions"
    )
    parser.add_argument("--month", help="Process month (YYYY-MM)")
    parser.add_argument("--date", help="Process single date (YYYY-MM-DD)")
    parser.add_argument("--year", help="Process entire year (YYYY)")
    parser.add_argument(
        "--resolution",
        "-r",
        type=int,
        choices=[7, 8],
        help="H3 resolution (7=~1 mile, 8=neighborhood)",
    )
    parser.add_argument("--divisions", action="store_true", help="Aggregate by LAPD divisions")
    parser.add_argument(
        "--reporting-districts",
        action="store_true",
        help="Aggregate by LAPD reporting districts",
    )
    parser.add_argument(
        "--neighborhoods",
        action="store_true",
        help="Aggregate by LA City neighborhoods",
    )
    parser.add_argument(
        "--county",
        action="store_true",
        help="Use County boundary instead of City (for H3)",
    )
    parser.add_argument(
        "--geojson",
        action="store_true",
        help="Also export aggregates as GeoJSON (for QGIS/mapping)",
    )
    parser.add_argument(
        "--no-heliport-filter",
        action="store_true",
        help="Include Reporting District 119 (heliport district)",
    )

    args = parser.parse_args()

    period_flags = [args.month, args.date, args.year]
    if sum(1 for f in period_flags if f) != 1:
        parser.error("Specify exactly one of --month, --date, or --year")

    if not args.resolution and not args.divisions and not args.reporting_districts and not args.neighborhoods:
        parser.error("Must specify --resolution, --divisions, --reporting-districts, and/or --neighborhoods")

    date_str = None
    month = None
    if args.year:
        year = int(args.year)
        period_str = args.year
        is_year = True
    elif args.month:
        year, month = map(int, args.month.split("-"))
        period_str = args.month
        is_year = False
    else:
        date_str = args.date
        year, month, _ = map(int, date_str.split("-"))
        period_str = date_str
        is_year = False

    try:
        if args.year:
            points_gdf = load_points_for_year(year)
        elif args.date:
            points_gdf = load_points_for_date(date_str)
        else:
            points_gdf = load_points_for_month(year, month)

        # Full-track deltas before dropping heliport or layer points; otherwise
        # leave/re-enter (including via RD 119) credits up to TIME_DELTA_CAP_S.
        points_gdf = add_time_delta(points_gdf)
        points_gdf = filter_heliport_district(points_gdf, exclude=not args.no_heliport_filter)

        if args.resolution:
            h3_grid = load_h3_grid(args.resolution, city_only=not args.county)
            hex_agg = aggregate_h3(points_gdf, h3_grid, args.resolution)

            output_dir = _period_output_dir(AGGREGATES_DIR / "h3", year, None if is_year else month, date_str)
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"h3_res{args.resolution}_{period_str}.parquet"

            print(f"\nSaving H3 aggregates to {output_file}...")
            hex_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(hex_agg)} hexagons (Parquet)")

            if args.geojson and not hex_agg.empty:
                h3_with_geom = h3_grid[["h3_id", "geometry"]].merge(hex_agg, on="h3_id", how="right")
                h3_gdf = gpd.GeoDataFrame(h3_with_geom, geometry="geometry", crs="EPSG:4326")
                geojson_file = output_dir / f"h3_res{args.resolution}_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                h3_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(h3_gdf)} hexagons (GeoJSON)")

        if args.divisions:
            divisions_gdf = load_divisions()
            div_agg = aggregate_divisions(points_gdf, divisions_gdf)

            output_dir = _period_output_dir(
                AGGREGATES_DIR / "divisions", year, None if is_year else month, date_str
            )
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"divisions_{period_str}.parquet"

            print(f"\nSaving division aggregates to {output_file}...")
            div_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(div_agg)} divisions (Parquet)")

            if args.geojson and not div_agg.empty:
                divisions_subset = divisions_gdf[["aprec", "prec", "geometry"]].rename(
                    columns={"aprec": "division_id", "prec": "division_name"}
                )
                div_with_geom = divisions_subset.merge(
                    div_agg, on=["division_id", "division_name"], how="right"
                )
                div_gdf = gpd.GeoDataFrame(div_with_geom, geometry="geometry", crs="EPSG:4326")
                geojson_file = output_dir / f"divisions_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                div_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(div_gdf)} divisions (GeoJSON)")

            if not div_agg.empty:
                print("\nTop 10 divisions by time overhead:")
                cols = ["division_name", "time_overhead_hr", "unique_flights", "days_with_activity"]
                print(div_agg[cols].head(10).to_string(index=False))

        if args.reporting_districts:
            districts_gdf = load_reporting_districts()
            rd_agg = aggregate_reporting_districts(points_gdf, districts_gdf)

            output_dir = _period_output_dir(
                AGGREGATES_DIR / "reporting_districts", year, None if is_year else month, date_str
            )
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"reporting_districts_{period_str}.parquet"

            print(f"\nSaving reporting district aggregates to {output_file}...")
            rd_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(rd_agg)} reporting districts (Parquet)")

            if args.geojson and not rd_agg.empty:
                districts_subset = districts_gdf[["repdist", "aprec", "prec", "geometry"]].rename(
                    columns={
                        "repdist": "rd_id",
                        "aprec": "division_id",
                        "prec": "division_name",
                    }
                )
                rd_with_geom = districts_subset.merge(
                    rd_agg,
                    on=["rd_id", "division_id", "division_name"],
                    how="right",
                )
                rd_gdf = gpd.GeoDataFrame(rd_with_geom, geometry="geometry", crs="EPSG:4326")
                geojson_file = output_dir / f"reporting_districts_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                rd_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(rd_gdf)} reporting districts (GeoJSON)")

            if not rd_agg.empty:
                print("\nTop 10 reporting districts by time overhead:")
                print(
                    rd_agg[["rd_id", "division_name", "time_overhead_hr", "unique_flights"]]
                    .head(10)
                    .to_string(index=False)
                )

        if args.neighborhoods:
            neighborhoods_gdf = load_neighborhoods()
            hood_agg = aggregate_neighborhoods(points_gdf, neighborhoods_gdf)

            output_dir = _period_output_dir(
                AGGREGATES_DIR / "neighborhoods", year, None if is_year else month, date_str
            )
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"neighborhoods_{period_str}.parquet"

            print(f"\nSaving neighborhood aggregates to {output_file}...")
            hood_agg.to_parquet(output_file, index=False, compression="snappy")
            print(f"  ✓ Saved {len(hood_agg)} neighborhoods (Parquet)")

            if args.geojson and not hood_agg.empty:
                neighborhoods_subset = neighborhoods_gdf[["name", "geometry"]].copy()
                hood_with_geom = neighborhoods_subset.merge(
                    hood_agg,
                    left_on="name",
                    right_on="neighborhood",
                    how="right",
                )
                hood_gdf = gpd.GeoDataFrame(hood_with_geom, geometry="geometry", crs="EPSG:4326")
                geojson_file = output_dir / f"neighborhoods_{period_str}.geojson"
                print(f"  Saving GeoJSON to {geojson_file}...")
                hood_gdf.to_file(geojson_file, driver="GeoJSON")
                print(f"  ✓ Saved {len(hood_gdf)} neighborhoods (GeoJSON)")

            if not hood_agg.empty:
                print("\nTop 10 neighborhoods by time overhead per square mile:")
                cols = [
                    "neighborhood",
                    "time_overhead_hr",
                    "unique_flights",
                    "area_sqmi",
                    "time_overhead_hr_per_sqmi",
                    "flights_per_sqmi",
                ]
                print(
                    hood_agg[[c for c in cols if c in hood_agg.columns]]
                    .head(10)
                    .to_string(index=False)
                )

        print("\n✓ Spatial join complete!")

    except Exception as e:
        print(f"\n✗ Error: {e}", file=sys.stderr)
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
