"""Normalize a fixture flight into points + flight stats."""

from pathlib import Path

from jobs.normalize.normalize_flights import process_flight

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "flight_ok"
FLIGHT_FILE = FIXTURE_DIR / "flight_3fea782c.json"
ICAO24 = "a2097b"
DATE_STR = "2026-05-28"


def test_normalize_fixture_flight():
    assert FLIGHT_FILE.exists()
    result = process_flight(ICAO24, DATE_STR, FLIGHT_FILE)
    assert result is not None

    points, stats = result
    assert len(points) >= 5
    assert stats.icao24 == ICAO24
    assert stats.flight_id == "3fea782c"
    assert stats.duration_s >= 60
    assert stats.num_points_filtered == len(points)
    assert stats.distance_km > 0

    # Points carry expected columns and coordinates in LA area
    sample = points[0]
    assert sample["flight_id"] == "3fea782c"
    assert sample["icao24"] == ICAO24
    assert 33.5 < sample["lat"] < 34.5
    assert -119.0 < sample["lon"] < -117.5
