# LAPD helicopter archive — PLANNING.md

## Status and cleanup plan (Nov. 27, 2026)

Created using Anthropic Claude. Review and verify before relying on it or sharing it.

This section is the current plan. Everything below it is the original October 2025 plan, kept for reference; its phase statuses are out of date.

### Where things stand

| Stage | Covers | Notes |
|---|---|---|
| Raw capture | Jan. 1, 2024 to Nov. 25, 2026 | July 5–11, 2026 filled. Run by hand with `scripts/batch_capture.sh`; nothing is scheduled |
| Normalized parquet | Jan. 1, 2024 to Nov. 25, 2026 | April–Nov 2026 backlog closed Nov. 27 |
| Aggregates | 2024, 2025, 2026 (through Nov. 25), rebuilt evening Nov. 27, 2026 | After method fixes (PD-only RDs, time_delta order); California Albers areas; Oct. 2025 snapshot in `data/aggregates_2025_oct19_snapshot/` |
| Maps in `visuals/` | 2024–2026, rebuilt evening Nov. 27, 2026 | Match the post-method-fix aggregates |
| Aircraft master | Rebuilt Nov. 27, 2026 via Hangarbay | 17 active + 2 retired (N661PD, N662PD); new N233LA; N661PD still has no flights |

Done on Nov. 27, 2026: areas are measured in California Albers (EPSG:3310) instead of Web Mercator, and the stored areas in `data/reference/` are recomputed (commit `444be26`, branch `fix-area-projection`). Web Mercator overstated area by about 46%, so per-square-mile rates computed before the fix are about 31% too low. Ratios between areas are nearly unaffected.

### Moving to another machine

Git carries only code and `data/reference/`. Copy these by hand, since they are gitignored:

- `data/raw/` (8.9 GB), `data/processed/` (356 MB), `data/aggregates/`
- `logs/`: `batch_capture.sh` skips a date only when both the capture log and the raw folder exist, so without the logs it re-fetches and spends API credits
- `REPORTING.md`, `visuals/`, `notebooks/testing.ipynb`
- The three `*_COMPLETE.md` files and `batch_capture_resume.log`, if wanted

Don't copy `.venv/` or `notebooks/.venv/`; rebuild with `uv sync`. On the new machine, set `FLIGHTRADAR_API_KEY` and run `make hangar-update`, because the Hangarbay registry lives in `~/.hangarbay`, outside the repo. Install the daily job with `make install-daily` if this machine holds the raw archive.

### Plan

1. **Re-run 2025 with correct areas.**
   - [x] Merge `fix-area-projection`
   - [x] Copy `data/aggregates/` aside to keep the October 2025 snapshot (`data/aggregates_2025_oct19_snapshot/`)
   - [x] `make aggregate-year-geo YEAR=2025` and `make visualize YEAR=2025`
   - [x] Update the per-square-mile figures and the methodology note in `REPORTING.md`
   - [x] Re-upload the reference files to stilesdata.com; the hosted copies have the old areas
2. **Close the data gaps.**
   - [x] Capture July 5–11, 2026
   - [x] Delete the stray `2023-01-01` folders and log
   - [x] Normalize April 3, 2026 onward
   - [x] Build 2024 and 2026 aggregates
3. **Refresh the fleet list.**
   - [x] Rebuild the aircraft master against the current FAA registry (Hangarbay snapshot 2026-11-27)
   - [x] Decide how to handle N661PD and any tails added or retired since October 2025; keep retired tails for history
     - Added **N233LA** (icao24 `a214a0`, AS350B3, City of Los Angeles @ 555 Ramirez, cert 2025-04-03). Backfilled Apr 3, 2025–Nov 26, 2026: 898 flights, ~2,087 hours. 2025/2026 aggregates rebuilt.
     - Marked **N661PD** and **N662PD** inactive: both left LAPD; FAA now shows Registration Pending in Meaford, Ontario (status date 2026-04-22). Kept in master for history. N661PD still has 0 track files; N662PD has 244.
     - Excluded fixed-wing **N851EM** (Beech C-12C) at the same address
     - Capture now skips `active: false` tails
