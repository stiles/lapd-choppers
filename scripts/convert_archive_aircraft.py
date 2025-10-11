#!/usr/bin/env python3
"""
Quick converter: archive LAPD aircraft data → canonical format.

This is a bootstrap script to use existing archive data while we debug the FAA download.

Usage:
    python scripts/convert_archive_aircraft.py
"""

import json
from datetime import datetime
from pathlib import Path

import pandas as pd


def main():
    # Read archive data
    archive_path = Path("archive/lapd-helicopters/data/raw/lapd_aircraft.json")
    print(f"Reading archive data from {archive_path}...")
    
    df = pd.read_json(archive_path)
    
    # Strip all string columns (FAA data has fixed-width fields with trailing spaces)
    for col in df.select_dtypes(include=['object']).columns:
        df[col] = df[col].str.strip()
    
    # Rename to canonical schema
    canonical = df.rename(columns={
        "icao": "icao24",
        "name": "owner_name",
        "cert_issue_date": "cert_issue",
        "expiration_date": "expiry",
    }).copy()
    
    # Build owner_addr from components
    canonical["owner_addr"] = (
        canonical["street"] + ", " +
        canonical["city"] + ", " +
        canonical["state"]
    )
    
    # Clean icao24
    canonical["icao24"] = canonical["icao24"].str.lower()
    
    # Add metadata
    canonical["updated_at"] = datetime.now().isoformat()
    canonical["type"] = 6  # Helicopter
    
    # Select final columns in order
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
    
    # Ensure output directory exists
    out_dir = Path("data/reference")
    out_dir.mkdir(parents=True, exist_ok=True)
    
    # Write JSON
    json_path = out_dir / "aircraft_master.json"
    print(f"Writing JSON to {json_path}...")
    final.to_json(json_path, orient="records", indent=2)
    
    # Write CSV
    csv_path = out_dir / "aircraft_master.csv"
    print(f"Writing CSV to {csv_path}...")
    final.to_csv(csv_path, index=False)
    
    # Summary
    print(f"\n✓ Converted {len(final)} LAPD helicopters")
    print(f"  JSON: {json_path}")
    print(f"  CSV:  {csv_path}")
    
    print("\nSample aircraft:")
    for _, row in final.head(3).iterrows():
        print(f"  N{row['n_number']} ({row['icao24']}) - {row['mfr']} {row['model']}")


if __name__ == "__main__":
    main()

