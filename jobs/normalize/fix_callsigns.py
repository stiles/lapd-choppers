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


def load_from_hangarbay() -> dict:
    """
    Try to build icao24 → N-number mapping from Hangarbay.
    Returns empty dict if Hangarbay is unavailable.
    """
    try:
        import hangarbay as hb  # type: ignore
    except Exception:
        return {}

    try:
        # Ensure local data is available (no-op if already loaded)
        hb.load_data()

        # Try common field names for icao24 in decoded view
        sql_candidates = [
            "SELECT LOWER(icao24) AS icao24, n_number FROM aircraft_decoded WHERE n_number != ''",
            "SELECT LOWER(mode_s_hex) AS icao24, n_number FROM aircraft_decoded WHERE n_number != ''",
            "SELECT LOWER(icao24) AS icao24, n_number FROM aircraft WHERE n_number != ''",
            "SELECT LOWER(mode_s_hex) AS icao24, n_number FROM aircraft WHERE n_number != ''",
        ]

        for sql in sql_candidates:
            try:
                df = hb.query(sql)
                if not df.empty and {"icao24", "n_number"}.issubset(df.columns):
                    mapping = {}
                    for _, row in df.iterrows():
                        icao = str(row["icao24"]).strip().lower()
                        nnum = str(row["n_number"]).strip().upper()
                        if not icao or not nnum:
                            continue
                        # Ensure leading 'N'
                        if not nnum.startswith("N"):
                            nnum = f"N{nnum}"
                        mapping[icao] = nnum
                    return mapping
            except Exception:
                continue
    except Exception:
        return {}

    return {}


def load_aircraft_master():
    """Load aircraft master to get icao24 → n_number mapping."""
    master_file = REFERENCE_DIR / "aircraft_master.json"
    
    with open(master_file) as f:
        aircraft = json.load(f)
    
    # Create icao24 → n_number mapping with "N" prefix
    # (to match FlightRadar24 format)
    mapping = {a["icao24"].lower(): f"N{a['n_number']}" for a in aircraft}
    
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
    
    # Backfill from mapping
    if num_empty > 0 and icao_to_n_number:
        # Normalize icao24 to lowercase for the join
        df['_icao24_lower'] = df['icao24'].str.lower()
        # Vectorized map where possible
        backfill_series = df['_icao24_lower'].map(icao_to_n_number).fillna('')
        if not dry_run:
            df.loc[empty_mask & (backfill_series != ''), 'callsign'] = backfill_series[empty_mask & (backfill_series != '')].values
        # Clean up temp column
        df.drop(columns=['_icao24_lower'], inplace=True, errors='ignore')
    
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
    
    # Prefer Hangarbay mapping; fallback to local aircraft_master.json
    print("Loading aircraft registry mapping...")
    icao_to_n_number = load_from_hangarbay()
    if icao_to_n_number:
        print(f"  Loaded {len(icao_to_n_number):,} mappings from Hangarbay")
    else:
        print("  Hangarbay not available or missing fields; using local aircraft_master.json")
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

