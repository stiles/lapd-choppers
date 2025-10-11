.PHONY: help aircraft capture-day normalize-day aggregate-day qa-day backfill clean setup

# Default target
help:
	@echo "LAPD Helicopters Archive - Make targets"
	@echo ""
	@echo "Setup:"
	@echo "  make setup           Install dependencies"
	@echo "  make aircraft        Refresh FAA aircraft master"
	@echo "  make boundaries      Fetch LAPD geographic boundaries"
	@echo ""
	@echo "Daily operations:"
	@echo "  make capture-day     Capture all tails for DATE (default: today)"
	@echo "  make normalize-day   Normalize raw → points & flights for DATE"
	@echo "  make aggregate-day   Build H3 and divisions for DATE"
	@echo "  make qa-day          Run completeness and anomaly checks for DATE"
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

# Fetch LAPD geographic boundaries (one-time setup)
boundaries:
	python scripts/fetch_lapd_boundaries.py --out data/reference/
	@echo "✓ LAPD boundaries fetched"

# Capture flights for a specific date (default: today)
DATE ?= $(shell date +%Y-%m-%d)
capture-day:
	@echo "Capturing flights for $(DATE)..."
	@echo "TODO: Implement jobs/capture/capture_day.py"
	# python jobs/capture/capture_day.py --date $(DATE)

# Normalize raw data to points and flights
normalize-day:
	@echo "Normalizing data for $(DATE)..."
	@echo "TODO: Implement jobs/normalize/normalize_day.py"
	# python jobs/normalize/normalize_day.py --date $(DATE)

# Build H3 and division aggregates
aggregate-day:
	@echo "Building aggregates for $(DATE)..."
	@echo "TODO: Implement jobs/aggregate/aggregate_day.py"
	# python jobs/aggregate/aggregate_day.py --date $(DATE)

# QA checks
qa-day:
	@echo "Running QA for $(DATE)..."
	@echo "TODO: Implement jobs/qa/qa_day.py"
	# python jobs/qa/qa_day.py --date $(DATE)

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