4. **Explain the 2026 volume jump** before any year-over-year claim. Raw track files: 4,460 for 2024, 7,944 for 2025, 10,271 for 2026 through Nov. 25.
   - [ ] Chart flights and hours per tail per month to separate more flying from better FR24 coverage
5. **Review the method in `jobs/aggregate/spatial_join.py`.**
   - [x] Filter the reporting district layer to LAPD explicitly. It includes 56 other agencies' areas (`agency == "OT"`), such as sheriff's stations, Long Beach and Simi Valley
   - [x] Compute `time_delta` before dropping points outside a layer. Today a flight that leaves and re-enters an area is credited up to 60 seconds for the gap
   - [x] Revisit the 60-second cap and the 4-second default for a flight's first point
     - Kept both: 60s caps telemetry dropouts / separate passes; 4s matches typical FR24 sample spacing for a flight's first point. Documented in `spatial_join.py`.
6. **Refactor the aggregator.** The join-and-aggregate block is repeated for hexes, divisions, reporting districts and neighborhoods.
   - [x] One function parameterized by layer, so method fixes land once (`join_and_aggregate`)
7. **Make the pipeline real.**
   - [x] Replace the `capture-day` and `backfill` stubs in the Makefile
   - [x] Add `aggregate-day` and `qa-day`, or drop `run-day`, which depends on them
   - [x] Add `make daily`: capture, normalize and aggregate for yesterday
   - [x] Schedule it with launchd on the machine that holds the raw archive (`make install-daily`)
8. **Clean house.**
   - [x] Move to `pyproject.toml` and `uv sync`
   - [x] Remove `notebooks/.venv` (618 MB) — already gone
   - [x] Delete the `*_COMPLETE.md` files and `jobs/normalize/NORMALIZATION_SUMMARY.md`
   - [x] Fix the README's reporting district counts (1,134 after filtering, 1,191 in the source layer)
   - [x] Add `area_sqmi` to `la_county_neighborhoods.geojson`, which predates the area calculation
   - [x] Stop tracking this file or remove it from `.gitignore`; it is currently both — removed `PLANNING.md` from `.gitignore` (file stays tracked)
9. **Add tests.**
   - [x] Area sanity: LAPD divisions total about 478 sq mi
   - [x] Normalize on a fixture flight
   - [x] Heliport filter drops RD 119 and nothing else
   - Also: `tests/test_time_delta.py` covers leave/re-enter gap crediting

Steps 1 to 3 and 5 to 9 are done. Aggregates and maps were rebuilt evening Nov. 27, 2026 after the method fixes. Step 4 (explain the 2026 volume jump) is still open before year-over-year claims.

---

## Guiding principles
- Build once, run forever. Prefer scheduled jobs over notebooks
- Keep IDs straight: N-number ↔ FAA unique_id ↔ icao24
- Partition early, validate often, document decisions
- Use the authorized FlightRadar24 key for primary collection and long-term storage
- Focus on aggregates for storytelling not individual addresses

## Project scope
**Goal**: a durable queryable archive of LAPD helicopter flights with fast rollups for maps and analysis.  
**Footprint**: greater Los Angeles with a bounding box around LA County for collection.  
**Time horizon**: start with 7 days then expand to multi-year via backfill and continuous capture.

## Data sources
- **Primary**: FlightRadar24 via pyfr24 (authorized API key "FLIGHTRADAR_API_KEY")
- **Reference**: FAA Releasable Aircraft master to maintain a clean current list of LAPD tails
- **Context (optional)**: LAPD divisions census tracts 311 or calls-for-service summaries for comparisons

## Roles and identifiers
- Aircraft master joins: `n_number` (tail) FAA `unique_id` `mode_s_code_hex` → `icao24`
- Flight track points: time series keyed by `flight_id`
- Spatial joins: H3 hex at res 8–9 plus LAPD division polygons

