.PHONY: help aircraft capture-day normalize-day aggregate-day qa-day backfill clean setup \
	visualize daily install-daily uninstall-daily test

# Default target
help:
	@echo "LAPD Helicopters Archive - Make targets"
	@echo ""
	@echo "Setup:"
	@echo "  make setup           Install dependencies (uv sync)"
	@echo "  make hangar-update   Update FAA registry via Hangarbay"
	@echo "  make aircraft        Refresh FAA aircraft master"
	@echo "  make boundaries      Fetch all geographic boundaries"
	@echo "  make boundaries-lapd Fetch only LAPD boundaries"
	@echo "  make hexgrids        Generate H3 hexagon grids"
	@echo "  make install-daily   Install launchd job for daily capture"
	@echo ""
	@echo "Daily operations:"
	@echo "  make capture-day     Capture all tails for DATE (default: today)"
	@echo "  make normalize-day   Normalize raw → points & flights for DATE"
	@echo "  make normalize-month Normalize raw → points & flights for MONTH"
	@echo "  make normalize-all   Normalize all available data"
	@echo "  make aggregate-day   Build H3/divisions/etc for DATE"
	@echo "  make aggregate-month Build H3 and divisions for MONTH"
	@echo "  make aggregate-h3    Build only H3 aggregates for MONTH"
	@echo "  make aggregate-divisions Build only division aggregates for MONTH"
	@echo "  make qa-day          Run QA checks for DATE"
	@echo "  make qa-month        Run QA checks for MONTH"
	@echo "  make qa-summary      Run QA summary across all data"
	@echo "  make daily           Capture + normalize + aggregate + qa for yesterday"
	@echo ""
	@echo "Backfill:"
	@echo "  make backfill RANGE=2023-01-01..2023-03-31"
	@echo ""
	@echo "Utilities:"
	@echo "  make test            Run unit tests"
	@echo "  make clean           Remove temporary files"
	@echo "  make visualize       Generate choropleth maps for YEAR (default: 2025)"
	@echo ""
	@echo "Examples:"
	@echo "  make capture-day DATE=2024-06-30"
	@echo "  make backfill RANGE=2023-01-01..2023-12-31"
	@echo "  make visualize YEAR=2025"
	@echo "  make daily"

# Installation and setup
setup:
	uv sync
	mkdir -p data/{raw,processed,aggregates,reference}
	mkdir -p jobs/{capture,normalize,aggregate}
	mkdir -p logs
	@echo "✓ Setup complete. Set FLIGHTRADAR_API_KEY environment variable."

# Update FAA registry via Hangarbay (downloads to ~/.hangarbay/data)
hangar-update:
	@echo "Updating FAA aircraft registry via Hangarbay..."
	python -c "import hangarbay as hb; hb.load_data(force=True)"
	@echo "✓ Hangarbay data updated"

# Refresh LAPD aircraft master from Hangarbay
aircraft:
	@echo "Building aircraft master from Hangarbay..."
	python scripts/build_aircraft_master.py \
		--out data/reference/aircraft_master.json \
		--csv data/reference/aircraft_master.csv
	@echo "✓ Aircraft master updated"

# Fetch all geographic boundaries (one-time setup)
boundaries:
	python scripts/fetch_boundaries.py --out data/reference/
	@echo "✓ All boundaries fetched"

# Fetch only LAPD boundaries
boundaries-lapd:
	python scripts/fetch_boundaries.py --out data/reference/ --only lapd
	@echo "✓ LAPD boundaries fetched"

# Generate H3 hexagon grids
hexgrids:
	python scripts/make_h3_grids.py --boundaries data/reference/ --out data/reference/
	@echo "✓ H3 grids generated"

# Capture flights for a specific date (default: today)
DATE ?= $(shell date +%Y-%m-%d)
YESTERDAY ?= $(shell date -v-1d +%Y-%m-%d 2>/dev/null || date -d yesterday +%Y-%m-%d)
capture-day:
	@echo "Capturing flights for $(DATE)..."
	python jobs/capture/capture_flights.py --date $(DATE)

# Normalize raw data to points and flights
normalize-day:
	@echo "Normalizing data for $(DATE)..."
	python jobs/normalize/normalize_flights.py --date $(DATE)

# Normalize entire month
MONTH ?= $(shell date +%Y-%m)
normalize-month:
	@echo "Normalizing data for $(MONTH)..."
	python jobs/normalize/normalize_flights.py --month $(MONTH)

# Normalize all available data
normalize-all:
	@echo "Normalizing all data..."
	python jobs/normalize/normalize_flights.py --all

# Build all aggregates (Parquet only)
aggregate-month:
	@echo "Building aggregates for $(MONTH)..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --resolution 7 --divisions --reporting-districts --neighborhoods
	@echo "✓ Aggregates complete for $(MONTH)"

# Build all aggregates with GeoJSON export (for QGIS)
aggregate-month-geo:
	@echo "Building aggregates for $(MONTH) with GeoJSON export..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --resolution 7 --divisions --reporting-districts --neighborhoods --geojson
	@echo "✓ Aggregates complete for $(MONTH) (Parquet + GeoJSON)"

# Build day-level aggregates
aggregate-day:
	@echo "Building aggregates for $(DATE)..."
	python jobs/aggregate/spatial_join.py --date $(DATE) --resolution 7 --divisions --reporting-districts --neighborhoods
	@echo "✓ Aggregates complete for $(DATE)"

