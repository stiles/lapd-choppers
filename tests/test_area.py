"""Area sanity checks for reference geography."""

from pathlib import Path

import geopandas as gpd

REFERENCE_DIR = Path(__file__).resolve().parents[1] / "data" / "reference"

# LAPD patrol divisions cover roughly the City of LA (~469–480 sq mi depending on source)
DIVISION_AREA_SQMI_MIN = 460
DIVISION_AREA_SQMI_MAX = 490


def test_lapd_divisions_total_area_about_478_sqmi():
    gdf = gpd.read_file(REFERENCE_DIR / "lapd_divisions.geojson")
    assert len(gdf) == 21
    assert "area_sqmi" in gdf.columns
    total = float(gdf["area_sqmi"].sum())
    assert DIVISION_AREA_SQMI_MIN <= total <= DIVISION_AREA_SQMI_MAX, (
        f"Expected division area ~478 sq mi, got {total:.2f}"
    )


def test_reporting_districts_lapd_only_count():
    gdf = gpd.read_file(REFERENCE_DIR / "lapd_reporting_districts.geojson")
    assert len(gdf) == 1191
    pd_only = gdf[gdf["agency"] == "PD"]
    assert len(pd_only) == 1135
