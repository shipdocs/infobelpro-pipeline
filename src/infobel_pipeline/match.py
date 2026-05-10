"""Match InfobelPro firms to Overture records with confidence tiers."""

import logging
from typing import Any

from rapidfuzz import fuzz
from tqdm import tqdm

from infobel_pipeline.config import MatchConfig
from infobel_pipeline.db import CLIENT_DB, Client, get_client, table_name
from infobel_pipeline.normalize import remove_accents

logger = logging.getLogger(__name__)

# When True, a small NACE-based bonus is added to the total score so that
# candidates whose Overture category aligns with the firm's NACE code win
# ties. Set to False to disable for A/B testing.
NACE_TIEBREAKER = True

_DEFAULT_CONFIG = MatchConfig()

_NACE_CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "45": ["commercial", "retail", "shop", "store", "car", "vehicle", "auto"],
    "46": ["commercial", "retail", "shop", "store", "wholesale"],
    "47": ["commercial", "retail", "shop", "store"],
    "55": ["hotel", "accommodation", "lodging"],
    "56": ["food", "restaurant", "bar", "cafe", "catering", "drink"],
    "86": ["health", "medical", "pharmacy", "hospital", "clinic", "doctor"],
    "69": ["professional", "office", "financial", "legal", "accounting"],
    "70": ["professional", "office", "financial", "consulting", "management"],
    "71": ["professional", "office", "engineering", "architect"],
    "73": ["professional", "office", "advertising", "marketing"],
    "74": ["professional", "office", "consulting", "design"],
    "78": ["professional", "office", "employment", "recruitment"],
    "79": ["professional", "office", "travel", "agency"],
    "80": ["professional", "office", "security", "investigation"],
    "81": ["professional", "office", "facility", "landscape", "cleaning"],
    "82": ["professional", "office", "administrative", "support"],
    "93": ["culture", "entertainment", "sports", "fitness", "leisure", "recreation"],
}


def assign_tier(
    name_score: float,
    street_score: float,
    postcode_match: bool,
    housenum_match: bool,
    config: MatchConfig | None = None,
) -> str:
    cfg = config or _DEFAULT_CONFIG
    if (
        name_score >= cfg.exact_name
        and street_score >= cfg.exact_street
        and postcode_match
        and housenum_match
    ):
        return "exact"
    if name_score >= cfg.high_name and street_score >= cfg.high_street and postcode_match:
        return "high"
    if name_score >= cfg.medium_name and street_score >= cfg.medium_street and postcode_match:
        return "medium"
    if name_score >= cfg.low_name and street_score >= cfg.low_street and postcode_match:
        return "low"
    return "no_match"


def nace_boost(
    firm: dict[str, Any], place: dict[str, Any], config: MatchConfig | None = None
) -> float:
    """Return a small score bonus when a place category matches firm NACE."""
    if not NACE_TIEBREAKER:
        return 0.0

    cfg = config or _DEFAULT_CONFIG
    nace_code = str(firm.get("nace_primary_code", "")).strip()
    if len(nace_code) < 2:
        return 0.0

    keywords = _NACE_CATEGORY_KEYWORDS.get(nace_code[:2])
    if not keywords:
        return 0.0

    category = str(place.get("category", "")).lower()
    if not category:
        return 0.0

    return cfg.nace_boost if any(keyword in category for keyword in keywords) else 0.0


def compute_total_score(
    name_score: float,
    street_score: float,
    postcode_match: bool,
    housenum_match: bool,
    boost: float = 0.0,
    config: MatchConfig | None = None,
) -> float:
    cfg = config or _DEFAULT_CONFIG
    total = name_score * cfg.name_weight + street_score * cfg.street_weight
    if postcode_match:
        total += cfg.postcode_bonus
    if housenum_match:
        total += cfg.housenum_bonus
    total += boost
    return round(total, 2)


def normalize_street(value: str | None) -> str:
    if not value:
        return ""
    return remove_accents(str(value).lower().strip())


