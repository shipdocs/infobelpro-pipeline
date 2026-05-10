"""Print summary of matching results."""

from infobel_pipeline.db import get_client


def run():
    client = get_client()

    print("=" * 60)
    print("MATCHING SUMMARY")
    print("=" * 60)

    total = client.command("SELECT count() FROM infobel.firm_matches")
    print(f"\nTotal firms: {total}")

    print("\n--- Confidence Distribution ---")
    result = client.query(
        "SELECT confidence_tier, count() as cnt, "
        "round(count() * 100.0 / (SELECT count() FROM infobel.firm_matches), 1) as pct "
        "FROM infobel.firm_matches "
        "GROUP BY confidence_tier "
        "ORDER BY cnt DESC"
    )
    for row in result.result_rows:
        print(f"  {row[0]:20s}: {row[1]:6d} ({row[2]:5.1f}%)")

    print("\n--- Match Type ---")
    result = client.query(
        "SELECT match_type, count() as cnt "
        "FROM infobel.firm_matches GROUP BY match_type ORDER BY cnt DESC"
    )
    for row in result.result_rows:
        print(f"  {row[0]:20s}: {row[1]:6d}")

    print("\n--- Score Statistics (for matched firms) ---")
    result = client.query(
        "SELECT "
        "  round(avg(name_score), 1) as avg_name, "
        "  round(avg(street_score), 1) as avg_street, "
        "  round(avg(score_total), 1) as avg_total, "
        "  round(avg(candidate_count), 1) as avg_candidates "
        "FROM infobel.firm_matches "
        "WHERE confidence_tier != 'no_match'"
    )
    row = result.result_rows[0]
    print(f"  Avg name score:     {row[0]}")
    print(f"  Avg street score:   {row[1]}")
    print(f"  Avg total score:    {row[2]}")
    print(f"  Avg candidates:     {row[3]}")

    print("\n--- Address Parse Quality ---")
    no_pc = client.command(
        "SELECT count() FROM infobel.firms_raw WHERE parsed_postcode = ''"
    )
    no_street = client.command(
        "SELECT count() FROM infobel.firms_raw WHERE parsed_street = ''"
    )
    print(f"  Missing postcode: {no_pc}/{total}")
    print(f"  Missing street:   {no_street}/{total}")

    print("\n--- Sample High Confidence Matches ---")
    result = client.query(
        "SELECT f.company_id, f.company_name, o.primary_name, "
        "m.confidence_tier, m.name_score, m.street_score "
        "FROM infobel.firm_matches m "
        "JOIN infobel.firms_raw f ON m.company_id = f.company_id "
        "LEFT JOIN infobel.overture_places o ON m.matched_id = o.id "
        "WHERE m.confidence_tier IN ('exact', 'high') "
        "LIMIT 5"
    )
    for row in result.result_rows:
        print(f"  {row[1][:40]:40s} → {str(row[2])[:40]:40s} [{row[3]}]")

    print("\n--- Sample No-Match Firms ---")
    result = client.query(
        "SELECT company_name, address "
        "FROM infobel.firms_raw "
        "WHERE company_id IN ("
        "  SELECT company_id FROM infobel.firm_matches WHERE confidence_tier = 'no_match'"
        ") LIMIT 5"
    )
    for row in result.result_rows:
        print(f"  {row[0][:50]:50s} | {row[1][:50]}")

    print("\n--- NACE Breakdown (No-Match Firms) ---")
    result = client.query(
        "SELECT nace_primary_label, count() as cnt "
        "FROM infobel.firm_matches "
        "WHERE confidence_tier = 'no_match' AND nace_primary_label != '' "
        "GROUP BY nace_primary_label ORDER BY cnt DESC LIMIT 5"
    )
    for row in result.result_rows:
        print(f"  {row[0][:45]:45s}: {row[1]:4d}")

    print("\n" + "=" * 60)


if __name__ == "__main__":
    run()
