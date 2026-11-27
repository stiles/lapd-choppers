#!/usr/bin/env python3
"""
Generate H3 hexagon grids for LA City and County boundaries.

Creates hexagon tessellations at specified resolutions for spatial aggregation.
H3 resolution determines hex size:
- Resolution 6: ~36 km² per hex (~6 km edge) - Regional
- Resolution 7: ~4.25 km² per hex (~1.2 km edge) - ~1 mile hexes
- Resolution 8: ~0.74 km² per hex (~0.46 km edge) - Neighborhood
- Resolution 9: ~0.10 km² per hex (~0.17 km edge) - Block-level

Usage:
    python scripts/make_h3_grids.py --boundaries data/reference/ --out data/reference/
    python scripts/make_h3_grids.py --resolution 7 8  # Multiple resolutions
"""

import argparse
from pathlib import Path
import sys

import geopandas as gpd
import h3
from shapely.geometry import Polygon
import pandas as pd


def get_h3_resolution_info():
    """Return info about H3 resolutions."""
    return {
        6: {"edge_km": 3.229, "area_km2": 36.13, "description": "Regional (~6 km edge)"},
        7: {"edge_km": 1.220, "area_km2": 5.16, "description": "~1 mile hexes (~1.2 km edge)"},
        8: {"edge_km": 0.461, "area_km2": 0.74, "description": "Neighborhood (~460 m edge)"},
        9: {"edge_km": 0.174, "area_km2": 0.10, "description": "Block-level (~174 m edge)"},
    }


def create_h3_grid(boundary_gdf, resolution=7):
    """
    Create H3 hexagon grid covering a boundary.
    
    Args:
        boundary_gdf: GeoDataFrame with boundary polygon(s)
        resolution: H3 resolution (6-9)
    
    Returns:
        GeoDataFrame with hexagon grid
    """
    print(f"  Generating H3 resolution {resolution} grid...")
    
    # Dissolve all polygons into single geometry
    boundary_union = boundary_gdf.geometry.union_all()
    
    # Get H3 hexagons covering the boundary
    hexagons = set()
    
    # Use polygon_to_cells to get hexagons (h3-py v4 API)
    if boundary_union.geom_type == "Polygon":
        polygons = [boundary_union]
    else:  # MultiPolygon
        polygons = list(boundary_union.geoms)
    
    for poly in polygons:
        # Convert to format expected by h3 v4: LatLngPoly object
        exterior_coords = list(poly.exterior.coords)
        # Convert from (lon, lat) to (lat, lon) for h3
        outer_loop = [(lat, lon) for lon, lat in exterior_coords]
        
        # Create LatLngPoly object (h3 v4 requirement)
        latlon_poly = h3.LatLngPoly(outer_loop)
        
        # Get hexagons using v4 API
        hex_ids = h3.polygon_to_cells(latlon_poly, resolution)
        hexagons.update(hex_ids)
    
    print(f"    ✓ Generated {len(hexagons)} hexagons")
    
    # Convert hexagons to GeoDataFrame
    hex_records = []
    for hex_id in hexagons:
        # Get hex boundary coordinates (v4 API returns tuples of (lat, lon))
        boundary_coords_latlon = h3.cell_to_boundary(hex_id)
        # Convert to (lon, lat) for Shapely
        boundary_coords = [(lon, lat) for lat, lon in boundary_coords_latlon]
        
        # Create polygon
        poly = Polygon(boundary_coords)
        
        # Get hex center (v4 API returns (lat, lon))
        lat, lon = h3.cell_to_latlng(hex_id)
        
        hex_records.append({
            "h3_id": hex_id,
            "h3_resolution": resolution,
            "center_lat": lat,
            "center_lon": lon,
            "geometry": poly
        })
    
    gdf = gpd.GeoDataFrame(hex_records, crs="EPSG:4326")
    
    # Add area in km², measured in California Albers (EPSG:3310), an
    # equal-area projection. Web Mercator overstates area by about 46% here.
    gdf["area_km2"] = gdf.to_crs("EPSG:3310").area / 1_000_000
    
    return gdf


def generate_grids(boundaries_dir, output_dir, resolutions):
    """
    Generate H3 grids for all boundary files.
    
    Args:
        boundaries_dir: Directory with boundary GeoJSON files
        output_dir: Directory to save grid files
        resolutions: List of H3 resolutions
    """
    boundaries_dir = Path(boundaries_dir)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Boundaries to create grids for
    boundary_files = {
        "la_city_boundary": "LA City",
        "la_county_boundary": "LA County",
    }
    
    print("="*60)
    print("GENERATING H3 HEXAGON GRIDS")
    print("="*60)
    
    res_info = get_h3_resolution_info()
    print("\nResolutions to generate:")
    for res in resolutions:
        if res in res_info:
            info = res_info[res]
            print(f"  Resolution {res}: {info['description']} ({info['area_km2']:.2f} km² per hex)")
    
    outputs = []
    
    for boundary_file, name in boundary_files.items():
        boundary_path = boundaries_dir / f"{boundary_file}.geojson"
        
        if not boundary_path.exists():
            print(f"\n⚠ Skipping {name}: {boundary_path.name} not found")
            continue
        
        print(f"\n{name} ({boundary_path.name})")
        
        # Load boundary
        boundary_gdf = gpd.read_file(boundary_path)
        print(f"  Loaded {len(boundary_gdf)} feature(s)")
        
        # Generate grid for each resolution
        for resolution in resolutions:
            grid_gdf = create_h3_grid(boundary_gdf, resolution)
            
            # Save to file
            output_filename = f"{boundary_file}_h3_res{resolution}.geojson"
            output_path = output_dir / output_filename
            
            print(f"  Saving to {output_filename}...")
            grid_gdf.to_file(output_path, driver="GeoJSON")
            
            total_area = grid_gdf["area_km2"].sum()
            outputs.append((name, resolution, len(grid_gdf), total_area, output_path))
    
    # Summary
    print("\n" + "="*60)
    print("✓ H3 GRIDS GENERATED SUCCESSFULLY")
    print("="*60)
    
    print(f"\n{'Boundary':<20} {'Res':>3} {'Hexagons':>8} {'Area (km²)':>12}")
    print("-" * 45)
    for name, res, count, area, path in outputs:
        print(f"{name:<20} {res:>3} {count:>8} {area:>12,.1f}")
    
    print(f"\nSaved to: {output_dir.absolute()}")
    
    return outputs


def main():
    parser = argparse.ArgumentParser(
        description="Generate H3 hexagon grids for LA boundaries"
    )
    parser.add_argument(
        "--boundaries",
        default="data/reference/",
        help="Directory containing boundary GeoJSON files"
    )
    parser.add_argument(
        "--out",
        default="data/reference/",
        help="Output directory for H3 grid files"
    )
    parser.add_argument(
        "--resolution",
        "-r",
        nargs="+",
        type=int,
        default=[7, 8],
        choices=[6, 7, 8, 9],
        help="H3 resolution(s) to generate (default: 7 8)"
    )
    
    args = parser.parse_args()
    
    # Generate grids
    try:
        generate_grids(args.boundaries, args.out, args.resolution)
    except Exception as e:
        print(f"\n✗ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()

