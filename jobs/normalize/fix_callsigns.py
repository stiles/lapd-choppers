#!/usr/bin/env python3
"""
Fix empty callsigns in normalized points data.

Some FlightRadar24 tracks have null/empty callsign fields.
This script backfills missing callsigns using the icao24 → n_number
mapping from the aircraft master.

Usage:
    python jobs/normalize/fix_callsigns.py --dry-run
    python jobs/normalize/fix_callsigns.py  # actually fix
"""

import argparse
import json
import sys
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[2]
POINTS_DIR = PROJECT_ROOT / "data" / "processed" / "points"
REFERENCE_DIR = PROJECT_ROOT / "data" / "reference"


def load_aircraft_master():
    """Load aircraft master to get icao24 → n_number mapping."""
    master_file = REFERENCE_DIR / "aircraft_master.json"
    
    with open(master_file) as f:
        aircraft = json.load(f)
    
    # Create icao24 → n_number mapping with "N" prefix
    # (to match FlightRadar24 format)
    mapping = {a["icao24"]: f"N{a['n_number']}" for a in aircraft}
    
    return mapping


def fix_file(file_path: Path, icao_to_n_number: dict, dry_run: bool = False):
    """
    Fix empty callsigns in a single parquet file.
    
    Args:
        file_path: Path to parquet file
        icao_to_n_number: Mapping dict
        dry_run: If True, don't actually write changes
    
    Returns:
        Tuple of (total_points, fixed_points)
    """
    df = pd.read_parquet(file_path)
    
    # Find empty callsigns
    empty_mask = df['callsign'] == ''
    num_empty = empty_mask.sum()
    
    if num_empty == 0:
        return len(df), 0
    
    # Backfill from aircraft master
    for icao24, n_number in icao_to_n_number.items():
        mask = empty_mask & (df['icao24'] == icao24)
        if mask.any():
            if not dry_run:
                df.loc[mask, 'callsign'] = n_number
    
    # Save if not dry run
    if not dry_run:
        df.to_parquet(file_path, index=False, compression='snappy')
    
    return len(df), num_empty


def main():
    parser = argparse.ArgumentParser(
        description="Fix empty callsigns in normalized points data"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be fixed without actually fixing"
    )
    
    args = parser.parse_args()
    
    print("="*60)
    print("FIX EMPTY CALLSIGNS")
    print("="*60)
    
    if args.dry_run:
        print("\n⚠️  DRY RUN MODE - No changes will be made\n")
    
    # Load aircraft master
    print("Loading aircraft master...")
    icao_to_n_number = load_aircraft_master()
    print(f"  Loaded {len(icao_to_n_number)} helicopter mappings")
    
    # Find all point files
    point_files = sorted(POINTS_DIR.rglob("*.parquet"))
    print(f"\nFound {len(point_files)} point files")
    
    # Process each file
    total_points = 0
    total_fixed = 0
    files_with_issues = 0
    
    print("\nProcessing files...")
    for file_path in point_files:
        points, fixed = fix_file(file_path, icao_to_n_number, dry_run=args.dry_run)
        total_points += points
        total_fixed += fixed
        
        if fixed > 0:
            files_with_issues += 1
            status = "Would fix" if args.dry_run else "Fixed"
            print(f"  {status} {fixed:,} points in {file_path.name}")
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    print(f"Total points processed: {total_points:,}")
    print(f"Empty callsigns {'found' if args.dry_run else 'fixed'}: {total_fixed:,} ({total_fixed/total_points*100:.2f}%)")
    print(f"Files affected: {files_with_issues}")
    
    if args.dry_run:
        print("\n⚠️  This was a dry run. Run without --dry-run to actually fix.")
    else:
        print("\n✓ All empty callsigns have been backfilled!")


if __name__ == "__main__":
    main()

