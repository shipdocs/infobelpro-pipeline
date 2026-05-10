"""Generate a small synthetic InfobelPro-like parquet for local smoke tests.

This is only for exercising the pipeline when the real take-home input file is
not available. The generated records are not suitable for evaluating match
quality.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl


DEFAULT_OUTPUT = Path("data/infobelpro_firms_mons.parquet")


STREETS = [
    ("Rue de Nimy", "7000", "Mons"),
    ("Grand'Place", "7000", "Mons"),
    ("Chaussee de Binche", "7000", "Mons"),
    ("Rue de la Station", "7060", "Soignies"),
    ("Rue Ferrer", "7060", "Soignies"),
    ("Rue de Naast", "7062", "Naast"),
    ("Rue de Casteau", "7061", "Casteau"),
    ("Rue de la Place", "7050", "Jurbise"),
    ("Rue des Combattants", "7040", "Havre"),
    ("Rue de la Loi", "7041", "Havre"),
    ("Avenue de l'Europe", "7020", "Nimy"),
    ("Rue de la Liberation", "7030", "Saint-Symphorien"),
    ("Place Albert 1er", "7021", "Obourg"),
    ("Rue de l'Eglise", "7022", "Villers-Saint-Ghislain"),
    ("Boulevard Charles Quint", "7000", "Mons"),
]

# Explicit edge-case addresses injected at the end of the dataset
EDGE_CASE_ADDRESSES = [
    ("Rue de Nimy 12A", "7000 Mons, Belgium"),          # letter suffix
    ("Grand'Place 5/2", "7000 Mons, Belgium"),           # slash number
    ("Chaussee de Binche", "7000 Mons, Belgium"),        # no house number
    ("Rue de la Liberation 100B", "7030 Saint-Symphorien, Belgium"),  # letter + high number
    ("Rue Ferrer 3/1", "7060 Soignies, Belgium"),        # slash
]

NACE = [
    ("56101", "Licensed restaurants"),
    ("47110", "Retail sale in non-specialised stores"),
    ("62010", "Computer programming activities"),
    ("86909", "Other human health activities"),
    ("41201", "Construction of residential buildings"),
]

LEGAL_FORMS = ["Corporation", "Proprietorship", "ASBL", "Local government body"]
STATUSES = ["HQ", "SingleLocation", "Branch"]
NAME_ROOTS = [
    "Boulangerie Dupont",
    "Garage Martin",
    "Cafe de la Gare",
    "Pharmacie Centrale",
    "Ville de Mons",
    "CPAS de Mons",
    "Tech Wallonie",
    "Maison Laurent",
    "Atelier Soignies",
    "Euro Services",
]
SUFFIXES = ["SA", "SRL", "SPRL", "ASBL", "BV", ""]


def build_rows(count: int) -> list[dict]:
    rows = []
    for i in range(count):
        street, postcode, city = STREETS[i % len(STREETS)]
        nace_code, nace_label = NACE[i % len(NACE)]
        house_number = str(1 + (i * 7) % 180)
        suffix = SUFFIXES[i % len(SUFFIXES)]
        root = NAME_ROOTS[i % len(NAME_ROOTS)]
        company_name = f"{root} {suffix}".strip()
        trade_name = root if i % 4 == 0 else ""
        rows.append(
            {
                "company_id": f"fake-{i + 1:05d}",
                "company_name": company_name,
                "trade_name": trade_name,
                "address": f"{street} {house_number}, {postcode} {city}, Belgium",
                "nace_primary_code": nace_code,
                "nace_primary_label": nace_label,
                "nace_alt_codes": [NACE[(i + 1) % len(NACE)][0]] if i % 3 == 0 else [],
                "legal_form": LEGAL_FORMS[i % len(LEGAL_FORMS)],
                "status": STATUSES[i % len(STATUSES)],
                "year_started": 1980 + (i % 44) if i % 9 != 0 else None,
                "employees_total": (i * 3) % 250 if i % 7 != 0 else None,
            }
        )

    # Append edge-case address records
    for j, (street_part, city_part) in enumerate(EDGE_CASE_ADDRESSES):
        nace_code, nace_label = NACE[j % len(NACE)]
        rows.append(
            {
                "company_id": f"fake-edge-{j + 1:03d}",
                "company_name": f"Edge Case Co {j + 1}",
                "trade_name": "",
                "address": f"{street_part}, {city_part}",
                "nace_primary_code": nace_code,
                "nace_primary_label": nace_label,
                "nace_alt_codes": [],
                "legal_form": "Corporation",
                "status": "SingleLocation",
                "year_started": 2000,
                "employees_total": 10,
            }
        )
    return rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    if args.output.exists() and not args.force:
        raise SystemExit(
            f"{args.output} already exists. Use --force only if this is not the real input file."
        )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(build_rows(args.count)).write_parquet(args.output)
    print(f"Wrote {args.count} synthetic firms to {args.output}")


if __name__ == "__main__":
    main()
