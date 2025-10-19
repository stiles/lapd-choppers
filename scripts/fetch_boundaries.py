#!/usr/bin/env python3
"""
Fetch geographic boundaries for LA area analysis.

Downloads boundaries from multiple sources:
- LA City boundary (direct GeoJSON)
- LA County boundary (ArcGIS REST)
- LA County neighborhoods and cities (direct GeoJSON)
- LA City neighborhoods (direct GeoJSON)
- LAPD Bureaus, Divisions, Reporting Districts (ArcGIS REST)

These boundaries are used for spatial aggregation of helicopter activity.

Usage:
    python scripts/fetch_boundaries.py --out data/reference/
    python scripts/fetch_boundaries.py --out data/reference/ --only lapd
"""

import argparse
from pathlib import Path
from datetime import datetime
import sys

import geopandas as gpd
import ezesri
import requests


# Boundary sources
BOUNDARIES = {
    # Direct GeoJSON URLs
    "la_city_boundary": {
        "url": "https://s3.us-west-1.amazonaws.com/stilesdata.com/gis/la_city_boundary.geojson",
        "type": "geojson",
        "description": "LA City boundary polygon"
    },
    "la_county_neighborhoods": {
        "url": "https://s3.us-west-1.amazonaws.com/stilesdata.com/gis/la_city_hoods_county_munis.geojson",
        "type": "geojson",
        "description": "LA County neighborhoods and municipalities"
    },
    "la_city_neighborhoods": {
        "url": "https://s3.us-west-1.amazonaws.com/stilesdata.com/gis/la_city_neighborhoods.geojson",
        "type": "geojson",
        "description": "LA City neighborhoods"
    },
    
    # ArcGIS REST endpoints
    "la_county_boundary": {
        "url": "https://maps.lacity.org/lahub/rest/services/Boundaries/MapServer/15",
        "type": "arcgis",
        "description": "LA County boundary"
    },
    "lapd_bureaus": {
        "url": "https://services5.arcgis.com/7nsPwEMP38bSkCjy/ArcGIS/rest/services/LAPD_Bureaus/FeatureServer/0",
        "type": "arcgis",
        "description": "LAPD Bureaus (4 bureaus)"
    },
    "lapd_divisions": {
        "url": "https://services5.arcgis.com/7nsPwEMP38bSkCjy/arcgis/rest/services/LAPD_Division/FeatureServer/0",
        "type": "arcgis",
        "description": "LAPD Divisions (21 divisions)"
    },
    "lapd_reporting_districts": {
        "url": "https://services5.arcgis.com/7nsPwEMP38bSkCjy/arcgis/rest/services/LAPD_Reporting_District/FeatureServer/0",
        "type": "arcgis",
        "description": "LAPD Reporting Districts (1,191 districts)"
    },
}


def calculate_area_sqmi(gdf):
    """
    Calculate area in square miles for each feature.
    
    Uses Web Mercator (EPSG:3857) for area calculation, which is
    accurate enough for LA area analysis.
    
    Args:
        gdf: GeoDataFrame in EPSG:4326
    
    Returns:
        Series with area in square miles
    """
    # Project to Web Mercator for area calculation
    gdf_projected = gdf.to_crs("EPSG:3857")
    
    # Calculate area in square meters, convert to square miles
    # 1 square mile = 2,589,988.11 square meters
    area_sqmi = gdf_projected.geometry.area / 2589988.11
    
    return area_sqmi


def fetch_geojson(name, url):
    """
    Fetch boundary from direct GeoJSON URL.
    
    Args:
        name: Layer name for logging
        url: GeoJSON URL
    
    Returns:
        GeoDataFrame with boundary features
    """
    print(f"Fetching {name} from GeoJSON...")
    
    try:
        # Use geopandas to read directly from URL
        gdf = gpd.read_file(url)
        print(f"  ✓ Retrieved {len(gdf)} features")
        
        # Clean column names
        gdf.columns = gdf.columns.str.lower().str.strip()
        
        # Ensure WGS84 (EPSG:4326) for consistency
        if gdf.crs is None:
            print(f"  ⚠ No CRS specified, assuming EPSG:4326...")
            gdf.set_crs("EPSG:4326", inplace=True)
        elif gdf.crs != "EPSG:4326":
            print(f"  Reprojecting from {gdf.crs} to EPSG:4326...")
            gdf = gdf.to_crs("EPSG:4326")
        
        # Calculate area in square miles
        gdf["area_sqmi"] = calculate_area_sqmi(gdf)
        print(f"  ✓ Calculated area (min: {gdf['area_sqmi'].min():.2f}, max: {gdf['area_sqmi'].max():.2f} sq mi)")
        
        # Add metadata
        gdf["fetched_at"] = datetime.now().isoformat()
        gdf["source_url"] = url
        
        return gdf
    
    except Exception as e:
        print(f"  ✗ Error fetching {name}: {e}")
        return None


