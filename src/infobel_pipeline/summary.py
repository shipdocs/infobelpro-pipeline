"""Print summary of matching results."""

import logging

from infobel_pipeline.db import get_client, table_name

logger = logging.getLogger(__name__)


def _run() -> None:
    client = get_client()
    firms_raw = table_name("firms_raw")
    firm_matches = table_name("firm_matches")
    overture_places = table_name("overture_places")

    logger.info("=" * 60)
    logger.info("MATCHING SUMMARY")
    logger.info("=" * 60)

    total = client.command(f"SELECT count() FROM {firm_matches}")
    logger.info("\nTotal firms: %d", total)

    logger.info("\n--- Confidence Distribution ---")
    result = client.query(
        "SELECT confidence_tier, count() as cnt, "
        f"round(count() * 100.0 / (SELECT count() FROM {firm_matches}), 1) as pct "
        f"FROM {firm_matches} "
        "GROUP BY confidence_tier "
        "ORDER BY cnt DESC"
    )
    for row in result.result_rows:
        logger.info("  %-20s: %6d (%5.1f%%)", row[0], row[1], row[2])

    logger.info("\n--- Match Type ---")
    result = client.query(
        "SELECT match_type, count() as cnt "
        f"FROM {firm_matches} GROUP BY match_type ORDER BY cnt DESC"
    )
    for row in result.result_rows:
        logger.info("  %-20s: %6d", row[0], row[1])

    logger.info("\n--- Score Statistics (for matched firms) ---")
    result = client.query(
        "SELECT "
        "  round(avg(name_score), 1) as avg_name, "
        "  round(avg(street_score), 1) as avg_street, "
        "  round(avg(score_total), 1) as avg_total, "
        "  round(avg(candidate_count), 1) as avg_candidates "
        f"FROM {firm_matches} "
        "WHERE confidence_tier != 'no_match'"
    )
    row = result.result_rows[0]
    logger.info("  Avg name score:     %s", row[0])
    logger.info("  Avg street score:   %s", row[1])
    logger.info("  Avg total score:    %s", row[2])
    logger.info("  Avg candidates:     %s", row[3])

    logger.info("\n--- Address Parse Quality ---")
    no_pc = client.command(f"SELECT count() FROM {firms_raw} WHERE parsed_postcode = ''")
    no_street = client.command(f"SELECT count() FROM {firms_raw} WHERE parsed_street = ''")
    logger.info("  Missing postcode: %d/%d", no_pc, total)
    logger.info("  Missing street:   %d/%d", no_street, total)
    result = client.query(
        "SELECT address_parse_quality, count() as cnt "
        f"FROM {firms_raw} GROUP BY address_parse_quality ORDER BY cnt DESC"
    )
    for row in result.result_rows:
        logger.info("  %-20s: %6d", row[0] or "(unset)", row[1])

    logger.info("\n--- Sample High Confidence Matches ---")
    result = client.query(
        "SELECT f.company_id, f.company_name, o.primary_name, "
        "m.confidence_tier, m.name_score, m.street_score "
        f"FROM {firm_matches} m "
        f"JOIN {firms_raw} f ON m.company_id = f.company_id "
        f"LEFT JOIN {overture_places} o ON m.matched_id = o.id "
        "WHERE m.confidence_tier IN ('exact', 'high') "
        "LIMIT 5"
    )
    for row in result.result_rows:
        logger.info(
            "  %-40s → %-40s [%s]",
            row[1][:40],
            str(row[2])[:40],
            row[3],
        )

    logger.info("\n--- Sample No-Match Firms ---")
    result = client.query(
        "SELECT company_name, address "
        f"FROM {firms_raw} "
        "WHERE company_id IN ("
        f"  SELECT company_id FROM {firm_matches} WHERE confidence_tier = 'no_match'"
        ") LIMIT 5"
    )
    for row in result.result_rows:
        logger.info("  %-50s | %s", row[0][:50], row[1][:50])

    logger.info("\n--- NACE Breakdown (No-Match Firms) ---")
    result = client.query(
        "SELECT nace_primary_label, count() as cnt "
        f"FROM {firm_matches} "
        "WHERE confidence_tier = 'no_match' AND nace_primary_label != '' "
        "GROUP BY nace_primary_label ORDER BY cnt DESC LIMIT 5"
    )
    for row in result.result_rows:
        logger.info("  %-45s: %4d", row[0][:45], row[1])

    logger.info("\n" + "=" * 60)


def run() -> None:
    try:
        _run()
    except Exception:
        logger.exception("Summary stage failed")
        raise


if __name__ == "__main__":
    run()
