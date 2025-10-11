#!/usr/bin/env python3
"""
Build LAPD aircraft master list from FAA Releasable Aircraft database.

This script expects the ReleasableAircraft.zip file to already be downloaded.
Use the Makefile target `make aircraft` which handles the download via curl.

Usage:
    python scripts/build_aircraft_master.py --zip path/to/ReleasableAircraft.zip --out data/reference/aircraft_master.json
"""

import argparse
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd


def clean_columns(df):
    """Normalize column names to lowercase with underscores."""
    df.columns = (
        df.columns.str.strip()
        .str.lower()
        .str.replace(" ", "_", regex=False)
        .str.replace("(", "", regex=False)
        .str.replace(")", "", "", regex=False)
        .str.replace("-", "_", regex=False)
    )


def load_faa_database(zip_path):
    """Load and extract FAA Releasable Aircraft database from zip file."""
    print(f"Loading FAA database from {zip_path}...")
    
    with zipfile.ZipFile(zip_path) as z:
        # Extract to temp directory
        with tempfile.TemporaryDirectory() as tmpdir:
            z.extractall(tmpdir)
            tmppath = Path(tmpdir)
            
            # Read the two key files
            master_path = tmppath / "MASTER.txt"
            reference_path = tmppath / "ACFTREF.txt"
            
            print("Reading MASTER.txt...")
            master = pd.read_csv(master_path, low_memory=False)
            
            print("Reading ACFTREF.txt...")
            reference = pd.read_csv(reference_path, low_memory=False)
            
            return master, reference


def filter_lapd_helicopters(master, reference):
    """
    Filter for helicopters registered to LAPD Air Support Division.
    
    Args:
        master: FAA MASTER.txt as DataFrame
        reference: FAA ACFTREF.txt as DataFrame
    
    Returns:
        DataFrame with LAPD helicopters only
    """
    clean_columns(master)
    clean_columns(reference)
    
    # Merge aircraft master with reference data
    merged = pd.merge(master, reference, left_on="mfr_mdl_code", right_on="code")
    
    # Filter for:
    # - Address: 555 RAMIREZ ST (LAPD Air Support Division)
    # - Type: 6 (rotorcraft/helicopter)
    print("Filtering for LAPD helicopters at 555 Ramirez St...")
    lapd = merged[
        merged["street"].str.contains("555 RAMIREZ ST", na=False) &
        (merged["type_acft"] == 6)
    ].copy()
    
    print(f"Found {len(lapd)} LAPD helicopters")
    
    return lapd


def build_canonical_schema(lapd_df):
    """
    Extract canonical fields per PLANNING.md schema.
    
    Canonical fields:
    icao24, n_number, mfr, model, type, owner_name, owner_addr,
    cert_issue, expiry, unique_id
    """
    canonical = lapd_df[[
        "mode_s_code_hex",
        "n_number",
        "mfr",
        "model",
        "type_acft",
        "name",
        "street",
        "city",
        "state",
        "cert_issue_date",
        "expiration_date",
        "unique_id",
        "year_mfr",
    ]].rename(columns={
        "mode_s_code_hex": "icao24",
        "type_acft": "type",
        "name": "owner_name",
        "cert_issue_date": "cert_issue",
        "expiration_date": "expiry",
    }).copy()
    
    # Strip all string columns (FAA data has fixed-width fields with trailing spaces)
    for col in canonical.select_dtypes(include=['object']).columns:
        canonical[col] = canonical[col].str.strip()
    
    # Combine address fields
    canonical["owner_addr"] = (
        canonical["street"] + ", " +
        canonical["city"] + ", " +
        canonical["state"]
    )
    
    # Clean icao24: lowercase
    canonical["icao24"] = canonical["icao24"].str.lower()
    
    # Add metadata
    canonical["updated_at"] = datetime.now().isoformat()
    
    # Final column order
    final = canonical[[
        "icao24",
        "n_number",
        "mfr",
        "model",
        "type",
        "year_mfr",
        "owner_name",
        "owner_addr",
        "cert_issue",
        "expiry",
        "unique_id",
        "updated_at",
    ]].sort_values("n_number").reset_index(drop=True)
    
    return final


def main():
    parser = argparse.ArgumentParser(
        description="Build LAPD aircraft master from FAA database"
    )
    parser.add_argument(
        "--zip",
        required=True,
        help="Path to ReleasableAircraft.zip file"
    )
    parser.add_argument(
        "--out",
        required=True,
        help="Output path for aircraft_master.json"
    )
    parser.add_argument(
        "--csv",
        help="Optional: also save as CSV"
    )
    
    args = parser.parse_args()
    
    # Validate zip file exists
    zip_path = Path(args.zip)
    if not zip_path.exists():
        print(f"Error: {args.zip} not found")
        print("Download it first with: curl -O https://registry.faa.gov/database/ReleasableAircraft.zip")
        return 1
    
    # Load and process
    master, reference = load_faa_database(zip_path)
    lapd_helicopters = filter_lapd_helicopters(master, reference)
    canonical = build_canonical_schema(lapd_helicopters)
    
    # Ensure output directory exists
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Write JSON
    print(f"Writing JSON to {args.out}...")
    canonical.to_json(args.out, orient="records", indent=2)
    
    # Optional CSV
    if args.csv:
        csv_path = Path(args.csv)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        print(f"Writing CSV to {args.csv}...")
        canonical.to_csv(args.csv, index=False)
    
    # Summary
    print("\n✓ Aircraft master built successfully")
    print(f"  Total aircraft: {len(canonical)}")
    print(f"  Output: {args.out}")
    
    # Show sample
    print("\nSample aircraft:")
    for _, row in canonical.head(3).iterrows():
        print(f"  N{row['n_number']} ({row['icao24']}) - {row['mfr']} {row['model']}")


if __name__ == "__main__":
    main()

