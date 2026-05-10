-- InfobelPro Pipeline Schema
-- MergeTree: best for analytical reads on large datasets
-- Sort key: postcode (primary join/filter dimension in matching)

CREATE DATABASE IF NOT EXISTS infobel;

-- Raw firm data with parsed address fields added by pipeline
CREATE TABLE IF NOT EXISTS infobel.firms_raw
(
    company_id        String,
    company_name      String,
    trade_name        String,
    address           String,
    nace_primary_code String,
    nace_primary_label String,
    nace_alt_codes    Array(String),
    legal_form        String,
    status            String,
    year_started      Nullable(Int32),
    employees_total   Nullable(Int32),
    -- Parsed/normalized fields (populated by pipeline)
    parsed_street       String DEFAULT '',
    parsed_house_number String DEFAULT '',
    parsed_postcode     String DEFAULT '',
    parsed_city         String DEFAULT '',
    address_parse_quality LowCardinality(String) DEFAULT '',
    normalized_name     String DEFAULT '',
    normalized_trade    String DEFAULT ''
)
ENGINE = MergeTree()
ORDER BY (parsed_postcode, company_id)
PRIMARY KEY (parsed_postcode, company_id);

-- Overture Places: POIs with names, categories, addresses
CREATE TABLE IF NOT EXISTS infobel.overture_places
(
    id                String,
    primary_name      String,
    category          String DEFAULT '',
    confidence        Nullable(Float64),
    address_freeform  String DEFAULT '',
    postcode          String DEFAULT '',
    locality          String DEFAULT '',
    lon               Float64,
    lat               Float64,
    -- Normalized for matching
    normalized_name   String DEFAULT '',
    normalized_street String DEFAULT '',
    parsed_street String DEFAULT '',
    parsed_house_number String DEFAULT '',
    address_parse_quality LowCardinality(String) DEFAULT ''
)
ENGINE = MergeTree()
ORDER BY (postcode, id)
PRIMARY KEY (postcode, id);

-- Overture Addresses: fallback geocoding when no Place match
CREATE TABLE IF NOT EXISTS infobel.overture_addresses
(
    id           String,
    street       String DEFAULT '',
    house_number String DEFAULT '',
    postcode     String DEFAULT '',
    locality     String DEFAULT '',
    lon          Float64,
    lat          Float64
)
ENGINE = MergeTree()
ORDER BY (postcode, id)
PRIMARY KEY (postcode, id);

-- Match results: one row per firm
CREATE TABLE IF NOT EXISTS infobel.firm_matches
(
    company_id          String,
    postcode            String DEFAULT '',
    nace_primary_code   String DEFAULT '',
    nace_primary_label  String DEFAULT '',
    match_type          LowCardinality(String),  -- place | address | none
    confidence_tier     LowCardinality(String),  -- exact | high | medium | low | address_only | no_match
    matched_id          Nullable(String),
    matched_lon         Nullable(Float64),
    matched_lat         Nullable(Float64),
    score_total         Float64 DEFAULT 0,
    name_score          Float64 DEFAULT 0,
    street_score        Float64 DEFAULT 0,
    postcode_match      UInt8 DEFAULT 0,
    house_number_match  UInt8 DEFAULT 0,
    nace_boost          Float64 DEFAULT 0,
    candidate_count     UInt32 DEFAULT 0,
    matched_at          DateTime DEFAULT now()
)
ENGINE = MergeTree()
ORDER BY (confidence_tier, postcode, company_id)
PRIMARY KEY (confidence_tier, postcode, company_id);
