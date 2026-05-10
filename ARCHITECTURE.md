# Architecture — InfobelPro Matching Pipeline

## Overview

A self-contained, local-first pipeline that ingests Belgian company records, downloads Overture Maps open data for the Mons/Soignies area, and matches firms to Overture Places (with an Address fallback) using deterministic fuzzy scoring.

## Pipeline Flow

```
┌─────────────────────────────────────────────────────────────────────────┐
│                           INPUT LAYER                                   │
│  data/infobelpro_firms_mons.parquet  +  Overture Maps (S3 via CLI)      │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         PROCESSING LAYER                                │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────────────────┐  │
│  │  download    │    │   ingest     │    │         match            │  │
│  │  (CLI +      │───>│  (polars)    │───>│   (rapidfuzz + rules)    │  │
│  │   DuckDB)    │    │              │    │                          │  │
│  └──────────────┘    └──────────────┘    └──────────────────────────┘  │
│         │                   │                       │                   │
│         ▼                   ▼                       ▼                   │
│  ┌─────────────────────────────────────────────────────────────────┐   │
│  │                    ClickHouse (Docker)                           │   │
│  │  infobel.firms_raw  |  overture_places  |  overture_addresses   │   │
│  │  infobel.firm_matches (output with confidence + score breakdown) │   │
│  └─────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         OUTPUT LAYER                                    │
│  SQL queries  +  summary.py  +  scripts/inspect_matches.py               │
└─────────────────────────────────────────────────────────────────────────┘
```

## Module Responsibilities

| Module | Purpose | Key Dependencies |
|--------|---------|-----------------|
| `db.py` | ClickHouse connection factory | `clickhouse-connect` |
| `download.py` | Overture data fetch, GeoParquet processing, CH load | `overturemaps` CLI, DuckDB, Polars |
| `ingest.py` | Parquet → parsed addresses + normalized names → CH | Polars |
| `normalize.py` | Belgian address parser + company name normalizer | stdlib (`re`, `unicodedata`) |
| `match.py` | Core matching engine: blocking, scoring, tiers, NACE tiebreaker, fallback | `rapidfuzz` |
| `summary.py` | Post-run reporting from CH | `clickhouse-connect` |
| `__main__.py` | Entry point for `python -m infobel_pipeline` | stdlib |

## Data Flow Detail

### 1. Download (`download.py`)
- Uses `overturemaps` CLI with pinned release (`2026-03-18.0`) for reproducibility
- Bbox-filtered download: `3.79,50.31,4.26,50.76`
- DuckDB + spatial extension extracts geometry (lon/lat) from GeoParquet
- Uses parameterized queries (`read_parquet(?)`) for SQL safety
- Caches raw and processed parquet files in `data/`
- Pre-parses Overture place addresses into `parsed_street`, `parsed_house_number`, and `address_parse_quality` before loading ClickHouse
- Loads places + addresses into ClickHouse
- Buildings can be cached with `DOWNLOAD_BUILDINGS=1`; they are not loaded because the current matcher does not use them

### 2. Ingest (`ingest.py`)
- Reads `infobelpro_firms_mons.parquet`
- Parses freeform Belgian addresses into: street, house_number, postcode, city
- Stores `address_parse_quality` so parse failures are queryable and visible in summaries
- Normalizes company names (strips legal suffixes, removes accents, lowercases)
- Inserts enriched records into `infobel.firms_raw`

### 3. Match (`match.py`)
- **Blocking**: postcode → candidate pools from `overture_places` and `overture_addresses`
- **Filtering**: candidates must show address signal (street score ≥70 or house number match) OR exceptional name match (≥95) with postcode
- **Scoring**:
  - `name_score` = rapidfuzz token_sort_ratio on normalized names (50% weight)
  - `street_score` = rapidfuzz token_sort_ratio on normalized streets (35% weight)
  - `postcode_match` = +12 points
  - `house_number_match` = +10 points
  - `nace_boost` = +2 points when firm NACE section matches Overture category (tiebreaker; configurable via `NACE_TIEBREAKER`)
- **Tiers**: exact → high → medium → low → address_only → no_match
- **Fallback**: if no place match above `low`, attempt address-only match with stricter checks

### 4. Output (`firm_matches` table)
One row per firm with:
- `match_type`: place | address | none
- `confidence_tier`: exact | high | medium | low | address_only | no_match
- Score breakdown: `name_score`, `street_score`, `postcode_match`, `house_number_match`, `nace_boost`
- `candidate_count`: how many candidates survived filtering
- `matched_at`: when this match row was produced
- NACE codes carried through for downstream analysis

