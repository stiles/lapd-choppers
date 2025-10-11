# LAPD Helicopters Archive

A durable, queryable archive of LAPD helicopter flights using FlightRadar24 data. Build once, run forever.

## Quick Start

### 1. Install dependencies
```bash
pip install -r requirements.txt
```

### 2. Set up FlightRadar24 API key
```bash
export FLIGHTRADAR_API_KEY="your-key-here"
```

Or create a `.env` file:
```
FLIGHTRADAR_API_KEY=your-key-here
```

### 3. Build reference data ✅ (Already complete!)

**Aircraft master** (18 helicopters with clean icao24 codes):
```bash
python scripts/convert_archive_aircraft.py
```

**LAPD geographic boundaries** (bureaus, divisions, reporting districts):
```bash
python scripts/fetch_lapd_boundaries.py --out data/reference/
```

Both reference datasets are already in `data/reference/` and version controlled.

## Project Structure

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

## Data Sources

- **Primary**: FlightRadar24 via pyfr24 (authorized API)
- **Reference**: FAA Releasable Aircraft database (weekly refresh)
- **Context**: LAPD divisions, census tracts, 311 calls (optional)

## Key Identifiers

- **N-number** (tail): FAA registration (e.g., N221LA)
- **icao24**: Mode-S code hex (e.g., a1e5b3)  
- **unique_id**: FAA unique identifier

The aircraft master maintains the canonical mapping between these IDs.

## Development Phases

### ✅ Phase 0 — Preflight (Complete!)
- [x] Repository structure & .gitignore
- [x] Dependencies (requirements.txt)
- [x] Aircraft master: 18 LAPD helicopters with clean icao24 codes
- [x] LAPD boundaries: bureaus, divisions, reporting districts
- [x] Scripts: `convert_archive_aircraft.py`, `fetch_lapd_boundaries.py`, `build_aircraft_master.py`

### 🚧 Phase 1 — Proof of Concept (7 days) — In Progress
**Goal**: Individual flight tracking for economical API usage

- [ ] Capture script: fetch flights by icao24/date with pyfr24
- [ ] Partitioned storage: `data/raw/flights/{icao24}/{YYYY-MM-DD}/`
- [ ] Incremental logic: skip existing dates, resume on failure
- [ ] Logging: track API calls, credits, errors per day
- [ ] Normalize: points table (time-series) + flights table (per-flight stats)
- [ ] QA: completeness, gap detection, speed/alt filters
- [ ] First spatial aggregations: H3 hex + divisions

**Deliverable**: 7-day archive for all 18 helicopters (~126 API calls)

### 🔜 Phase 2 — Continuous Capture
- [ ] Daily scheduled job (2am, fetch yesterday)
- [ ] Only fetch active helicopters (check metadata first)
- [ ] Automatic normalization & aggregation pipeline
- [ ] Weekly summary reports

### 🔜 Phase 3 — Backfill & Multi-year Archive
- [ ] Incremental backfill (rolling date windows)
- [ ] Credit budget management
- [ ] Resume capability for interrupted backfills
- [ ] Historical aggregations

### 🔜 Phase 4 — Newsroom-ready Outputs
- [ ] H3 heat layers (time overhead per hex)
- [ ] Division rankings (time overhead, night share)
- [ ] "Week in the Air" summary tables
- [ ] Static maps for embeds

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

## Scripts

### `build_aircraft_master.py`
Fetch FAA database and build canonical LAPD helicopter list.

```bash
python scripts/build_aircraft_master.py --out data/reference/aircraft_master.json
```

**Output schema:**
- `icao24`, `n_number`, `mfr`, `model`, `type`, `year_mfr`
- `owner_name`, `owner_addr`, `cert_issue`, `expiry`, `unique_id`
- `updated_at`

**Frequency**: Run weekly to track tail churn. Keep dated snapshots for history.

### `fetch_lapd_boundaries.py`
Download LAPD geographic boundaries from ArcGIS REST services.

```bash
python scripts/fetch_lapd_boundaries.py --out data/reference/
```

**Fetches:**
- **Bureaus** (4 regions: Central, South, West, Valley)
- **Divisions** (21 patrol areas)
- **Reporting Districts** (~1,200 smallest units)

**Output**: GeoJSON files in EPSG:4326 (WGS84) for spatial joins with flight tracks.

**Frequency**: One-time setup (boundaries rarely change).

## Ethics & Privacy

- Aggregate by hex and divisions — avoid house-level granularity
- Provide methodology notes with bins, thresholds, and smoothing
- Focus on time-overhead patterns, not individual addresses

## License

See [LICENSE](LICENSE) for details.
