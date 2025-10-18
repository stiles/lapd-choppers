# Normalization Complete - Summary

**Date**: October 18, 2025  
**Status**: ✅ Phase 1 Complete

---

## What Was Built

### Scripts Created

1. **`jobs/normalize/normalize_flights.py`** (439 lines)
   - Converts raw FlightRadar24 JSON → Parquet tables
   - Creates `points` table (time-series position data)
   - Creates `flights` table (per-flight summaries)
   - Calculates distance, duration, altitude/speed stats
   - Quality filters: invalid coords, excessive speed/altitude
   - Rejects flights with <5 points or <60s duration
   - Partitioned output by year/month

2. **`jobs/normalize/qa_flights.py`** (253 lines)
   - Completeness checks (which dates/helicopters)
   - Anomaly detection (speed, altitude, duration outliers)
   - Overall summary statistics
   - Per-month detailed reports

3. **`jobs/normalize/README.md`**
   - Usage documentation
   - Schema definitions
   - Quality thresholds
   - Partitioning strategy

4. **Makefile targets**
   - `make normalize-day DATE=YYYY-MM-DD`
   - `make normalize-month MONTH=YYYY-MM`
   - `make normalize-all`
   - `make qa-month MONTH=YYYY-MM`
   - `make qa-summary`

---

## Data Processed

### Input (Raw JSON)
- **285 dates** (Jan 1 - Oct 12, 2025)
- **18 helicopters** tracked
- **~10,500 JSON files** (flight metadata + tracks)
- Stored in: `data/raw/flights/{icao24}/{YYYY-MM-DD}/`

### Output (Parquet)
- **550 Parquet files** created
- **126 MB** points table (6.35M records)
- **5.1 MB** flights table (4,760 records)
- Stored in: `data/processed/points/{year}/{month}/` and `data/processed/flights/{year}/{month}/`

### Quality Control
- **4,760 flights** accepted
- **645 flights** rejected (13.5%)
  - 470 flights: <5 valid points
  - 175 flights: <60 seconds duration
- **6.35 million** track points normalized

---

## Key Statistics

### Overall Totals
- **6,658 hours** of flight time (277 days)
- **642,325 km** total distance (15x Earth circumference!)
- **15 of 18** helicopters actively tracked

### Per Flight (Median)
- **Duration**: 34.2 minutes
- **Distance**: 69.8 km
- **Altitude**: 1,042 ft AGL
- **Speed**: 72 knots

### Top Performers

**Most Active Helicopters (by flights):**
1. N228LA - 715 flights, 393 hours
2. N665PD - 712 flights, 459 hours
3. N668PD - 511 flights, 521 hours
4. N223LA - 439 flights, 655 hours
5. N221LA - 413 flights, 546 hours

**Most Active Months:**
1. August - 754 flights, 1,301 hours
2. September - 771 flights, 1,200 hours
3. July - 560 flights, 631 hours

### Missing Helicopters (Low/No Activity)
- N226LA (a1f846) - 138 flights
- N661PD (a8b939) - minimal activity
- N662PD (a8bcf0) - minimal activity
- N913WB (aca3c6) - minimal activity

---

## Quality Anomalies Detected

### Speed Outliers
- 7 flights exceeded 150 knots
- Max speed: 200 knots (N21844, N223LA)
- Likely emergency responses or pursuit situations

### Duration Outliers
- **Short flights** (<5 min): 70 flights
  - Possible training, repositioning, or aborted missions
- **Long flights** (>4 hours): 36 flights
  - Extended surveillance or multi-mission sorties

### Altitude Outliers
- No flights exceeded 10,000 ft in most months
- Max altitude: 18,364 ft (likely mountainous terrain or special mission)

---

## Schema Details

