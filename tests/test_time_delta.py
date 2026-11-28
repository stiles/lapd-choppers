"""time_delta is computed on the full track before layer filtering."""

from datetime import datetime, timedelta, timezone

import geopandas as gpd
import pandas as pd
from shapely.geometry import box

from jobs.aggregate.spatial_join import (
    TIME_DELTA_CAP_S,
    TIME_DELTA_FIRST_POINT_S,
    add_time_delta,
    join_and_aggregate,
)


def _points(rows: list[dict]) -> gpd.GeoDataFrame:
    df = pd.DataFrame(rows)
    gdf = gpd.GeoDataFrame(
        df,
        geometry=gpd.points_from_xy(df.lon, df.lat),
        crs="EPSG:4326",
    )
    gdf["timestamp"] = pd.to_datetime(gdf["timestamp"], utc=True)
    return gdf


def test_leave_and_reenter_does_not_credit_gap():
    """
    Flight visits cell A, leaves for 45s, then returns to A.

    After the fix, the re-entry point's delta is the short sample gap from the
    off-cell point (~5s), not the 45s gap back to the previous in-cell point
    (which the old code would clip to 60s and credit to A).
    """
    t0 = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    rows = [
        # in A
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0, "lon": 0.5, "lat": 0.5,
         "altitude_ft": 500, "groundspeed_kts": 60},
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=5), "lon": 0.5, "lat": 0.5,
         "altitude_ft": 500, "groundspeed_kts": 60},
        # outside A for 45s
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=10), "lon": 2.0, "lat": 2.0,
         "altitude_ft": 500, "groundspeed_kts": 60},
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=55), "lon": 2.0, "lat": 2.0,
         "altitude_ft": 500, "groundspeed_kts": 60},
        # back in A
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=60), "lon": 0.5, "lat": 0.5,
         "altitude_ft": 500, "groundspeed_kts": 60},
    ]
    points = add_time_delta(_points(rows))

    layer = gpd.GeoDataFrame(
        {"cell_id": ["A"], "area_sqmi": [1.0]},
        geometry=[box(0, 0, 1, 1)],
        crs="EPSG:4326",
    )

    agg = join_and_aggregate(
        points,
        layer,
        layer_cols=["cell_id"],
        group_cols=["cell_id"],
        output_id_cols=["cell_id"],
        layer_label="cells",
    )

    # Expected deltas in A: first point 4s + 5s + 5s (from outside→A) = 14s
    # Old bug would have given first 4 + 5 + min(50,60)=60 → 69s
    assert len(agg) == 1
    assert agg.iloc[0]["time_overhead_s"] == TIME_DELTA_FIRST_POINT_S + 5 + 5


def test_first_point_default_and_cap():
    t0 = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    rows = [
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0, "lon": 0, "lat": 0,
         "altitude_ft": 1, "groundspeed_kts": 1},
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=120), "lon": 0, "lat": 0,
         "altitude_ft": 1, "groundspeed_kts": 1},
    ]
    points = add_time_delta(_points(rows))
    assert points.iloc[0]["time_delta"] == TIME_DELTA_FIRST_POINT_S
    assert points.iloc[1]["time_delta"] == TIME_DELTA_CAP_S


def test_drop_after_delta_keeps_short_gap():
    """
    Same stitching bug as heliport filter-before-delta: dropping mid-track
    points after add_time_delta keeps the short sample gap; dropping before
    credits the long gap (capped) to the next kept point.
    """
    t0 = datetime(2025, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    rows = [
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0, "lon": 2.0, "lat": 2.0,
         "altitude_ft": 500, "groundspeed_kts": 60},
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=5), "lon": 0.5, "lat": 0.5,
         "altitude_ft": 500, "groundspeed_kts": 60},
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=50), "lon": 0.5, "lat": 0.5,
         "altitude_ft": 500, "groundspeed_kts": 60},
        {"flight_id": "f1", "icao24": "abc", "timestamp": t0 + timedelta(seconds=55), "lon": 2.0, "lat": 2.0,
         "altitude_ft": 500, "groundspeed_kts": 60},
    ]
    full = add_time_delta(_points(rows))
    kept = full[(full.lon != 0.5) | (full.lat != 0.5)].copy()
    assert list(kept["time_delta"]) == [TIME_DELTA_FIRST_POINT_S, 5.0]

    wrong_base = _points(rows)
    wrong_base = wrong_base[(wrong_base.lon != 0.5) | (wrong_base.lat != 0.5)].copy()
    wrong = add_time_delta(wrong_base)
    assert wrong.iloc[1]["time_delta"] == 55.0
    assert wrong.iloc[1]["time_delta"] <= TIME_DELTA_CAP_S