def fetch_arcgis(name, url):
    """
    Fetch boundary from ArcGIS REST endpoint.
    
    Args:
        name: Layer name for logging
        url: ArcGIS REST service URL
    
    Returns:
        GeoDataFrame with boundary features
    """
    print(f"Fetching {name} from ArcGIS REST...")
    
    try:
        gdf = ezesri.extract_layer(url)
        print(f"  ✓ Retrieved {len(gdf)} features")
        
        # Clean column names
        gdf.columns = gdf.columns.str.lower().str.strip()
        
        # Ensure WGS84 (EPSG:4326) for consistency
        if gdf.crs != "EPSG:4326":
            print(f"  Reprojecting from {gdf.crs} to EPSG:4326...")
            gdf = gdf.to_crs("EPSG:4326")
        
        # Calculate area in square miles
        gdf["area_sqmi"] = calculate_area_sqmi(gdf)
        print(f"  ✓ Calculated area (min: {gdf['area_sqmi'].min():.2f}, max: {gdf['area_sqmi'].max():.2f} sq mi)")
        
        # Add metadata
        gdf["fetched_at"] = datetime.now().isoformat()
        gdf["source_url"] = url
        
        return gdf
    
    except Exception as e:
        print(f"  ✗ Error fetching {name}: {e}")
        return None


def fetch_boundary(name, config):
    """
    Fetch a boundary layer based on its type.
    
    Args:
        name: Layer key name
        config: Configuration dict with url, type, description
    
    Returns:
        GeoDataFrame with boundary features
    """
    print(f"\n{config['description']}")
    
    if config["type"] == "geojson":
        return fetch_geojson(name, config["url"])
    elif config["type"] == "arcgis":
        return fetch_arcgis(name, config["url"])
    else:
        print(f"  ✗ Unknown type: {config['type']}")
        return None


def validate_boundaries(boundary_gdfs):
    """
    Basic validation checks on fetched boundaries.
    
    Args:
        boundary_gdfs: Dict of {name: GeoDataFrame}
    
    Returns:
        bool: True if validation passes
    """
    print("\n" + "="*60)
    print("VALIDATION")
    print("="*60)
    
    checks = []
    
    for name, gdf in boundary_gdfs.items():
        if gdf is None or len(gdf) == 0:
            print(f"  ✗ {name}: No data")
            checks.append(False)
        else:
            print(f"  ✓ {name}: {len(gdf)} features")
            checks.append(True)
    
    # Hierarchy check for LAPD boundaries
    if all(k in boundary_gdfs for k in ["lapd_bureaus", "lapd_divisions", "lapd_reporting_districts"]):
        bureaus = boundary_gdfs["lapd_bureaus"]
        divisions = boundary_gdfs["lapd_divisions"]
        districts = boundary_gdfs["lapd_reporting_districts"]
        
        if all([bureaus is not None, divisions is not None, districts is not None]):
            if len(districts) >= len(divisions) >= len(bureaus):
                print(f"\n  ✓ LAPD hierarchy valid: {len(districts)} districts > {len(divisions)} divisions > {len(bureaus)} bureaus")
            else:
                print(f"\n  ⚠ Unexpected LAPD hierarchy")
    
    return all(checks)


def main():
    parser = argparse.ArgumentParser(
        description="Fetch geographic boundaries for LA area analysis"
    )
    parser.add_argument(
        "--out",
        default="data/reference/",
        help="Output directory for boundary GeoJSON files"
    )
    parser.add_argument(
        "--only",
        choices=["lapd", "city", "county", "all"],
        default="all",
        help="Fetch only specific boundary types (default: all)"
    )
    
    args = parser.parse_args()
    
    # Ensure output directory exists
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    
    # Filter boundaries based on --only flag
    if args.only == "lapd":
        boundaries_to_fetch = {k: v for k, v in BOUNDARIES.items() if k.startswith("lapd_")}
    elif args.only == "city":
        boundaries_to_fetch = {k: v for k, v in BOUNDARIES.items() if "city" in k}
    elif args.only == "county":
        boundaries_to_fetch = {k: v for k, v in BOUNDARIES.items() if "county" in k}
    else:
        boundaries_to_fetch = BOUNDARIES
    
    # Fetch all boundaries
    print("="*60)
    print("FETCHING BOUNDARIES")
    print("="*60)
    
    fetched = {}
    for name, config in boundaries_to_fetch.items():
        gdf = fetch_boundary(name, config)
        if gdf is not None:
            fetched[name] = gdf
    
    # Validate
    if not validate_boundaries(fetched):
        print("\n⚠ Some boundaries failed to fetch")
    
    # Export to GeoJSON
    print("\n" + "="*60)
    print("EXPORTING")
    print("="*60)
    
    outputs = []
    
    for name, gdf in fetched.items():
        output_path = out_dir / f"{name}.geojson"
        print(f"Writing {name} to {output_path.name}...")
        gdf.to_file(output_path, driver="GeoJSON")
        
        # Calculate total area for summary
        area_km2 = gdf.to_crs("EPSG:3857").area.sum() / 1_000_000  # Convert to km²
        
        outputs.append((name, output_path, len(gdf), area_km2))
    
    # Summary
    print("\n" + "="*60)
    print("✓ BOUNDARIES FETCHED SUCCESSFULLY")
    print("="*60)
    
    print(f"\n{'Boundary':<30} {'Features':>8} {'Area (km²)':>12}")
    print("-" * 52)
    for name, path, count, area in outputs:
        print(f"{name:<30} {count:>8} {area:>12,.1f}")
    
    print(f"\nSaved to: {out_dir.absolute()}")


if __name__ == "__main__":
    main()

