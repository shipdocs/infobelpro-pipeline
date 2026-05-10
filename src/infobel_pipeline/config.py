"""Tunable parameters for the matching engine."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MatchConfig:
    """Tunable parameters for the matching engine.

    Default values are calibrated for Belgian company-to-Overture matching.
    """

    name_weight: float = 0.50  # Weight for name similarity score
    street_weight: float = 0.35  # Weight for street similarity score
    postcode_bonus: float = 12.0  # Fixed bonus when postcodes match
    housenum_bonus: float = 10.0  # Fixed bonus when house numbers match
    nace_boost: float = 2.0  # Tiebreaker boost for NACE/category alignment
    address_housenum_bonus: float = 10.0  # Address-only fallback bonus

    # Tier thresholds (name_score, street_score minimums)
    exact_name: float = 98.0
    exact_street: float = 95.0
    high_name: float = 90.0
    high_street: float = 85.0
    medium_name: float = 75.0
    medium_street: float = 75.0
    low_name: float = 65.0
    low_street: float = 70.0

    # Candidate filtering thresholds
    min_name_score: float = 65.0  # Below this, candidate is discarded
    min_street_signal: float = 70.0  # Minimum street score for "address signal"
    exceptional_name_threshold: float = 95.0  # Name score that bypasses address signal requirement
    address_min_street_score: float = 85.0  # Address-only fallback without house-number proof
    address_min_street_with_housenum: float = 70.0  # Address fallback when house number matches
