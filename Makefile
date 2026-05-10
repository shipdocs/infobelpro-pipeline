.PHONY: run down clean test init download ingest match summary fake-data lint typecheck fmt

# Full pipeline
run: init download ingest match summary

# Start ClickHouse and wait for it
init:
	docker compose up -d
	@echo "Waiting for ClickHouse..."
	@for i in $$(seq 1 30); do \
		if curl -s http://localhost:8123/ping > /dev/null 2>&1; then \
			echo "ClickHouse ready"; \
			exit 0; \
		fi; \
		sleep 1; \
	done; \
	echo "ClickHouse failed to start"; exit 1

# Download Overture data
download:
	uv run python -m infobel_pipeline.download

# Generate synthetic input data for local smoke tests only
fake-data:
	uv run python scripts/generate_fake_input.py

# Ingest parquet + parse addresses + normalize
ingest:
	uv run python -m infobel_pipeline.ingest

# Run matching pipeline
match:
	uv run python -m infobel_pipeline.match

# Print summary
summary:
	uv run python -m infobel_pipeline.summary

# Stop
down:
	docker compose down

# Clean everything
clean: down
	docker volume rm pyton_clickhouse-data 2>/dev/null || true
	rm -f data/overture_places.parquet data/overture_addresses.parquet data/overture_buildings.parquet data/overture_places_raw.parquet data/overture_addresses_raw.parquet data/overture_buildings_raw.parquet

# Run tests
test:
	uv run pytest tests/ -v

# Linting and type checking
lint:
	uv run ruff check src tests scripts
	uv run ruff format --check src tests scripts

typecheck:
	uv run mypy src

fmt:
	uv run ruff format src tests scripts
	uv run ruff check --fix src tests scripts
