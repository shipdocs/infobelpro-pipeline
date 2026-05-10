"""Integration test: match→insert→summary path with mocked ClickHouse.

Validates the full pipeline from firm+place data through matching to
result insertion without requiring a running ClickHouse instance.
"""

from unittest.mock import MagicMock, patch

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_mock_client():
    """Build a mock ClickHouse client that records calls."""

    class QueryResult:
        def __init__(self, column_names, result_rows):
            self.column_names = column_names
            self.result_rows = result_rows

    mock = MagicMock()
    mock._inserted = []
    mock._QueryResult = QueryResult
    return mock


def _firms_result():
    """Return a mock query result for three synthetic firms.

    Firm A: "Garage Central" at Rue de Nimy 12, 7000 — will match place-1 (exact)
    Firm B: "Pharmacie du Centre" at Rue de la Loi 5, 7000 — no place match,
            will match address-1 (address_only)
    Firm C: "Unknown Corp" at Avenue Nowhere 99, 9999 — no match at all
    """
    column_names = [
        "company_id",
        "normalized_name",
        "normalized_trade",
        "parsed_street",
        "parsed_house_number",
        "parsed_postcode",
        "parsed_city",
        "nace_primary_code",
        "nace_primary_label",
    ]
    result_rows = [
        ("firm-A", "garage central", "", "rue de nimy", "12", "7000", "mons", "45", "Retail"),
        (
            "firm-B",
            "pharmacie du centre",
            "",
            "rue de la loi",
            "5",
            "7000",
            "mons",
            "86",
            "Health",
        ),
        (
            "firm-C",
            "unknown corp",
            "",
            "avenue nowhere",
            "99",
            "9999",
            "nowhere",
            "",
            "",
        ),
    ]
    return column_names, result_rows


def _places_result():
    """Return a mock query result for one synthetic Overture place.

    Only place-1 in postcode 7000 matches firm-A exactly.
    """
    column_names = [
        "id",
        "normalized_name",
        "normalized_street",
        "address_freeform",
        "parsed_street",
        "parsed_house_number",
        "postcode",
        "locality",
        "lon",
        "lat",
        "category",
    ]
    result_rows = [
        (
            "place-1",
            "garage central",
            "rue de nimy",
            "Rue de Nimy 12, 7000 Mons, Belgium",
            "rue de nimy",
            "12",
            "7000",
            "Mons",
            3.95,
            50.45,
            "commercial",
        ),
    ]
    return column_names, result_rows


def _addresses_result():
    """Return a mock query result for one synthetic Overture address.

    Address in postcode 7000 on Rue de la Loi — matches firm-B as address_only.
    """
    column_names = [
        "id",
        "street",
        "house_number",
        "postcode",
        "locality",
        "lon",
        "lat",
    ]
    result_rows = [
        (
            "addr-1",
            "Rue de la Loi",
            "5",
            "7000",
            "Mons",
            3.95,
            50.45,
        ),
    ]
    return column_names, result_rows


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@patch("infobel_pipeline.match.get_client")
def test_match_pipeline_assigns_exact_tier(mock_get_client):
    """Firm A should get an 'exact' place match against place-1."""
    mock_client = _make_mock_client()
    mock_get_client.return_value = mock_client

    firms_cols, firms_rows = _firms_result()
    places_cols, places_rows = _places_result()
    addrs_cols, addrs_rows = _addresses_result()

    qr = mock_client._QueryResult

    # Sequence of query() calls: firms, places, addresses
    mock_client.query.side_effect = [
        qr(firms_cols, firms_rows),
        qr(places_cols, places_rows),
        qr(addrs_cols, addrs_rows),
    ]
    mock_client.command.return_value = 0

    from infobel_pipeline.match import _run

    _run()

    # Verify insert was called
    mock_client.insert.assert_called_once()
    call_args = mock_client.insert.call_args
    inserted_data = call_args.kwargs.get("data") or call_args[1].get("data") or call_args[0][0]
    inserted_columns = (
        call_args.kwargs.get("column_names") or call_args[1].get("column_names") or call_args[0][1]
    )

    # Find the row for firm-A (company_id == "firm-A")
    col_idx = inserted_columns.index("company_id")
    firm_a_rows = [row for row in inserted_data if row[col_idx] == "firm-A"]
    assert len(firm_a_rows) == 1

    tier_idx = inserted_columns.index("confidence_tier")
    assert firm_a_rows[0][tier_idx] == "exact"

    type_idx = inserted_columns.index("match_type")
    assert firm_a_rows[0][type_idx] == "place"


