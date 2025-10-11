#!/usr/bin/env python3
"""
Fetch LAPD geographic boundaries from ArcGIS REST services.

Downloads the latest versions of LAPD geography hierarchies:
- Bureaus (largest)
- Divisions (middle)
- Reporting Districts (smallest)

These boundaries are used for spatial aggregation of helicopter activity.

Usage:
    python scripts/fetch_lapd_boundaries.py --out data/reference/
"""

import argparse
from pathlib import Path
from datetime import datetime

import geopandas as gpd
import ezesri


# LAPD geography endpoints
ENDPOINTS = {
    "bureaus": "https://services5.arcgis.com/7nsPwEMP38bSkCjy/ArcGIS/rest/services/LAPD_Bureaus/FeatureServer/0",
    "divisions": "https://services5.arcgis.com/7nsPwEMP38bSkCjy/arcgis/rest/services/LAPD_Division/FeatureServer/0",
    "reporting_districts": "https://services5.arcgis.com/7nsPwEMP38bSkCjy/arcgis/rest/services/LAPD_Reporting_District/FeatureServer/0",
}


def fetch_boundary(name, url):
    """
    Fetch a boundary layer from ArcGIS REST endpoint.
    
    Args:
        name: Layer name for logging
        url: ArcGIS REST service URL
    
    Returns:
        GeoDataFrame with boundary features
    """
    print(f"Fetching {name} from {url}...")
    
    try:
        gdf = ezesri.extract_layer(url)
        print(f"  ✓ Retrieved {len(gdf)} features")
        
        # Clean column names
        gdf.columns = gdf.columns.str.lower().str.strip()
        
        # Ensure WGS84 (EPSG:4326) for consistency
        if gdf.crs != "EPSG:4326":
            print(f"  Reprojecting from {gdf.crs} to EPSG:4326...")
            gdf = gdf.to_crs("EPSG:4326")
        
        # Add metadata
        gdf["fetched_at"] = datetime.now().isoformat()
        
        return gdf
    
    except Exception as e:
        print(f"  ✗ Error fetching {name}: {e}")
        return None


def validate_boundaries(bureaus_gdf, divisions_gdf, districts_gdf):
    """
    Basic validation checks on boundary hierarchies.
    
    Args:
        bureaus_gdf: Bureaus GeoDataFrame
        divisions_gdf: Divisions GeoDataFrame  
        districts_gdf: Reporting Districts GeoDataFrame
    
    Returns:
        bool: True if validation passes
    """
    print("\nValidating boundaries...")
    
    checks = []
    
    # Check for data
    if bureaus_gdf is None or len(bureaus_gdf) == 0:
        print("  ✗ No bureaus data")
        checks.append(False)
    else:
        print(f"  ✓ Bureaus: {len(bureaus_gdf)} features")
        checks.append(True)
    
    if divisions_gdf is None or len(divisions_gdf) == 0:
        print("  ✗ No divisions data")
        checks.append(False)
    else:
        print(f"  ✓ Divisions: {len(divisions_gdf)} features")
        checks.append(True)
    
    if districts_gdf is None or len(districts_gdf) == 0:
        print("  ✗ No reporting districts data")
        checks.append(False)
    else:
        print(f"  ✓ Reporting Districts: {len(districts_gdf)} features")
        checks.append(True)
    
    # Hierarchy check: districts >= divisions >= bureaus
    if all([bureaus_gdf is not None, divisions_gdf is not None, districts_gdf is not None]):
        if len(districts_gdf) >= len(divisions_gdf) >= len(bureaus_gdf):
            print(f"  ✓ Hierarchy valid: {len(districts_gdf)} districts > {len(divisions_gdf)} divisions > {len(bureaus_gdf)} bureaus")
            checks.append(True)
        else:
            print(f"  ⚠ Unexpected hierarchy: {len(bureaus_gdf)} bureaus, {len(divisions_gdf)} divisions, {len(districts_gdf)} districts")
            checks.append(False)
    
    return all(checks)


def main():
    parser = argparse.ArgumentParser(
        description="Fetch LAPD geographic boundaries from ArcGIS REST services"
    )
    parser.add_argument(
        "--out",
        default="data/reference/",
        help="Output directory for boundary GeoJSON files"
    )
    
    args = parser.parse_args()
    
    # Ensure output directory exists
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    
    # Fetch all boundaries
    print("Fetching LAPD boundaries...\n")
    
    bureaus_gdf = fetch_boundary("Bureaus", ENDPOINTS["bureaus"])
    divisions_gdf = fetch_boundary("Divisions", ENDPOINTS["divisions"])
    districts_gdf = fetch_boundary("Reporting Districts", ENDPOINTS["reporting_districts"])
    
    # Validate
    if not validate_boundaries(bureaus_gdf, divisions_gdf, districts_gdf):
        print("\n⚠ Validation warnings detected, but continuing with export...")
    
    outputs = []
    
    # Export bureaus
    if bureaus_gdf is not None:
        bureaus_path = out_dir / "lapd_bureaus.geojson"
        print(f"\nWriting bureaus to {bureaus_path}...")
        bureaus_gdf.to_file(bureaus_path, driver="GeoJSON")
        outputs.append(("Bureaus", bureaus_path, len(bureaus_gdf)))
    
    # Export divisions
    if divisions_gdf is not None:
        divisions_path = out_dir / "lapd_divisions.geojson"
        print(f"Writing divisions to {divisions_path}...")
        divisions_gdf.to_file(divisions_path, driver="GeoJSON")
        outputs.append(("Divisions", divisions_path, len(divisions_gdf)))
    
    # Export reporting districts
    if districts_gdf is not None:
        districts_path = out_dir / "lapd_reporting_districts.geojson"
        print(f"Writing reporting districts to {districts_path}...")
        districts_gdf.to_file(districts_path, driver="GeoJSON")
        outputs.append(("Reporting Districts", districts_path, len(districts_gdf)))
    
    # Summary
    print("\n" + "="*60)
    print("✓ LAPD boundaries fetched successfully")
    print("="*60)
    for name, path, count in outputs:
        print(f"  {name:20} {count:3} features → {path.name}")


if __name__ == "__main__":
    main()