`sql/init.sql` defines the clean database schema. Pipeline stages also run idempotent schema guards before inserting into tables that gained fields during iteration.

### 5. Inspect (`scripts/inspect_matches.py`)
Quick CLI tool for eyeballing match quality:
- `--tier` filters to a specific confidence tier
- `--limit` caps rows per tier (default 10)
- `--format table|csv` for terminal or piped output

## Schema Design (ClickHouse)

| Table | Engine | Sort Key | Rationale |
|-------|--------|----------|-----------|
| `firms_raw` | MergeTree | `(parsed_postcode, company_id)` | Blocking on postcode |
| `overture_places` | MergeTree | `(postcode, id)` | Same join dimension |
| `overture_addresses` | MergeTree | `(postcode, id)` | Same join dimension |
| `firm_matches` | MergeTree | `(confidence_tier, postcode, company_id)` | Primary query pattern filters by tier |

**Why MergeTree?**
- Write-once, read-many analytical workload
- Single-node local setup — no need for ReplacingMergeTree or replication
- Easy to rebuild: truncate + re-insert without touching source tables

## Design Decisions

### Deterministic matching instead of embeddings/LLM
- **Explainability**: every match has a score breakdown
- **Cost**: zero API calls, runs entirely locally
- **Reproducibility**: same input → same output
- **Sufficiency**: company names and addresses are structured enough for fuzzy matching

### Regex address parser instead of libpostal
- **Pros**: no extra native dependencies, fast, targeted to Belgian address patterns
- **Handles**: comma-separated and dash-separated formats, bus/box numbers, ranges, missing country suffix, extra whitespace
- **Cons**: less robust for edge cases (e.g. unusual punctuation, non-standard ordering)
- **Trade-off**: acceptable for a bounded geographic area with known address conventions

### Separate tables instead of denormalized views
- Easier debugging: inspect source → inspect match → find issue
- Source data can be re-used if match logic changes
- No need to re-download Overture data on match algorithm iteration

## Scaling Considerations

| Scenario | Current | Limit |
|----------|---------|-------|
| Firms | ~21k assignment target | Python memory model is acceptable for the take-home slice; use chunked/SQL candidate generation before scaling materially |
| Candidates per postcode | ~10–50 places, ~1–5k addresses | O(firms × candidates) scaling; denser postcodes = more work |
| Overture releases | Pinned via `--release` | Change `OVERTURE_RELEASE` in `download.py` and re-run |
| Buildings | Optional cache via `DOWNLOAD_BUILDINGS=1`, not loaded | Future work: attach building polygon/centroid data to high-confidence matches |

The current matcher deliberately keeps candidate scoring in Python for explainability and speed of iteration on the bounded take-home extract. For Belgian-scale data, candidate generation should move into ClickHouse or DuckDB first: produce a blocked candidate table by postcode/street/house-number evidence, then score in chunks or use Splink for broader entity-resolution passes.

## Review Hardening

After a review pass, the highest-value prototype issues were addressed without changing the basic pipeline shape:

- Overture place addresses are parsed once during download normalization instead of inside the match hot loop.
- Firm and place address parsing now emits `address_parse_quality`, making parser failures visible in summaries and ad hoc SQL.
- Address-only fallback thresholds now live in `MatchConfig`.
- `firm_matches` includes `matched_at` for rerun/debug context.
- The package entrypoint default path and match-inspection ClickHouse configuration were corrected.

The main deliberate remaining gap is the memory model: this repository is still optimized for a bounded take-home extract, not national-scale production matching.

## Failure Mode Debuggability

Every `no_match` row carries:
- `candidate_count`: how many candidates were in the postcode pool
- `score_total`: 0 (no match)
- Original firm data remains in `firms_raw`

To debug a suspicious match:
```sql
SELECT f.company_name, f.address, f.parsed_street, f.parsed_house_number,
       f.address_parse_quality, o.primary_name, o.address_freeform,
       o.parsed_street, o.parsed_house_number,
       m.name_score, m.street_score, m.matched_at
FROM infobel.firm_matches m
JOIN infobel.firms_raw f ON m.company_id = f.company_id
LEFT JOIN infobel.overture_places o ON m.matched_id = o.id
WHERE m.company_id = '...'
```
