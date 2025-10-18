.PHONY: help aircraft capture-day normalize-day aggregate-day qa-day backfill clean setup

# Default target
help:
	@echo "LAPD Helicopters Archive - Make targets"
	@echo ""
	@echo "Setup:"
	@echo "  make setup           Install dependencies"
	@echo "  make aircraft        Refresh FAA aircraft master"
	@echo "  make boundaries      Fetch all geographic boundaries"
	@echo "  make boundaries-lapd Fetch only LAPD boundaries"
	@echo "  make hexgrids        Generate H3 hexagon grids"
	@echo ""
	@echo "Daily operations:"
	@echo "  make capture-day     Capture all tails for DATE (default: today)"
	@echo "  make normalize-day   Normalize raw → points & flights for DATE"
	@echo "  make normalize-month Normalize raw → points & flights for MONTH"
	@echo "  make normalize-all   Normalize all available data"
	@echo "  make aggregate-month Build H3 and divisions for MONTH"
	@echo "  make aggregate-h3    Build only H3 aggregates for MONTH"
	@echo "  make aggregate-divisions Build only division aggregates for MONTH"
	@echo "  make qa-month        Run QA checks for MONTH"
	@echo "  make qa-summary      Run QA summary across all data"
	@echo ""
	@echo "Backfill:"
	@echo "  make backfill RANGE=2023-01-01..2023-03-31"
	@echo ""
	@echo "Utilities:"
	@echo "  make clean           Remove temporary files"
	@echo ""
	@echo "Examples:"
	@echo "  make capture-day DATE=2024-06-30"
	@echo "  make backfill RANGE=2023-01-01..2023-12-31"

# Installation and setup
setup:
	pip install -r requirements.txt
	mkdir -p data/{raw,processed,aggregates,reference}
	mkdir -p jobs/{capture,normalize,aggregate}
	mkdir -p logs
	@echo "✓ Setup complete. Set FLIGHTRADAR_API_KEY environment variable."

# Refresh FAA aircraft master
aircraft:
	@echo "Downloading FAA database (~67MB)..."
	curl -# -o /tmp/ReleasableAircraft.zip https://registry.faa.gov/database/ReleasableAircraft.zip
	python scripts/build_aircraft_master.py \
		--zip /tmp/ReleasableAircraft.zip \
		--out data/reference/aircraft_master.json \
		--csv data/reference/aircraft_master.csv
	rm /tmp/ReleasableAircraft.zip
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
capture-day:
	@echo "Capturing flights for $(DATE)..."
	@echo "TODO: Implement jobs/capture/capture_day.py"
	# python jobs/capture/capture_day.py --date $(DATE)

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

# Build H3 and division aggregates
aggregate-month:
	@echo "Building aggregates for $(MONTH)..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --resolution 7 --divisions
	@echo "✓ Aggregates complete for $(MONTH)"

# Build only H3 aggregates
aggregate-h3:
	@echo "Building H3 aggregates for $(MONTH)..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --resolution 7
	@echo "✓ H3 aggregates complete"

# Build only division aggregates
aggregate-divisions:
	@echo "Building division aggregates for $(MONTH)..."
	python jobs/aggregate/spatial_join.py --month $(MONTH) --divisions
	@echo "✓ Division aggregates complete"

# QA checks
qa-month:
	@echo "Running QA for $(MONTH)..."
	python jobs/normalize/qa_flights.py --month $(MONTH)

qa-summary:
	@echo "Running QA summary..."
	python jobs/normalize/qa_flights.py --summary

# Backfill historical data
RANGE ?= 2023-01-01..2023-12-31
backfill:
	@echo "Backfilling range: $(RANGE)"
	@echo "TODO: Implement jobs/capture/backfill.py"
	# python jobs/capture/backfill.py --range $(RANGE)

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