### Points Table (6.35M records)
```
flight_id            str      # FlightRadar24 flight ID
icao24               str      # Mode-S transponder code
timestamp            datetime # UTC timestamp
lat                  float    # Latitude (degrees)
lon                  float    # Longitude (degrees)
altitude_ft          int      # Altitude (feet above sea level)
groundspeed_kts      int      # Ground speed (knots)
vertical_speed_fpm   int      # Vertical speed (feet per minute)
heading_deg          int      # Heading (degrees, 0-359)
squawk               str      # Transponder squawk code
callsign             str      # Aircraft callsign
source               str      # Data source (ADSB, MLAT, etc.)
```

### Flights Table (4,760 records)
```
flight_id            str      # FlightRadar24 flight ID
icao24               str      # Mode-S transponder code
n_number             str      # FAA N-number (tail)
callsign             str      # Aircraft callsign
aircraft_type        str      # Aircraft type code
first_seen           datetime # First track point
last_seen            datetime # Last track point
takeoff              datetime # Declared takeoff time
landed               datetime # Declared landing time
duration_s           float    # Flight duration (seconds)
min_lat, max_lat     float    # Bounding box
min_lon, max_lon     float    # Bounding box
min_alt, max_alt     float    # Altitude range (feet)
median_alt           float    # Median altitude (feet)
min_speed, max_speed float    # Speed range (knots)
median_speed         float    # Median speed (knots)
distance_km          float    # Total distance traveled (km)
num_points           int      # Total track points
num_points_filtered  int      # Valid track points
sources              str      # Data sources (comma-separated)
flight_ended         bool     # Flight completed
src                  str      # Data source ("flightradar24")
```

---

## Performance

### Processing Speed
- **Total time**: ~37 seconds for all 285 days
- **Rate**: ~129 flights/second
- **Throughput**: ~172,000 points/second

### Storage Efficiency
- **Raw JSON**: ~3.2 GB (estimated)
- **Parquet**: 131 MB (96% reduction!)
- **Compression**: Snappy (fast read/write)

---

## Next Steps: Phase 2 - Spatial Analysis

Now that we have clean normalized data, the next phase is spatial analysis:

1. **H3 Hexagonal Binning**
   - Assign each point to H3 hex (resolution 8-9)
   - Calculate time overhead per hex
   - Identify hot spots

2. **LAPD Division Joins**
   - Map points to LAPD divisions
   - Aggregate by division and time period
   - Compare patrol patterns across areas

3. **Aggregation Tables**
   - `h3_agg`: hex-level rollups (passes, duration, altitude)
   - `division_agg`: division-level rollups
   - Daily, weekly, monthly views

4. **Visualizations**
   - H3 heat maps (time overhead)
   - Division bar charts (ranked by activity)
   - Time series (daily activity trends)
   - Before/after comparisons

---

## Files Created

```
jobs/normalize/
├── normalize_flights.py          # Main normalization script
├── qa_flights.py                 # QA and statistics
├── README.md                     # Documentation
└── NORMALIZATION_SUMMARY.md      # This file

data/processed/
├── points/
│   └── 2025/
│       ├── 01/ ... 10/           # 275 parquet files (126 MB)
└── flights/
    └── 2025/
        ├── 01/ ... 10/           # 275 parquet files (5.1 MB)

logs/normalize/
├── 2025-10-18.log                # Today's normalization log
└── full_normalization_*.log      # Full run log
```

---

## Usage Examples

```bash
# Process a single date
python jobs/normalize/normalize_flights.py --date 2025-09-15

# Process entire month
python jobs/normalize/normalize_flights.py --month 2025-09

# Process everything
python jobs/normalize/normalize_flights.py --all

# Check completeness for a month
python jobs/normalize/qa_flights.py --month 2025-09

# Get overall summary
python jobs/normalize/qa_flights.py --summary

# Use Makefile shortcuts
make normalize-day DATE=2025-09-15
make normalize-month MONTH=2025-09
make normalize-all
make qa-month MONTH=2025-09
make qa-summary
```

---

## Acknowledgments

Data source: FlightRadar24 (via authorized API access)  
Aircraft reference: FAA Releasable Aircraft Database  
Tools: Python, Pandas, PyArrow, Parquet

---

**✅ Phase 1 Complete!**  
Ready for spatial analysis and visualization.

