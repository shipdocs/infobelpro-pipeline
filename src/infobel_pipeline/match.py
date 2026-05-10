"""Match InfibelPro firms to Overture records with confidence tiers."""

from rapidfuzz import fuzz
from infobel_pipeline.db import get_client
from infobel_pipeline.normalize import parse_address, remove_accents


def assign_tier(name_score: float, street_score: float,
                postcode_match: bool, housenum_match: bool) -> str:
    if name_score >= 98 and street_score >= 95 and postcode_match and housenum_match:
        return "exact"
    if name_score >= 90 and street_score >= 85 and postcode_match:
        return "high"
    if name_score >= 75 and street_score >= 75 and postcode_match:
        return "medium"
    if name_score >= 65 and street_score >= 70 and postcode_match:
        return "low"
    return "no_match"


def compute_total_score(name_score: float, street_score: float,
                        postcode_match: bool, housenum_match: bool) -> float:
    total = name_score * 0.50 + street_score * 0.35
    if postcode_match:
        total += 12
    if housenum_match:
        total += 10
    return round(total, 2)


def normalize_street(value: str | None) -> str:
    if not value:
        return ""
    return remove_accents(str(value).lower().strip())


def house_numbers_match(left: str | None, right: str | None) -> bool:
    left_num = str(left or "").strip().lower()
    right_num = str(right or "").strip().lower()
    return bool(left_num and right_num and left_num == right_num)


def best_name_score(firm: dict, place: dict) -> float:
    place_name = str(place.get("normalized_name", "")).strip()
    firm_name = str(firm.get("normalized_name", "")).strip()
    firm_trade = str(firm.get("normalized_trade", "")).strip()

    score = fuzz.token_sort_ratio(firm_name, place_name)
    if firm_trade:
        score = max(score, fuzz.token_sort_ratio(firm_trade, place_name))
    return score


def place_address_parts(place: dict) -> tuple[str, str]:
    freeform = str(place.get("address_freeform", "") or "").strip()
    parsed = parse_address(freeform)
    if freeform and not parsed["street"]:
        postcode = str(place.get("postcode", "") or "").strip()
        locality = str(place.get("locality", "") or "").strip()
        parsed = parse_address(f"{freeform}, {postcode} {locality}, Belgium")
    street = parsed["street"] or normalize_street(place.get("normalized_street"))
    return street, parsed["house_number"]


def find_best_place_match(firm: dict, candidates: list[dict]) -> dict | None:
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
            fuzz.token_sort_ratio(firm_street, place_street)
            if firm_street and place_street
            else 0
        )
        name_score = best_name_score(firm, place)
        housenum_match = house_numbers_match(firm_housenum, place_housenum)

        # Keep weak street matches out unless the name is nearly exact. This
        # avoids postcode-only candidate pools producing plausible false wins.
        has_address_signal = street_score >= 70 or housenum_match
        has_exceptional_name = name_score >= 95 and postcode_match
        if not has_address_signal and not has_exceptional_name:
            continue
        if name_score < 65:
            continue

        narrowed_count += 1
        total = compute_total_score(
            name_score,
            street_score,
            postcode_match,
            housenum_match,
        )
        if total > best_total:
            best_total = total
            tier = assign_tier(name_score, street_score, postcode_match, housenum_match)
            best = {
                "place": place,
                "confidence_tier": tier,
                "score_total": total,
                "name_score": round(name_score, 2),
                "street_score": round(street_score, 2),
                "postcode_match": postcode_match,
                "house_number_match": housenum_match,
            }

    if best is None or best["confidence_tier"] == "no_match":
        return None
    best["candidate_count"] = narrowed_count
    return best


def find_best_address_match(firm: dict, candidates: list[dict]) -> dict | None:
    firm_street = str(firm.get("parsed_street", "")).strip()
    firm_housenum = str(firm.get("parsed_house_number", "")).strip()

    best = None
    best_score = -1.0
    narrowed_count = 0

    for addr in candidates:
        addr_street = normalize_street(addr.get("street"))
        addr_housenum = str(addr.get("house_number", "")).strip()
        street_score = (
            fuzz.token_sort_ratio(firm_street, addr_street)
            if firm_street and addr_street
            else 0
        )
        housenum_match = house_numbers_match(firm_housenum, addr_housenum)

        if firm_housenum and not housenum_match:
            continue
        if street_score < 85 and not (street_score >= 70 and housenum_match):
            continue

        narrowed_count += 1
        total = street_score + (10 if housenum_match else 0)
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