# Build only H3 aggregates
aggregate-h3:
	@echo "Building H3 aggregates for $(MONTH)..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --resolution 7
	@echo "✓ H3 aggregates complete"

# Build only H3 aggregates with GeoJSON
aggregate-h3-geo:
	@echo "Building H3 aggregates for $(MONTH) with GeoJSON export..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --resolution 7 --geojson
	@echo "✓ H3 aggregates complete (Parquet + GeoJSON)"

# Build only division aggregates
aggregate-divisions:
	@echo "Building division aggregates for $(MONTH)..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --divisions
	@echo "✓ Division aggregates complete"

# Build only division aggregates with GeoJSON
aggregate-divisions-geo:
	@echo "Building division aggregates for $(MONTH) with GeoJSON export..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --divisions --geojson
	@echo "✓ Division aggregates complete (Parquet + GeoJSON)"

# Build only reporting district aggregates
aggregate-reporting-districts:
	@echo "Building reporting district aggregates for $(MONTH)..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --reporting-districts
	@echo "✓ Reporting district aggregates complete"

# Build only reporting district aggregates with GeoJSON
aggregate-reporting-districts-geo:
	@echo "Building reporting district aggregates for $(MONTH) with GeoJSON export..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --reporting-districts --geojson
	@echo "✓ Reporting district aggregates complete (Parquet + GeoJSON)"

# Build year-level aggregates (all months combined)
YEAR ?= 2025
aggregate-year:
	@echo "Building year aggregates for $(YEAR)..."
	python jobs/aggregate/spatial_join.py --year $(YEAR) --resolution 7 --divisions --reporting-districts --neighborhoods
	@echo "✓ Year aggregates complete for $(YEAR)"

# Build year-level aggregates with GeoJSON export
aggregate-year-geo:
	@echo "Building year aggregates for $(YEAR) with GeoJSON export..."
	python jobs/aggregate/spatial_join.py --year $(YEAR) --resolution 7 --divisions --reporting-districts --neighborhoods --geojson
	@echo "✓ Year aggregates complete for $(YEAR) (Parquet + GeoJSON)"

# QA checks
qa-day:
	@echo "Running QA for $(DATE)..."
	python jobs/normalize/qa_flights.py --date $(DATE)

qa-month:
	@echo "Running QA for $(MONTH)..."
	python jobs/normalize/qa_flights.py --month $(MONTH)

qa-summary:
	@echo "Running QA summary..."
	python jobs/normalize/qa_flights.py --summary

# Capture + normalize + aggregate + qa for yesterday
daily:
	@echo "Running daily pipeline for $(YESTERDAY)..."
	$(MAKE) capture-day DATE=$(YESTERDAY)
	$(MAKE) normalize-day DATE=$(YESTERDAY)
	$(MAKE) aggregate-day DATE=$(YESTERDAY)
	$(MAKE) qa-day DATE=$(YESTERDAY)
	@echo "✓ Daily pipeline complete for $(YESTERDAY)"

# Install launchd agent (macOS) to run make daily at 2am local
install-daily:
	@mkdir -p "$(HOME)/Library/LaunchAgents"
	@sed "s|__REPO_ROOT__|$(CURDIR)|g; s|__HOME__|$(HOME)|g" \
		scripts/launchd/com.stiles.lapd-choppers.daily.plist \
		> "$(HOME)/Library/LaunchAgents/com.stiles.lapd-choppers.daily.plist"
	@mkdir -p "$(CURDIR)/logs"
	launchctl bootout "gui/$$(id -u)/com.stiles.lapd-choppers.daily" 2>/dev/null || true
	launchctl bootstrap "gui/$$(id -u)" "$(HOME)/Library/LaunchAgents/com.stiles.lapd-choppers.daily.plist"
	@echo "✓ Installed launchd job com.stiles.lapd-choppers.daily (2:00 AM local)"
	@echo "  Logs: $(CURDIR)/logs/daily.launchd.out.log"

uninstall-daily:
	launchctl bootout "gui/$$(id -u)/com.stiles.lapd-choppers.daily" 2>/dev/null || true
	rm -f "$(HOME)/Library/LaunchAgents/com.stiles.lapd-choppers.daily.plist"
	@echo "✓ Removed launchd job com.stiles.lapd-choppers.daily"

# Backfill historical data: RANGE=YYYY-MM-DD..YYYY-MM-DD
RANGE ?= 2023-01-01..2023-12-31
backfill:
	@echo "Backfilling range: $(RANGE)"
	@start=$${RANGE%%..*}; end=$${RANGE##*..}; \
		./scripts/batch_capture.sh "$$start" "$$end"

# Unit tests
test:
	python -m pytest tests/ -q

# Clean temporary files (not raw data)
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete
	find . -type f -name "*.pyo" -delete
	find . -type f -name "*~" -delete
	@echo "✓ Cleaned temporary files"

# Full pipeline for a single day
run-day: capture-day normalize-day aggregate-day qa-day
	@echo "✓ Pipeline complete for $(DATE)"

# Visualizations
PALETTE ?= YlOrRd
visualize:
	@echo "Generating choropleth maps for $(YEAR) with $(PALETTE) palette..."
	python scripts/plot_aggregates.py --year $(YEAR) --palette $(PALETTE)

visualize-layer:
	@echo "Generating map for $(LAYER) ($(YEAR)) with $(PALETTE) palette..."
	python scripts/plot_aggregates.py --year $(YEAR) --layer $(LAYER) --palette $(PALETTE)