## Architecture sketch
```
repo/
  data/
    raw/                 # raw pulls by day and by tail
    processed/           # normalized parquet
    aggregates/          # H3 and division rollups
    reference/           # aircraft master boundaries
  jobs/
    capture/             # pyfr24 collectors
    normalize/           # raw → points / flights
    aggregate/           # points → H3/divisions
  notebooks/             # ad hoc QA only
  scripts/               # small CLIs
  Makefile
```

## Phases

### Phase 0 — preflight (COMPLETE)
All reference data captured and version controlled:
- 18 LAPD helicopters with clean `icao24` codes in `data/reference/aircraft_master.json`
- LAPD geographic boundaries (4 bureaus, 21 divisions, 1,191 reporting districts)
- Scripts: `fetch_lapd_boundaries.py`, `build_aircraft_master.py`

### Phase 1 — capture pipeline (✅ COMPLETE)

**Status**: Full year 2025 captured and normalized!
- ✅ 285 days (Jan 1 - Oct 12, 2025)
- ✅ 4,760 individual flights
- ✅ 6.35 million track points
- ✅ ~3% API credits used (very economical!)

**Completed:**
- [x] Build `capture_flights.py`: fetch individual flights by N-number for a date
- [x] Implement incremental logic: skip existing dates, resume on failure
- [x] Logging: `logs/capture/{YYYY-MM-DD}.jsonl` with API usage, point counts, errors
- [x] Batch capture script for date ranges
- [x] Partitioned storage: `data/raw/flights/{icao24}/{YYYY-MM-DD}/`
- [x] Normalize raw JSON → parquet:
  - `points`: time-series (flight_id, ts, lat, lon, alt, speed, heading) - 6.35M records
  - `flights`: per-flight stats (flight_id, icao24, start_ts, end_ts, duration_s, distance_km, bbox) - 4,760 flights
- [x] QA checks: completeness, gap detection, speed/altitude filters
- [x] Data quality: 645 flights skipped (<5 points or <60s duration)

**Key Stats:**
- 15 of 18 helicopters actively tracked
- 6,658 hours of total flight time
- 642,325 km total distance traveled
- Median flight: 34 minutes, 70 km
- Most active: N228LA (715 flights), September (771 flights)

**Next: Phase 2 - Spatial Analysis**
- [ ] Spatial join: points → H3 hex (res 8-9) + LAPD divisions
- [ ] Aggregate by hex/division/time: time_overhead_s, passes, unique_tails
- [ ] First visualizations: H3 heat layers

### Phase 2 — continuous capture
- **Daily scheduled job** (2am local): fetch yesterday's flights for all 18 helicopters
- **Smart filtering**: Check metadata first, only fetch active helicopters
- **Automatic pipeline**: capture → normalize → aggregate
- **Monitoring**: Daily completeness reports, credit usage tracking
- **Cost**: ~18 API calls/day (one per helicopter)

### Phase 3 — backfill and multi-year archive
- **Incremental approach**: Backfill in date windows (e.g., 30 days at a time)
- **Resume capability**: Track which dates/helicopters already exist
- **Credit budget**: Set daily/weekly limits, pause if floor is reached
- **Rolling backfill**: Oldest → newest, re-aggregate after each window
- **Example**: 1-year backfill = 18 helicopters × 365 days = 6,570 API calls (spread over weeks)

### Phase 4 — newsroom-ready outputs
- **H3 heat layers**: Time overhead per hex, quantized bins for visualization
- **Division rankings**: Top 10 by time overhead, night vs day share
- **"Week in the Air" tables**: Weekly summaries with flight counts, hours, top areas
- **Streak detection**: Consecutive-day overflight patterns per division
- **Static maps**: PNG embeds for quick publication
- **Vector tiles**: Interactive maps with TopoJSON or MVT format

## Storage design

**Economical capture strategy:**
- Track **individual flights** as atomic units (not daily aggregates)
- Police helicopters fly ad-hoc missions: ~10 sorties/day with different purposes
- Individual flights enable mission-level analysis: dwell time, response patterns, hover detection
- Can always aggregate up to daily/spatial rollups, but can't disaggregate