def ensure_match_table_schema(client):
    client.command(
        "ALTER TABLE infobel.firm_matches "
        "ADD COLUMN IF NOT EXISTS nace_primary_code String DEFAULT '' "
        "AFTER postcode"
    )
    client.command(
        "ALTER TABLE infobel.firm_matches "
        "ADD COLUMN IF NOT EXISTS nace_primary_label String DEFAULT '' "
        "AFTER nace_primary_code"
    )


def run():
    client = get_client()

    # Fetch firms as list of dicts
    print("Fetching firms...")
    result = client.query(
        "SELECT company_id, normalized_name, normalized_trade, "
        "parsed_street, parsed_house_number, parsed_postcode, parsed_city, "
        "nace_primary_code, nace_primary_label "
        "FROM infobel.firms_raw"
    )
    cols = result.column_names
    firms = [dict(zip(cols, row)) for row in result.result_rows]
    print(f"  {len(firms)} firms to match")

    # Fetch Overture places
    print("Fetching Overture places...")
    result = client.query(
        "SELECT id, normalized_name, normalized_street, address_freeform, "
        "postcode, locality, lon, lat "
        "FROM infobel.overture_places"
    )
    cols = result.column_names
    places = [dict(zip(cols, row)) for row in result.result_rows]
    print(f"  {len(places)} places available")

    # Fetch Overture addresses
    print("Fetching Overture addresses...")
    result = client.query(
        "SELECT id, street, house_number, postcode, locality, lon, lat "
        "FROM infobel.overture_addresses"
    )
    cols = result.column_names
    addresses = [dict(zip(cols, row)) for row in result.result_rows]
    print(f"  {len(addresses)} addresses available")

    # Build postcode indexes
    places_by_postcode = {}
    for p in places:
        pc = str(p.get("postcode", "")).strip()
        if pc:
            places_by_postcode.setdefault(pc, []).append(p)

    addresses_by_postcode = {}
    for a in addresses:
        pc = str(a.get("postcode", "")).strip()
        if pc:
            addresses_by_postcode.setdefault(pc, []).append(a)

    # Match each firm
    print("Matching firms...")
    matches = []
    matched_count = 0
    address_only_count = 0

    for i, firm in enumerate(firms):
        firm_postcode = str(firm.get("parsed_postcode", "")).strip()

        candidates = places_by_postcode.get(firm_postcode, [])
        place_match = find_best_place_match(firm, candidates)

        if place_match:
            best_match = place_match["place"]
            matches.append({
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
                "candidate_count": place_match["candidate_count"],
            })
            matched_count += 1
        else:
            # Address-only fallback
            addr_candidates = addresses_by_postcode.get(firm_postcode, [])
            address_match = find_best_address_match(firm, addr_candidates)

            if address_match:
                best_addr = address_match["address"]
                matches.append({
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
                    "candidate_count": address_match["candidate_count"],
                })
                address_only_count += 1
            else:
                matches.append({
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
                    "candidate_count": len(candidates),
                })

        if (i + 1) % 5000 == 0:
            print(f"  Processed {i + 1}/{len(firms)} firms...")

    # Insert results
    print("Inserting match results...")
    ensure_match_table_schema(client)
    client.command("TRUNCATE TABLE infobel.firm_matches")
    if matches:
        columns = [
            "company_id", "postcode", "nace_primary_code", "nace_primary_label",
            "match_type", "confidence_tier",
            "matched_id", "matched_lon", "matched_lat",
            "score_total", "name_score", "street_score",
            "postcode_match", "house_number_match", "candidate_count",
        ]
        data = [[m[c] for c in columns] for m in matches]
        client.insert(
            table="firm_matches",
            data=data,
            column_names=columns,
            database="infobel",
        )

    print(f"\nMatching complete!")
    print(f"  Place matches: {matched_count}")
    print(f"  Address-only:  {address_only_count}")
    print(f"  No match:      {len(matches) - matched_count - address_only_count}")


if __name__ == "__main__":
    run()
