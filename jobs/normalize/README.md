# Flight Data Normalization

Converts raw FlightRadar24 JSON to clean parquet tables.

## Output Tables

### Points Table
Time-series position data for every flight:
- `flight_id`, `icao24`, `timestamp`
- `lat`, `lon`, `altitude_ft`
- `groundspeed_kts`, `vertical_speed_fpm`, `heading_deg`
- `squawk`, `callsign`, `source` (ADSB/MLAT/etc)

Location: `data/processed/points/{year}/{month}/points_{date}.parquet`

### Flights Table
Per-flight summaries with statistics:
- `flight_id`, `icao24`, `n_number`, `callsign`
- `first_seen`, `last_seen`, `takeoff`, `landed`, `duration_s`
- `min_lat`, `max_lat`, `min_lon`, `max_lon` (bounding box)
- `min_alt`, `max_alt`, `median_alt`
- `min_speed`, `max_speed`, `median_speed`
- `distance_km`, `num_points`, `sources`, `flight_ended`

Location: `data/processed/flights/{year}/{month}/flights_{date}.parquet`

## Usage

```bash
# Normalize single date
python jobs/normalize/normalize_flights.py --date 2025-01-01

# Normalize entire month
python jobs/normalize/normalize_flights.py --month 2025-01

# Normalize all available data
python jobs/normalize/normalize_flights.py --all
```

## Quality Assurance

```bash
# Check completeness and anomalies for a month
python jobs/normalize/qa_flights.py --month 2025-01

# Overall summary across all data
python jobs/normalize/qa_flights.py --summary
```

## Data Quality Filters

Tracks are filtered for:
- **Invalid coordinates**: lat/lon out of range
- **Invalid speed**: > 200 knots (excessive for helicopters)
- **Invalid altitude**: > 20,000 ft or < -500 ft
- **Missing timestamps**: points without time data

Flights are rejected if:
- **Too few points**: < 5 valid track points
- **Too short**: < 60 seconds duration

## Partitioning Strategy

Data is partitioned by year/month for efficient queries:
```
data/processed/
  points/
    2025/
      01/
        points_2025-01-01.parquet
        points_2025-01-02.parquet
        ...
      02/
        points_2025-02-01.parquet
        ...
  flights/
    2025/
      01/
        flights_2025-01-01.parquet
        flights_2025-01-02.parquet
        ...
```

This enables:
- Fast monthly aggregations
- Incremental processing (one date at a time)
- DuckDB partition pruning for efficient queries

## Logs

Normalization logs: `logs/normalize/{date}.log`
- Processing progress
- Skipped/invalid flights
- QA statistics