@patch("infobel_pipeline.match.get_client")
def test_match_pipeline_address_only_fallback(mock_get_client):
    """Firm B should get an 'address_only' match against addr-1."""
    mock_client = _make_mock_client()
    mock_get_client.return_value = mock_client

    firms_cols, firms_rows = _firms_result()
    places_cols, places_rows = _places_result()
    addrs_cols, addrs_rows = _addresses_result()

    qr = mock_client._QueryResult

    mock_client.query.side_effect = [
        qr(firms_cols, firms_rows),
        qr(places_cols, places_rows),
        qr(addrs_cols, addrs_rows),
    ]
    mock_client.command.return_value = 0

    from infobel_pipeline.match import _run

    _run()

    call_args = mock_client.insert.call_args
    inserted_data = call_args.kwargs.get("data") or call_args[1].get("data") or call_args[0][0]
    inserted_columns = (
        call_args.kwargs.get("column_names") or call_args[1].get("column_names") or call_args[0][1]
    )

    col_idx = inserted_columns.index("company_id")
    firm_b_rows = [row for row in inserted_data if row[col_idx] == "firm-B"]
    assert len(firm_b_rows) == 1

    tier_idx = inserted_columns.index("confidence_tier")
    assert firm_b_rows[0][tier_idx] == "address_only"

    type_idx = inserted_columns.index("match_type")
    assert firm_b_rows[0][type_idx] == "address"


@patch("infobel_pipeline.match.get_client")
def test_match_pipeline_no_match(mock_get_client):
    """Firm C should get a 'no_match' result (no place or address in its postcode)."""
    mock_client = _make_mock_client()
    mock_get_client.return_value = mock_client

    firms_cols, firms_rows = _firms_result()
    places_cols, places_rows = _places_result()
    addrs_cols, addrs_rows = _addresses_result()

    qr = mock_client._QueryResult

    mock_client.query.side_effect = [
        qr(firms_cols, firms_rows),
        qr(places_cols, places_rows),
        qr(addrs_cols, addrs_rows),
    ]
    mock_client.command.return_value = 0

    from infobel_pipeline.match import _run

    _run()

    call_args = mock_client.insert.call_args
    inserted_data = call_args.kwargs.get("data") or call_args[1].get("data") or call_args[0][0]
    inserted_columns = (
        call_args.kwargs.get("column_names") or call_args[1].get("column_names") or call_args[0][1]
    )

    col_idx = inserted_columns.index("company_id")
    firm_c_rows = [row for row in inserted_data if row[col_idx] == "firm-C"]
    assert len(firm_c_rows) == 1

    tier_idx = inserted_columns.index("confidence_tier")
    assert firm_c_rows[0][tier_idx] == "no_match"

    type_idx = inserted_columns.index("match_type")
    assert firm_c_rows[0][type_idx] == "none"


@patch("infobel_pipeline.match.get_client")
def test_match_pipeline_produces_correct_row_count(mock_get_client):
    """The pipeline should produce exactly one result row per input firm."""
    mock_client = _make_mock_client()
    mock_get_client.return_value = mock_client

    firms_cols, firms_rows = _firms_result()
    places_cols, places_rows = _places_result()
    addrs_cols, addrs_rows = _addresses_result()

    qr = mock_client._QueryResult

    mock_client.query.side_effect = [
        qr(firms_cols, firms_rows),
        qr(places_cols, places_rows),
        qr(addrs_cols, addrs_rows),
    ]
    mock_client.command.return_value = 0

    from infobel_pipeline.match import _run

    _run()

    call_args = mock_client.insert.call_args
    inserted_data = call_args.kwargs.get("data") or call_args[1].get("data") or call_args[0][0]
    assert len(inserted_data) == 3  # one per firm


@patch("infobel_pipeline.match.get_client")
def test_match_pipeline_truncates_before_insert(mock_get_client):
    """The pipeline must TRUNCATE the match table before inserting."""
    mock_client = _make_mock_client()
    mock_get_client.return_value = mock_client

    firms_cols, firms_rows = _firms_result()
    places_cols, places_rows = _places_result()
    addrs_cols, addrs_rows = _addresses_result()

    qr = mock_client._QueryResult

    mock_client.query.side_effect = [
        qr(firms_cols, firms_rows),
        qr(places_cols, places_rows),
        qr(addrs_cols, addrs_rows),
    ]
    mock_client.command.return_value = 0

    from infobel_pipeline.match import _run

    _run()

    # Check that command() was called with TRUNCATE
    truncate_calls = [c for c in mock_client.command.call_args_list if "TRUNCATE" in str(c)]
    assert len(truncate_calls) >= 1
