"""Belgian address parser and company name normalizer."""

import re
import unicodedata

# Belgian legal form suffixes to strip from company names
# Only actual legal entity forms — NOT organizational descriptors like "Ville de" or "CPAS"
LEGAL_SUFFIXES = [
    "naamloze vennootschap",
    "société anonyme",
    "societe anonyme",
    "besloten vennootschap",
    "société privée à responsabilité limitée",
    "societe privee a responsabilite limitee",
    "vennootschap onder firma",
    "société en commandite",
    "societe en commandite",
    "coöperatieve vennootschap",
    "société coopérative",
    "societe cooperative",
    "economische vereniging",
    "association sans but lucratif",
    "association economique",
    "nv",
    "sa",
    "bv",
    "bvba",
    "sprl",
    "vos",
    "vof",
    "snc",
    "cv",
    "sc",
    "asbl",
    "ev",
    "ve",
    "sez",
]

_SUFFIX_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(s) for s in LEGAL_SUFFIXES) + r")\b",
    re.IGNORECASE,
)

# Patterns for punctuation/cleanup
_PUNCT_PATTERN = re.compile(r"[^\w\s]")
_MULTI_SPACE = re.compile(r"\s+")


def remove_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(c for c in nfkd if not unicodedata.category(c).startswith("M"))


def normalize_name(name: str) -> str:
    """Normalize a company name for matching."""
    if not name:
        return ""
    # Lowercase
    n = name.lower().strip()
    # Remove accents
    n = remove_accents(n)
    # Strip legal suffixes
    n = _SUFFIX_PATTERN.sub("", n)
    # Remove leftover punctuation (but keep spaces and alphanumeric)
    n = _PUNCT_PATTERN.sub(" ", n)
    # Collapse whitespace
    n = _MULTI_SPACE.sub(" ", n).strip()
    return n


# Belgian address parsing
# Typical format: "Rue de Nimy 45, 7000 Mons, Belgium"
# Variations:
#   "Chaussée de Binche 120, 7000 Mons, Belgium"
#   "Grand'Place 1, 7000 Mons, Belgium"
#   "Rue de la Station 25/1, 7060 Soignies, Belgium"
#   "Zone Industrielle 7000 Mons, Belgium"
#   "7000 Mons, Belgium"  (no street)

_POSTCODE_CITY = re.compile(r"^(\d{4})\s+(.+)$")
_HOUSE_NUM = re.compile(
    r"(\d+\s*[a-zA-Z]?(?:/\d*)?"
    r"(?:\s*-\s*\d+)?"
    r"(?:\s+(?:bus|box)\s+\d+\s*[a-zA-Z]?)?"
    r")\s*$",
    re.IGNORECASE,
)


def parse_address(address: str) -> dict[str, str]:
    """Parse a squished Belgian address into components."""
    result = {
        "street": "",
        "house_number": "",
        "postcode": "",
        "city": "",
        "parse_quality": "empty",
    }

    if not address:
        return result

    # Normalize " - " used as separator to ","
    address = re.sub(r"\s+-\s+", ", ", address)
    # Collapse whitespace
    address = _MULTI_SPACE.sub(" ", address.strip())

    # Split on comma
    parts = [p.strip() for p in address.split(",")]

    if len(parts) < 2:
        # No comma at all — try to extract postcode+city from end
        m = _POSTCODE_CITY.search(parts[0])
        if m:
            result["postcode"] = m.group(1)
            result["city"] = remove_accents(m.group(2).strip().lower())
            result["parse_quality"] = "postcode_city_only"
        return result

    # Detect whether last part is a country name or postcode+city
    city_part = parts[-1].strip()
    m = _POSTCODE_CITY.match(city_part)
    if m:
        # No country suffix — last part is already postcode+city
        result["postcode"] = m.group(1)
        result["city"] = remove_accents(m.group(2).strip().lower())
        street_parts = parts[:-1]
    else:
        # Last part is country — ignore it, second to last is postcode+city
        city_part = parts[-2].strip() if len(parts) >= 2 else ""
        m = _POSTCODE_CITY.match(city_part)
        if m:
            result["postcode"] = m.group(1)
            result["city"] = remove_accents(m.group(2).strip().lower())
        street_parts = parts[:-2] if len(parts) > 2 else [parts[0]]

    # Everything before city part is street + house number
    street_raw = " ".join(street_parts).strip()

    # Try to extract house number from end
    m = _HOUSE_NUM.search(street_raw)
    if m:
        result["house_number"] = m.group(1).strip()
        street_raw = street_raw[: m.start()].strip()

    result["street"] = remove_accents(street_raw.lower().strip())
    result["parse_quality"] = address_parse_quality(result)

    return result


def address_parse_quality(parsed: dict[str, str]) -> str:
    """Classify how much usable address evidence parsing produced."""
    has_postcode = bool(parsed.get("postcode"))
    has_street = bool(parsed.get("street"))
    has_house_number = bool(parsed.get("house_number"))
    if has_postcode and has_street and has_house_number:
        return "full"
    if has_postcode and has_street:
        return "street_postcode"
    if has_postcode:
        return "postcode_only"
    if has_street:
        return "street_only"
    return "failed"