def normalize_house_number(value: str | None) -> str:
    """Normalize a house number for comparison.

    Strips whitespace, lowercases, and removes internal spaces so that
    variants like ``12 A``, ``12a``, and ``12 a`` match each other.
    """
    return str(value or "").strip().lower().replace(" ", "")


def house_numbers_match(left: str | None, right: str | None) -> bool:
    left_num = normalize_house_number(left)
    right_num = normalize_house_number(right)
    return bool(left_num and right_num and left_num == right_num)


def best_name_score(firm: dict[str, Any], place: dict[str, Any]) -> float:
    place_name = str(place.get("normalized_name", "")).strip()
    firm_name = str(firm.get("normalized_name", "")).strip()
    firm_trade = str(firm.get("normalized_trade", "")).strip()

    score = fuzz.token_sort_ratio(firm_name, place_name)
    if firm_trade:
        score = max(score, fuzz.token_sort_ratio(firm_trade, place_name))
    return score


def place_address_parts(place: dict[str, Any]) -> tuple[str, str]:
    street = str(place.get("parsed_street", "") or "").strip()
    if not street:
        street = normalize_street(place.get("normalized_street"))
    return street, str(place.get("parsed_house_number", "") or "").strip()


def find_best_place_match(
    firm: dict[str, Any],
    candidates: list[dict[str, Any]],
    config: MatchConfig | None = None,
) -> dict[str, Any] | None:
    cfg = config or _DEFAULT_CONFIG
    firm_postcode = str(firm.get("parsed_postcode", "")).strip()
    firm_street = str(firm.get("parsed_street", "")).strip()
    firm_housenum = str(firm.get("parsed_house_number", "")).strip()

    best = None
    best_total = -1.0
    narrowed_count = 0

    for place in candidates:
        place_postcode = str(place.get("postcode", "")).strip()
        place_street, place_housenum = place_address_parts(place)
        postcode_match = bool(firm_postcode and firm_postcode == place_postcode)
        street_score = (
            fuzz.token_sort_ratio(firm_street, place_street) if firm_street and place_street else 0
        )
        name_score = best_name_score(firm, place)
        housenum_match = house_numbers_match(firm_housenum, place_housenum)

        # Keep weak street matches out unless the name is nearly exact. This
        # avoids postcode-only candidate pools producing plausible false wins.
        has_address_signal = street_score >= cfg.min_street_signal or housenum_match
        has_exceptional_name = name_score >= cfg.exceptional_name_threshold and postcode_match
        if not has_address_signal and not has_exceptional_name:
            continue
        if name_score < cfg.min_name_score:
            continue

        narrowed_count += 1
        boost = nace_boost(firm, place, config=cfg)
        total = compute_total_score(
            name_score,
            street_score,
            postcode_match,
            housenum_match,
            boost=boost,
            config=cfg,
        )
        if total > best_total:
            best_total = total
            # Confidence tiers deliberately ignore the NACE boost.
            tier = assign_tier(name_score, street_score, postcode_match, housenum_match, config=cfg)
            best = {
                "place": place,
                "confidence_tier": tier,
                "score_total": total,
                "name_score": round(name_score, 2),
                "street_score": round(street_score, 2),
                "postcode_match": postcode_match,
                "house_number_match": housenum_match,
                "nace_boost": round(boost, 2),
            }

    if best is None or best["confidence_tier"] == "no_match":
        return None
    best["candidate_count"] = narrowed_count
    return best


