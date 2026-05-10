#!/usr/bin/env python3
"""Quick match inspector -- eyeball match quality per tier."""

import argparse
import csv
import logging
import sys

from infobel_pipeline.db import get_client

logger = logging.getLogger(__name__)

TIERS = ("exact", "high", "medium", "low", "address_only", "no_match")
W = 28  # column truncation width


def _client():
    return get_client()


def _trunc(s, w=W):
    return (s[: w - 1] + "…") if len(s) > w else s


def _rows(client, tier, limit):
    if tier is not None and tier not in TIERS:
        raise SystemExit(f"unknown tier {tier!r}; expected one of {', '.join(TIERS)}")
    if tier == "no_match":
        return (
            client.query(
                "SELECT f.company_name, f.address, m.candidate_count "
                "FROM firm_matches m JOIN firms_raw f ON m.company_id=f.company_id "
                "WHERE m.confidence_tier='no_match' "
                "ORDER BY m.candidate_count DESC "
                "LIMIT %(limit)s",
                parameters={"limit": limit},
            ).result_rows,
            True,
        )
    if tier == "address_only":
        return (
            client.query(
                "SELECT m.confidence_tier, f.company_name, '' AS matched_name, "
                "m.name_score, m.street_score, m.score_total, "
                "f.address, concat(a.street,' ',a.house_number,' ',a.postcode,' ',a.locality) "
                "FROM firm_matches m JOIN firms_raw f ON m.company_id=f.company_id "
                "LEFT JOIN overture_addresses a ON m.matched_id=a.id "
                "WHERE m.confidence_tier='address_only' "
                "ORDER BY m.score_total DESC "
                "LIMIT %(limit)s",
                parameters={"limit": limit},
            ).result_rows,
            False,
        )
    if tier:
        return (
            client.query(
                "SELECT m.confidence_tier, f.company_name, o.primary_name, "
                "m.name_score, m.street_score, m.score_total, "
                "f.address, concat(ifNull(o.address_freeform,''),' ',o.postcode,' ',o.locality) "
                "FROM firm_matches m JOIN firms_raw f ON m.company_id=f.company_id "
                "LEFT JOIN overture_places o ON m.matched_id=o.id "
                "WHERE m.confidence_tier=%(tier)s "
                "ORDER BY m.score_total DESC "
                "LIMIT %(limit)s",
                parameters={"tier": tier, "limit": limit},
            ).result_rows,
            False,
        )
    return (
        client.query(
            "SELECT m.confidence_tier, f.company_name, o.primary_name, "
            "m.name_score, m.street_score, m.score_total, "
            "f.address, concat(ifNull(o.address_freeform,''),' ',o.postcode,' ',o.locality) "
            "FROM firm_matches m JOIN firms_raw f ON m.company_id=f.company_id "
            "LEFT JOIN overture_places o ON m.matched_id=o.id "
            "WHERE m.confidence_tier!='no_match' "
            "ORDER BY m.score_total DESC "
            "LIMIT %(limit)s",
            parameters={"limit": limit},
        ).result_rows,
        False,
    )


def _print_table(rows, no_match):
    if no_match:
        print(f"{'Firm':<30} {'Address':<30} {'Cand':>4}\n" + "-" * 66)
        for name, addr, cand in rows:
            print(f"{_trunc(name, 30):<30} {_trunc(addr, 30):<30} {cand:>4}")
        return
    print(f"{'Tier':<7} {'Firm':<22} {'Matched':<22} {'Nm':>5} {'St':>5} {'Tot':>5}\n" + "-" * 72)
    for t, fn, mn, ns, ss, ts, _fa, _ma in rows:
        print(
            f"{t:<7} {_trunc(fn, 22):<22} {_trunc(mn or '', 22):<22} {ns:5.2f} {ss:5.2f} {ts:5.2f}"
        )


def _print_csv(rows, no_match):
    w = csv.writer(sys.stdout)
    if no_match:
        w.writerow(["firm_name", "address", "candidate_count"])
        w.writerows(rows)
    else:
        w.writerow(
            [
                "tier",
                "firm_name",
                "matched_name",
                "name_score",
                "street_score",
                "total_score",
                "firm_address",
                "matched_address",
            ]
        )
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser(description="Inspect match results")
    ap.add_argument("--tier", help="exact|high|medium|low|address_only|no_match")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--format", choices=["table", "csv"], default="table")
    args = ap.parse_args()
    client = _client()
    show = _print_csv if args.format == "csv" else _print_table
    if args.tier is None:
        for t in TIERS:
            print(f"\n=== {t.upper()} ===")
            rows, nm = _rows(client, t, args.limit)
            if not rows:
                print("(no rows)")
                continue
            show(rows, nm)
    else:
        rows, nm = _rows(client, args.tier, args.limit)
        if not rows:
            print("(no rows)")
            return
        show(rows, nm)


if __name__ == "__main__":
    main()
