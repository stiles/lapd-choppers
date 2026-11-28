#!/usr/bin/env python3
"""
Build LAPD aircraft master list from the Hangarbay FAA registry.

Selects rotorcraft (type 6) registered to LAPD / Los Angeles Police or to the
City of Los Angeles at 555 Ramirez St (Air Support Division). Keeps previously
tracked tails that have left the fleet so historical joins still resolve.

Usage:
    python scripts/build_aircraft_master.py
    python scripts/build_aircraft_master.py --out data/reference/aircraft_master.json
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path

import hangarbay as hb
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = PROJECT_ROOT / "data" / "reference" / "aircraft_master.json"
DEFAULT_CSV = PROJECT_ROOT / "data" / "reference" / "aircraft_master.csv"

# Fixed-wing at the same address (e.g. Beech C-12C N851EM) are out of scope.
ROTORCRAFT_TYPE = "6"

ACTIVE_SQL = """
SELECT
  TRIM(a.n_number) AS n_number,
  LOWER(TRIM(a.mode_s_code_hex)) AS icao24,
  TRIM(mm.maker) AS mfr,
  TRIM(mm.model) AS model,
  CAST(mm.type AS INTEGER) AS type,
  a.year_mfr,
  TRIM(o.owner_name) AS owner_name,
  TRIM(o.address) AS street,
  TRIM(o.city) AS city,
  TRIM(o.state) AS state,
  a.cert_issue_date,
  a.reg_expiration,
  a.reg_status
FROM aircraft_decoded a
JOIN owners_clean o ON a.n_number = o.n_number
LEFT JOIN aircraft_make_model mm ON a.mfr_mdl_code = mm.mfr_mdl_code
WHERE o.state = 'CA'
  AND CAST(mm.type AS VARCHAR) = '6'
  AND (
    UPPER(COALESCE(o.address, '')) LIKE '%555 RAMIREZ%'
    OR UPPER(COALESCE(o.owner_name, '')) LIKE '%LAPD%'
    OR UPPER(COALESCE(o.owner_name, '')) LIKE '%LOS ANGELES POLICE%'
  )
ORDER BY a.n_number
"""


def load_previous_master(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path) as f:
        return json.load(f)


def format_date(value) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, str):
        return value.replace("-", "")[:8]
    return pd.Timestamp(value).strftime("%Y%m%d")


def row_to_record(row: pd.Series, updated_at: str, active: bool = True) -> dict:
    street = (row.get("street") or "").strip()
    city = (row.get("city") or "").strip()
    state = (row.get("state") or "").strip()
    owner_addr = ", ".join(p for p in [street, city, state] if p)

    return {
        "icao24": str(row["icao24"]).lower().strip(),
        "n_number": str(row["n_number"]).strip(),
        "mfr": str(row.get("mfr") or "").strip(),
        "model": str(row.get("model") or "").strip(),
        "type": int(row.get("type") or 6),
        "year_mfr": int(row["year_mfr"]) if pd.notna(row.get("year_mfr")) else None,
        "owner_name": str(row.get("owner_name") or "").strip(),
        "owner_addr": owner_addr,
        "cert_issue": format_date(row.get("cert_issue_date") or row.get("cert_issue")),
        "expiry": format_date(row.get("reg_expiration") or row.get("expiry")),
        "unique_id": row.get("unique_id"),
        "reg_status": str(row.get("reg_status") or "").strip() or None,
        "active": active,
        "updated_at": updated_at,
    }


def build_master(previous: list[dict]) -> pd.DataFrame:
    updated_at = datetime.now().isoformat()
    active_df = hb.query(ACTIVE_SQL)
    print(f"Active LAPD / 555 Ramirez rotorcraft: {len(active_df)}")

    prev_by_n = {a["n_number"]: a for a in previous}
    records = []

    for _, row in active_df.iterrows():
        rec = row_to_record(row, updated_at, active=True)
        # Preserve unique_id from the previous master when Hangarbay lacks it
        if rec["unique_id"] is None and rec["n_number"] in prev_by_n:
            rec["unique_id"] = prev_by_n[rec["n_number"]].get("unique_id")
        records.append(rec)

    active_ns = {r["n_number"] for r in records}

    # Keep retired / transferred tails for historical icao24 joins
    for n_number, old in prev_by_n.items():
        if n_number in active_ns:
            continue
        print(f"Keeping retired tail N{n_number} ({old.get('icao24')}) for history")
        # Prefer current FAA status if the N-number still exists
        current = hb.search(n_number)
        note_status = None
        note_owner = None
        if len(current):
            note_status = str(current.iloc[0].get("reg_status") or "")
            note_owner = str(current.iloc[0].get("owner_name") or "")
        rec = {
            "icao24": old["icao24"],
            "n_number": old["n_number"],
            "mfr": old.get("mfr"),
            "model": old.get("model"),
            "type": old.get("type", 6),
            "year_mfr": old.get("year_mfr"),
            "owner_name": old.get("owner_name"),
            "owner_addr": old.get("owner_addr"),
            "cert_issue": old.get("cert_issue"),
            "expiry": old.get("expiry"),
            "unique_id": old.get("unique_id"),
            "reg_status": note_status or "Retired from LAPD fleet",
            "active": False,
            "notes": (
                f"No longer at LAPD Air Support; current FAA owner/status: "
                f"{note_owner or 'unknown'} / {note_status or 'unknown'}"
            ),
            "updated_at": updated_at,
        }
        records.append(rec)

    out = pd.DataFrame(records).sort_values("n_number").reset_index(drop=True)
    if "unique_id" in out.columns:
        out["unique_id"] = out["unique_id"].apply(
            lambda v: int(v) if pd.notna(v) else None
        )
    return out


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build LAPD aircraft master from Hangarbay FAA registry"
    )
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output JSON path")
    parser.add_argument("--csv", default=str(DEFAULT_CSV), help="Output CSV path")
    parser.add_argument(
        "--previous",
        default=str(DEFAULT_OUT),
        help="Previous master JSON (used to keep retired tails)",
    )
    args = parser.parse_args()

    status = hb.status()
    if not status.get("data_exists"):
        print("No Hangarbay data. Run: python -c 'import hangarbay as hb; hb.load_data()'")
        print("Or: hangar update --data-root ~/.hangarbay/data")
        return 1

    print(
        f"Hangarbay snapshot {status.get('snapshot_date')} "
        f"({status.get('aircraft_count'):,} aircraft, {status.get('age_days')} days old)"
    )

    previous = load_previous_master(Path(args.previous))
    print(f"Previous master: {len(previous)} aircraft")

    master = build_master(previous)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    # Convert pandas/numpy scalars for clean JSON
    records = json.loads(master.to_json(orient="records"))
    with open(out_path, "w") as f:
        json.dump(records, f, indent=2)
        f.write("\n")
    print(f"Wrote {out_path} ({len(records)} aircraft)")

    if args.csv:
        csv_path = Path(args.csv)
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        master.to_csv(csv_path, index=False)
        print(f"Wrote {csv_path}")

    active = master[master["active"] == True]  # noqa: E712
    retired = master[master["active"] == False]  # noqa: E712
    print(f"\nActive: {len(active)}  Retired (kept): {len(retired)}")
    print("Active tails:", ", ".join(f"N{n}" for n in active["n_number"]))
    if len(retired):
        print("Retired tails:", ", ".join(f"N{n}" for n in retired["n_number"]))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
