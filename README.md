# LAPD Helicopters Archive

A durable archive of LAPD helicopter flights using FlightRadar24 data.

## Quick Start

### Setup (one-time)

```bash
# Install dependencies
uv venv && source .venv/bin/activate
uv pip install -r requirements.txt

# Set API key
export FLIGHTRADAR_API_KEY="your-key-here"
```

### Capture flights

```bash
# Single date
python jobs/capture/capture_flights.py --date 2025-10-10

# Date range (batch)
./scripts/batch_capture.sh 2025-01-01 2025-10-12

# Single helicopter
python jobs/capture/capture_flights.py --date 2025-10-10 --only 230LA
```

Captured data goes to: `data/raw/flights/{icao24}/{YYYY-MM-DD}/`  
Logs go to: `logs/capture/{YYYY-MM-DD}.jsonl`

## Project structure

```
lapd-choppers/
├── data/
│   ├── raw/                 # Raw pulls by day and by tail (gitignored)
│   ├── processed/           # Normalized parquet (gitignored)
│   ├── aggregates/          # H3 and division rollups (gitignored)
│   └── reference/           # Aircraft master (version controlled)
├── jobs/
│   ├── capture/             # FlightRadar24 collectors
│   ├── normalize/           # raw → points / flights
│   └── aggregate/           # points → H3/divisions
├── scripts/                 # Small CLIs
│   └── build_aircraft_master.py
├── notebooks/               # Ad hoc QA only
├── requirements.txt
└── PLANNING.md              # Full architecture & roadmap
```

## Data sources

- **Primary**: FlightRadar24 via pyfr24 (authorized API)
- **Reference**: FAA Releasable Aircraft database (weekly refresh)
- **Context**: LAPD divisions, census tracts, 311 calls (optional)

## Key identifiers

- **N-number** (tail): FAA registration (e.g., N221LA)
- **icao24**: Mode-S code hex (e.g., a1e5b3)  
- **unique_id**: FAA unique identifier

The aircraft master maintains the canonical mapping between these IDs.

## Status

**Working:**
- Flight capture via FlightRadar24 API (pyfr24)
- 18 LAPD helicopters tracked
- Individual flight records (not daily aggregates)
- Partitioned storage by helicopter and date
- Incremental/resumable batch capture
- Detailed logging with point counts

**Data captured (2025):**
- Jan 1 - Oct 12: ~285 days
- ~5,000+ individual flights
- Millions of track points
- ~3% API credits used

**Next:**
- Normalize raw JSON → parquet (points & flights tables)
- Spatial joins (H3 hex + LAPD divisions)
- Aggregate by division/time period
- Visualizations

## Storage Design

**Economical capture strategy:**
- Track **individual flights** (not daily aggregates) for mission-level analysis
- Partition by `icao24` and date to enable incremental collection
- Skip dates that already exist → never re-fetch
- Log all API calls for credit tracking

**Directory structure:**
```
data/
  raw/
    flights/{icao24}/{YYYY-MM-DD}/
      flight_{flight_id}.json          # Flight metadata
      flight_{flight_id}_tracks.json   # Position time-series
  processed/
    points/{year}/{month}/             # Normalized time-series (parquet)
    flights/{year}/{month}/            # Per-flight summaries (parquet)
  aggregates/
    h3/{year}/{month}/                 # Hex-level rollups
    divisions/{year}/{month}/          # Division-level rollups
  reference/
    aircraft_master.json               # 18 LAPD helicopters
    lapd_divisions.geojson             # Spatial boundaries
logs/
  capture/{YYYY-MM-DD}.jsonl           # API usage tracking
```

## Reference Data

Stored in `data/reference/` (version controlled):

- **aircraft_master.json** - 18 LAPD helicopters with N-numbers and icao24 codes
- **lapd_divisions.geojson** - 21 LAPD patrol divisions
- **lapd_bureaus.geojson** - 4 LAPD bureaus
- **lapd_reporting_districts.geojson** - 1,191 reporting districts

To refresh (rare):
```bash
python scripts/convert_archive_aircraft.py          # Aircraft master
python scripts/fetch_lapd_boundaries.py --out data/reference/  # Boundaries
```

## Ethics & Privacy

- Aggregate by hex and divisions — avoid house-level granularity
- Provide methodology notes with bins, thresholds, and smoothing
- Focus on time-overhead patterns, not individual addresses

## License

See [LICENSE](LICENSE) for details.