def find_best_address_match(
    firm: dict[str, Any],
    candidates: list[dict[str, Any]],
    config: MatchConfig | None = None,
) -> dict[str, Any] | None:
    cfg = config or _DEFAULT_CONFIG
    firm_street = str(firm.get("parsed_street", "")).strip()
    firm_housenum = str(firm.get("parsed_house_number", "")).strip()

    best = None
    best_score = -1.0
    narrowed_count = 0

    for addr in candidates:
        addr_street = normalize_street(addr.get("street"))
        addr_housenum = str(addr.get("house_number", "")).strip()
        street_score = (
            fuzz.token_sort_ratio(firm_street, addr_street) if firm_street and addr_street else 0
        )
        housenum_match = house_numbers_match(firm_housenum, addr_housenum)

        if firm_housenum and not housenum_match:
            continue
        if street_score < cfg.address_min_street_score and not (
            street_score >= cfg.address_min_street_with_housenum and housenum_match
        ):
            continue

        narrowed_count += 1
        total = street_score + (cfg.address_housenum_bonus if housenum_match else 0)
        if total > best_score:
            best_score = total
            best = {
                "address": addr,
                "street_score": round(street_score, 2),
                "house_number_match": housenum_match,
            }

    if best is not None:
        best["candidate_count"] = narrowed_count
    return best


def ensure_match_table_schema(client: Client) -> None:
    client.command(
        f"ALTER TABLE {table_name('firm_matches')} "
        "ADD COLUMN IF NOT EXISTS nace_primary_code String DEFAULT '' "
        "AFTER postcode"
    )
    client.command(
        f"ALTER TABLE {table_name('firm_matches')} "
        "ADD COLUMN IF NOT EXISTS nace_primary_label String DEFAULT '' "
        "AFTER nace_primary_code"
    )
    client.command(
        f"ALTER TABLE {table_name('firm_matches')} "
        "ADD COLUMN IF NOT EXISTS nace_boost Float64 DEFAULT 0 "
        "AFTER house_number_match"
    )
    client.command(
        f"ALTER TABLE {table_name('firm_matches')} "
        "ADD COLUMN IF NOT EXISTS matched_at DateTime DEFAULT now() "
        "AFTER candidate_count"
    )


