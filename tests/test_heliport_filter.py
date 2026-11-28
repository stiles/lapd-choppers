"""Heliport filter drops RD 119 and nothing else."""

from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point

from jobs.aggregate.spatial_join import (
    HELIPORT_REPORTING_DISTRICT,
    filter_heliport_district,
    load_reporting_districts,
)

REFERENCE_DIR = Path(__file__).resolve().parents[1] / "data" / "reference"


def _point_inside(geom, label: str) -> tuple[float, float]:
    """Return a lon/lat guaranteed inside geom (representative point)."""
    pt = geom.representative_point()
    assert geom.contains(pt), f"representative_point not inside {label}"
    return pt.x, pt.y


def test_heliport_filter_drops_rd_119_only():
    districts = load_reporting_districts()
    assert (districts["agency"] == "PD").all()

    rd_119 = districts[districts["repdist"] == HELIPORT_REPORTING_DISTRICT]
    assert len(rd_119) == 1

    other = districts[districts["repdist"] != HELIPORT_REPORTING_DISTRICT].iloc[0]

    lon_119, lat_119 = _point_inside(rd_119.geometry.iloc[0], "RD 119")
    lon_other, lat_other = _point_inside(other.geometry, f"RD {other.repdist}")

    points = gpd.GeoDataFrame(
        {
            "flight_id": ["f1", "f1"],
            "lon": [lon_119, lon_other],
            "lat": [lat_119, lat_other],
        },
        geometry=[Point(lon_119, lat_119), Point(lon_other, lat_other)],
        crs="EPSG:4326",
    )

    filtered = filter_heliport_district(points, exclude=True)
    assert len(filtered) == 1
    assert filtered.iloc[0]["lat"] == lat_other
    assert filtered.iloc[0]["lon"] == lon_other


def test_heliport_filter_can_be_disabled():
    districts = gpd.read_file(REFERENCE_DIR / "lapd_reporting_districts.geojson")
    rd_119 = districts[districts["repdist"] == HELIPORT_REPORTING_DISTRICT].iloc[0]
    lon, lat = _point_inside(rd_119.geometry, "RD 119")

    points = gpd.GeoDataFrame(
        {"flight_id": ["f1"], "lon": [lon], "lat": [lat]},
        geometry=[Point(lon, lat)],
        crs="EPSG:4326",
    )
    kept = filter_heliport_district(points, exclude=False)
    assert len(kept) == 1