**Directory structure:**
```
data/
  raw/flights/{icao24}/{YYYY-MM-DD}/
    flight_{flight_id}.json              # Flight metadata from FR24
    flight_{flight_id}_tracks.json       # Position time-series
  processed/
    points/{year}/{month}/points.parquet # Normalized time-series
    flights/{year}/{month}/flights.parquet # Per-flight summaries
  aggregates/
    h3/{year}/{month}/h3.parquet         # Hex-level rollups
    divisions/{year}/{month}/divisions.parquet
  reference/
    aircraft_master.json                 # 18 helicopters
    lapd_divisions.geojson               # Spatial boundaries
logs/capture/{YYYY-MM-DD}.jsonl          # API call tracking
```

**Indexes**: Partition keys (icao24, year, month, date) for fast scans with DuckDB  
**Dedup**: Check if `{icao24}/{YYYY-MM-DD}/` partition exists before fetching  
**Resume**: Skip existing dates, log failures for retry

## Schemas

### aircraft_master
```
icao24, n_number, mfr, model, type, owner_name, owner_addr,
cert_issue, expiry, unique_id, updated_at
```

### flights
```
flight_id, icao24, start_ts, end_ts, duration_s, distance_km,
min_alt_agl, max_alt_agl, median_alt_agl, min_gs, max_gs, bbox, src
```

### points
```
flight_id, ts, lat, lon, alt_baro, alt_geom, groundspeed, heading, vert_rate, src
```

### spatial_agg_h3
```
h3, dt, passes, points, time_overhead_s,
median_alt_agl, night_passes, weekend_passes, unique_tails
```

### spatial_agg_division
```
division_id, dt, passes, time_overhead_s, unique_tails, median_alt_agl
```

## Visualizations
- **Heat surface**: H3 res 8–9 metric = time_overhead_s quantized bins
- **Division bars**: rank by time_overhead_s and night share
- **Streaks**: consecutive-day overflight streaks per division
- **Before/after**: compare periods around policy or crime shifts

## Credit and rate-limit strategy
- Budget credits per 24h window with a safety floor
- Exponential backoff on 429 or transient errors
- Prioritize capture first backfill second
- Emit per-job metrics: calls credits spent rows ingested

## Automation
Makefile targets:
```
make aircraft          # refresh FAA master
make capture-day       # capture all tails for a date
make normalize-day     # raw → points flights
make aggregate-day     # build H3 and divisions for a date
make qa-day            # completeness and anomaly checks
make backfill RANGE=2023-01-01..2023-03-31  # rolling backfill
```
Cron examples:
- Hourly capture for today’s date
- Nightly normalize aggregate qa
- Weekly aircraft refresh and diff

## QA and anomaly handling
- Drop points with impossible speeds or z-jumps log counts
- Flag flights with < N points or duration < M minutes
- Map-review outliers weekly add guardrails not hand edits

## Risks and mitigations
- **Coverage gaps**: quantify with completeness metrics show ranges
- **Tail churn**: snapshot FAA master weekly keep retired tails for history
- **Altitude ambiguity**: prefer AGL where possible disclose if baro-only
- **Boundary bias**: ensure bbox covers behavior outside LA that still affects residents

## Ethics
- Aggregate by hex and divisions
- Avoid pinpoint house-level hovers in public products
- Provide methodology notes with bins thresholds and smoothing choices

## Next steps

**Currently running:**
- Batch capture of full year 2025 (Jan 1 - Oct 12)
- 285 days × 18 helicopters = ~5,130 API calls
- ~3% credits used so far (very economical)

**Immediate next (once capture completes):**
1. Build normalization pipeline (`jobs/normalize/normalize_flights.py`):
   - Raw JSON → parquet (points table + flights table)
   - Calculate per-flight stats (duration, distance, bbox)
2. Build first spatial aggregations (H3 + divisions)
3. QA: completeness reports, gap detection, anomaly checks
4. Ship first H3 heat layer showing 2025 activity

**Future:**
- Backfill 2024 (~365 more days)
- Daily incremental capture (run each morning for yesterday)
- Automated normalization + aggregation pipeline