def _run(config: MatchConfig | None = None) -> None:
    cfg = config or _DEFAULT_CONFIG
    client = get_client()

    # Fetch firms as list of dicts
    logger.info("Fetching firms...")
    result = client.query(
        "SELECT company_id, normalized_name, normalized_trade, "
        "parsed_street, parsed_house_number, parsed_postcode, parsed_city, "
        "nace_primary_code, nace_primary_label "
        f"FROM {table_name('firms_raw')}"
    )
    cols = result.column_names
    firms = [dict(zip(cols, row, strict=True)) for row in result.result_rows]
    logger.info("  %d firms to match", len(firms))

    # Fetch Overture places
    logger.info("Fetching Overture places...")
    result = client.query(
        "SELECT id, normalized_name, normalized_street, address_freeform, "
        "parsed_street, parsed_house_number, postcode, locality, lon, lat, category "
        f"FROM {table_name('overture_places')}"
    )
    cols = result.column_names
    places = [dict(zip(cols, row, strict=True)) for row in result.result_rows]
    logger.info("  %d places available", len(places))

    # Fetch Overture addresses
    logger.info("Fetching Overture addresses...")
    result = client.query(
        "SELECT id, street, house_number, postcode, locality, lon, lat "
        f"FROM {table_name('overture_addresses')}"
    )
    cols = result.column_names
    addresses = [dict(zip(cols, row, strict=True)) for row in result.result_rows]
    logger.info("  %d addresses available", len(addresses))

    # Build postcode indexes
    places_by_postcode: dict[str, list[dict[str, Any]]] = {}
    for p in places:
        pc = str(p.get("postcode", "")).strip()
        if pc:
            places_by_postcode.setdefault(pc, []).append(p)

    addresses_by_postcode: dict[str, list[dict[str, Any]]] = {}
    for a in addresses:
        pc = str(a.get("postcode", "")).strip()
        if pc:
            addresses_by_postcode.setdefault(pc, []).append(a)

    # Match each firm
    logger.info("Matching firms...")
    matches: list[dict[str, Any]] = []
    matched_count = 0
    address_only_count = 0

    for firm in tqdm(firms, desc="Matching firms", unit="firm"):
        firm_postcode = str(firm.get("parsed_postcode", "")).strip()

        candidates = places_by_postcode.get(firm_postcode, [])
        place_match = find_best_place_match(firm, candidates, config=cfg)

        if place_match:
            best_match = place_match["place"]
            matches.append(
                {
                    "company_id": firm["company_id"],
                    "postcode": firm_postcode,
                    "nace_primary_code": firm.get("nace_primary_code", ""),
                    "nace_primary_label": firm.get("nace_primary_label", ""),
                    "match_type": "place",
                    "confidence_tier": place_match["confidence_tier"],
                    "matched_id": best_match["id"],
                    "matched_lon": best_match["lon"],
                    "matched_lat": best_match["lat"],
                    "score_total": place_match["score_total"],
                    "name_score": place_match["name_score"],
                    "street_score": place_match["street_score"],
                    "postcode_match": 1 if place_match["postcode_match"] else 0,
                    "house_number_match": 1 if place_match["house_number_match"] else 0,
                    "nace_boost": place_match.get("nace_boost", 0),
                    "candidate_count": place_match["candidate_count"],
                }
            )
            matched_count += 1
        else:
            # Address-only fallback
            addr_candidates = addresses_by_postcode.get(firm_postcode, [])
            address_match = find_best_address_match(firm, addr_candidates, config=cfg)

            if address_match:
                best_addr = address_match["address"]
                matches.append(
                    {
                        "company_id": firm["company_id"],
                        "postcode": firm_postcode,
                        "nace_primary_code": firm.get("nace_primary_code", ""),
                        "nace_primary_label": firm.get("nace_primary_label", ""),
                        "match_type": "address",
                        "confidence_tier": "address_only",
                        "matched_id": best_addr["id"],
                        "matched_lon": best_addr["lon"],
                        "matched_lat": best_addr["lat"],
                        "score_total": round(address_match["street_score"] * 0.5, 2),
                        "name_score": 0,
                        "street_score": address_match["street_score"],
                        "postcode_match": 1,
                        "house_number_match": 1 if address_match["house_number_match"] else 0,
                        "nace_boost": 0,
                        "candidate_count": address_match["candidate_count"],
                    }
                )
                address_only_count += 1
            else:
                matches.append(
                    {
                        "company_id": firm["company_id"],
                        "postcode": firm_postcode,
                        "nace_primary_code": firm.get("nace_primary_code", ""),
                        "nace_primary_label": firm.get("nace_primary_label", ""),
                        "match_type": "none",
                        "confidence_tier": "no_match",
                        "matched_id": None,
                        "matched_lon": None,
                        "matched_lat": None,
                        "score_total": 0,
                        "name_score": 0,
                        "street_score": 0,
                        "postcode_match": 0,
                        "house_number_match": 0,
                        "nace_boost": 0,
                        "candidate_count": len(candidates),
                    }
                )

    # Insert results
    logger.info("Inserting match results...")
    ensure_match_table_schema(client)
    client.command(f"TRUNCATE TABLE {table_name('firm_matches')}")
    if matches:
        columns = [
            "company_id",
            "postcode",
            "nace_primary_code",
            "nace_primary_label",
            "match_type",
            "confidence_tier",
            "matched_id",
            "matched_lon",
            "matched_lat",
            "score_total",
            "name_score",
            "street_score",
            "postcode_match",
            "house_number_match",
            "nace_boost",
            "candidate_count",
        ]
        data = [[m[c] for c in columns] for m in matches]
        client.insert(
            table="firm_matches",
            data=data,
            column_names=columns,
            database=CLIENT_DB,
        )

    logger.info("\nMatching complete!")
    logger.info("  Place matches: %d", matched_count)
    logger.info("  Address-only:  %d", address_only_count)
    logger.info("  No match:      %d", len(matches) - matched_count - address_only_count)


def run() -> None:
    try:
        _run()
    except Exception:
        logger.exception("Match stage failed")
        raise


if __name__ == "__main__":
    run()
