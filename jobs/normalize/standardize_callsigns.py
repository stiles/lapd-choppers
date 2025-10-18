#!/usr/bin/env python3
"""
Standardize all callsigns to include the "N" prefix.

FlightRadar24 uses "N" prefix format (e.g., "N223LA").
Some backfilled callsigns may be missing the "N" prefix.
This script ensures ALL callsigns have the "N" prefix.

Usage:
    python jobs/normalize/standardize_callsigns.py --dry-run
    python jobs/normalize/standardize_callsigns.py  # actually fix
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
    """Load aircraft master to get all known tail numbers."""
    master_file = REFERENCE_DIR / "aircraft_master.json"
    
    with open(master_file) as f:
        aircraft = json.load(f)
    
    # Create set of known tail numbers (without "N")
    tail_numbers = {a["n_number"] for a in aircraft}
    
    return tail_numbers


def standardize_file(file_path: Path, tail_numbers: set, dry_run: bool = False):
    """
    Standardize callsigns in a single parquet file.
    
    Args:
        file_path: Path to parquet file
        tail_numbers: Set of known tail numbers (without "N")
        dry_run: If True, don't actually write changes
    
    Returns:
        Tuple of (total_points, fixed_points)
    """
    df = pd.read_parquet(file_path)
    
    # Find callsigns that should have "N" but don't
    # (i.e., they match a known tail number but don't start with "N")
    needs_fix_mask = df['callsign'].isin(tail_numbers)
    num_to_fix = needs_fix_mask.sum()
    
    if num_to_fix == 0:
        return len(df), 0
    
    # Add "N" prefix
    if not dry_run:
        df.loc[needs_fix_mask, 'callsign'] = 'N' + df.loc[needs_fix_mask, 'callsign']
        df.to_parquet(file_path, index=False, compression='snappy')
    
    return len(df), num_to_fix


def main():
    parser = argparse.ArgumentParser(
        description="Standardize callsigns to include 'N' prefix"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be fixed without actually fixing"
    )
    
    args = parser.parse_args()
    
    print("="*60)
    print("STANDARDIZE CALLSIGNS")
    print("="*60)
    
    if args.dry_run:
        print("\n⚠️  DRY RUN MODE - No changes will be made\n")
    
    # Load aircraft master
    print("Loading aircraft master...")
    tail_numbers = load_aircraft_master()
    print(f"  Loaded {len(tail_numbers)} known tail numbers")
    print(f"  Example tails (without N): {sorted(tail_numbers)[:5]}")
    
    # Find all point files
    point_files = sorted(POINTS_DIR.rglob("*.parquet"))
    print(f"\nFound {len(point_files)} point files")
    
    # Process each file
    total_points = 0
    total_fixed = 0
    files_with_issues = 0
    
    print("\nProcessing files...")
    for file_path in point_files:
        points, fixed = standardize_file(file_path, tail_numbers, dry_run=args.dry_run)
        total_points += points
        total_fixed += fixed
        
        if fixed > 0:
            files_with_issues += 1
            status = "Would add N to" if args.dry_run else "Added N to"
            print(f"  {status} {fixed:,} callsigns in {file_path.name}")
    
    # Summary
    print("\n" + "="*60)
    print("SUMMARY")
    print("="*60)
    print(f"Total points processed: {total_points:,}")
    print(f"Callsigns {'needing' if args.dry_run else 'fixed with'} N prefix: {total_fixed:,} ({total_fixed/total_points*100:.2f}%)")
    print(f"Files affected: {files_with_issues}")
    
    if args.dry_run:
        print("\n⚠️  This was a dry run. Run without --dry-run to actually fix.")
    else:
        print("\n✓ All callsigns now have the 'N' prefix!")


if __name__ == "__main__":
    main()

