# Senior Python Dev — Take-home Exercise

## InfobelPro — Senior Python Developer Take-home

Time budget: 4–6 hours. We expect you to use AI coding assistants (Claude Code, Cursor, Codex, Copilot — whatever you use day-to-day) intensively. This is not a purity test — we want to see how you direct, validate, and ship with AI as a force multiplier.

You keep what you build. Push it to a private GitHub repo and share access with the interviewer. We will walk through it together in the follow-up session.

## 1. What InfobelPro Does (Context)

InfobelPro sells B2B company data. We ingest ~a dozen authoritative sources (national registries, commercial providers, open geographic datasets, professional networks), resolve them into a single entity graph, and serve the result via API, filtered queries, and bulk exports.

The platform we are building from scratch runs on: Dagster (orchestration), DuckDB (processing), Splink (entity resolution), ClickHouse (serving), FastAPI (customer layer), all on bare-metal Hetzner servers managed with Ansible.

One of the core jobs of the pipeline is to take raw company records — often just name + address + industry code — and enrich them with coordinates, building polygons, and cross-references to open datasets. This exercise is a vertical slice of that job.

## 2. The Exercise

You get a Parquet file of 21,547 Belgian companies registered in the Mons / Soignies area (postcodes 7000–7064): `infobelpro_firms_mons.parquet`.

Your job is to build a small, self-contained pipeline that:

1. Ingests the Parquet into a local ClickHouse instance running via docker compose (single node is fine — no cluster).
2. Downloads the relevant subset of the Overture Maps open dataset (places, addresses, and optionally buildings) for the same geographic area, and loads it into ClickHouse.
3. Matches each InfobelPro company to the best Overture record(s) it can find, producing an enriched output that contains, at minimum, the Overture place_id (when matched), the resolved coordinates, and some measure of match confidence.
4. Exposes the result in a way that's easy to inspect — a ClickHouse view / table that we can query, plus a short written summary of how many companies were matched, at what confidence, and what the main failure modes are.

That's it. The rest is up to you.

## 3. The Input Data

`data/infobelpro_firms_mons.parquet` (~21.5k rows, ~820 KB) has the following columns:

| Column | Type | Notes |
|--------|------|-------|
| company_id | string | Stable InfobelPro ID — use as primary key. |
| company_name | string | Legal name. May contain legal form suffixes (SA, SPRL, BV, ASBL...). |
| trade_name | string | Alias / brand name. Frequently empty. |
| address | string | Full address squished into a single field. Contains street, number, postcode, city, country — not pre-parsed. |
| nace_primary_code | string | NACE 2008 industry code (5 digits). |
| nace_primary_label | string | English label for the primary NACE code. |
| nace_alt_codes | list<string> | Additional NACE codes the company operates under. |
| legal_form | string | Corporation / Proprietorship / ASBL / Local government body / ... |
| status | string | HQ / SingleLocation / Branch / ... |
| year_started | int | Founding year. May be null. |
| employees_total | int | May be null or zero. |

What is deliberately NOT in the file: coordinates (lat/lon), phone numbers, email, website/domain, building geometry, owner/CEO names, social links. Our internal dataset has all of these; we have stripped them here so that the matching problem is non-trivial and you can't shortcut it with a join on phone or domain. The address being squished into one string is also intentional — see §6.

Company names and addresses are real — the data is drawn from the public Belgian company register for the Mons / Soignies area. You will recognise Ville de Mons, CPAS, and every corner bakery in the 7000 postcode on there.

## 4. Overture Maps — What to Pull and How

You pick the extraction method — the overturemaps CLI, DuckDB's httpfs against `s3://overturemaps-us-west-2/`, or anything else. We want to see how you write the queries and how you keep the download reproducible.

The Mons / Soignies area is roughly covered by the bounding box:

```text
west=3.79, south=50.31, east=4.26, north=50.76
```

The latest Overture release at the time of writing is `2026-03-18.0`. The three themes worth pulling:

- `places` — POIs with names, categories, addresses, confidence, GERS ID. The primary match target.
- `addresses` — ~5–6M address points for Belgium, sourced from BEST/ICAR. Your fallback when there is no matching Place.
- `buildings` — optional. Useful if you want to attach a building polygon to each matched company.

Commit your download script / SQL — we want to be able to re-run it.

## 5. ClickHouse, in Docker

Must run locally via `docker compose up`. Single-node ClickHouse is fine — no Keeper, no replicas. We are evaluating your ability to set up a reproducible dev environment, not to operate a cluster.

Provide a `docker-compose.yml` and either an `init.sql` or migration scripts so that `docker compose up` followed by your pipeline command produces a working, populated database.

Schema design is your call, but we will ask you to justify it. Specifically: how you chose the engine (MergeTree / ReplacingMergeTree / ...), the sort key, and whether you denormalise or keep separate tables for firms, places, addresses, and the match output.

We should be able to connect with `clickhouse-client` or `curl` against port 8123 and run queries against your result table.

## 6. The Matching Problem (Do It However You Like)

This is the heart of the exercise. We are deliberately not telling you how to solve it. Deterministic joins, fuzzy string matching, embeddings + LLM arbitration, Splink, a rule engine, or any mix — all are fair game. Pick the approach you can defend.

A few things that are likely to matter:

- Address parsing. The address column is a single string. Overture addresses come as structured fields (street, number, postcode, locality). You will need to parse our addresses to get a fair comparison. libpostal / pypostal is one option; there are others. Whichever you pick, tell us why.
- Category signal. NACE codes don't map one-to-one to Overture categories, but they are useful for disambiguation. How you use them (blocking key, tie-breaker, LLM prompt context, ignored) is up to you.
- Precision vs recall. Overture Places coverage for Belgian SMEs is incomplete — many KBO-registered entities simply have no Overture Place record. You should fall back to addresses-only matching for those cases, and your output should make the difference explicit.
- Confidence. Every match row should carry a score or a tier (exact / high / medium / low / no_match) so that a downstream consumer can filter.

If you use AI models as part of the matching (embeddings, LLM arbitration, agent loops), that's welcome — and something we use ourselves. If you use only classical techniques, that is also fine. What we care about is whether your approach is appropriate to the data, honestly evaluated, and cheap enough to run at scale.

## 7. Deliverables

Push a repo containing:

- `docker-compose.yml` + any ClickHouse config / init SQL.
- The ingestion + matching pipeline, runnable end-to-end with something like `make run` or `uv run python -m your_package`.
- The Overture download script.
- A `README.md` with:
  - how to run it from a clean clone;
  - the design decisions you made and the alternatives you considered;
  - the numbers you ended up with (matched / unmatched, distribution of confidence tiers, anything surprising);
  - what you would do with another 4 hours / another week / another quarter.
- The input parquet (just commit it — it's small).
- A short `ARCHITECTURE.md` or equivalent with a pipeline diagram is nice to have but not required.

Tests are appreciated where they earn their keep. We would rather see three well-chosen tests around normalisation and matching than eighty low-signal ones. We will ask you about your test choices.

## 8. How We Will Evaluate

Roughly in order of importance:

- Can you ship? Does the thing run on a clean machine with `docker compose up` and a few documented commands? Is the output actually usable?
- Engineering judgment. Schema choices, matching approach, the trade-offs you made explicit in the README.
- Code quality. Readability, sane module boundaries, appropriate (not excessive) abstraction. We will read the code.
- Operational thinking. What happens when Overture ships a new release? When a source file is twice the size? When a match looks wrong in production and someone has to debug it?
- How you used AI. Commit history, prompts you saved, agent workflows — anything that shows us how you direct AI and where you override it. This is a strong plus, not a requirement.

We are not scoring match recall against a ground truth. A pipeline that matches 40% of firms with clear, defensible confidence tiers and a discussion of failure modes is worth more to us than one that claims 95% without evidence.

## 9. Practical Notes

Use any tooling you like. Python 3.11+, uv / poetry / pip, DuckDB, Polars, Splink, Pydantic, whatever. If it installs with pip or runs in Docker, it's on the menu.

AI is expected, not tracked. We use Claude Code and Cursor daily on the real platform. If you want to commit your `CLAUDE.md`, your prompts, your agent logs — do. If you prefer to keep them private, no problem.

If you hit 6 hours and are not done, stop. Commit what you have, and write up clearly what is missing and what you would do next. We care more about honest scoping than a rushed-to-finish submission.

Questions? Email the interviewer. We will answer fast.

Good luck — we are looking forward to reading your code.
