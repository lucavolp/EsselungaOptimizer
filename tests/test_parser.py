"""Unit tests for parser.py."""

import pytest

from parser import parse_line, parse_list


@pytest.mark.parametrize(
    ("raw", "expected_query", "expected_norm", "expected_owner", "expected_qty"),
    [
        ("2x Latte scremato B", "Latte scremato", "latte scremato", "B", "2x"),
        ("3 Latte scremato B", "Latte scremato", "latte scremato", "B", "3x"),
        ("Miele L (2)", "Miele", "miele", "L", "2x"),
        ("biscotti TL x2", "biscotti", "biscotti", "TL", "2x"),
        ("grana LB 2x", "grana", "grana", "LB", "2x"),
        ("Fette wasa", "Fette wasa", "fette wasa", None, None),
        ("Acqua minerale (B)", "Acqua minerale", "acqua minerale", "B", None),
        ("Caffè macinato (LT) 3x", "Caffè macinato", "caffè macinato", "LT", "3x"),
        ("Succo di frutta (tl)", "Succo di frutta", "succo di frutta", "TL", None),
        ("Pane integrale 4", "Pane integrale", "pane integrale", None, "4x"),
        ("Latte intero (bt) x3", "Latte intero", "latte intero", "BT", "3x"),
        ("- 2x Mele Fuji L", "Mele Fuji", "mele fuji", "L", "2x"),
    ],
)
def test_parse_line_critical_cases(
    raw: str,
    expected_query: str,
    expected_norm: str,
    expected_owner: str | None,
    expected_qty: str | None,
):
    result = parse_line(raw)
    assert result["clean_query"] == expected_query
    assert result["normalized_query"] == expected_norm
    assert result["owner_tag"] == expected_owner
    assert result["quantity"] == expected_qty


@pytest.mark.parametrize(
    ("raw", "expected_query", "expected_owner", "expected_qty"),
    [
        ("Yogurt greco", "Yogurt greco", None, None),
        ("Kebab di pollo", "Kebab di pollo", None, None),
        ("Latte intero", "Latte intero", None, None),
        ("Tonno in scatola", "Tonno in scatola", None, None),
        ("Tabasco piccante", "Tabasco piccante", None, None),
    ],
)
def test_does_not_extract_letters_inside_words(
    raw: str,
    expected_query: str,
    expected_owner: str | None,
    expected_qty: str | None,
):
    result = parse_line(raw)
    assert result["clean_query"] == expected_query
    assert result["owner_tag"] == expected_owner
    assert result["quantity"] == expected_qty


@pytest.mark.parametrize(
    ("raw", "expected_query", "expected_owner", "expected_qty"),
    [
        ("Pasta Barilla 500g B", "Pasta Barilla 500g", "B", None),
        ("Farina 1kg L 2x", "Farina 1kg", "L", "2x"),
        ("Acqua naturale 1.5L", "Acqua naturale 1.5L", None, None),
        ("Birra Moretti 6x33cl T", "Birra Moretti 6x33cl", "T", None),
        ("Panna da cucina 250ml LB", "Panna da cucina 250ml", "LB", None),
        ("Latte parzialmente scremato 1l", "Latte parzialmente scremato 1l", None, None),
        ("Latte 1 l B", "Latte 1 l", "B", None),
        ("Acqua 1.5 lt TL (2)", "Acqua 1.5 lt", "TL", "2x"),
    ],
)
def test_weights_and_volumes_stay_in_clean_query(
    raw: str,
    expected_query: str,
    expected_owner: str | None,
    expected_qty: str | None,
):
    result = parse_line(raw)
    assert result["clean_query"] == expected_query
    assert result["owner_tag"] == expected_owner
    assert result["quantity"] == expected_qty


def test_parse_list_skips_empty_lines_and_preserves_order():
    text = """
    2x Latte scremato B

       
    Miele L (2)
    Fette wasa
    """
    items = parse_list(text)
    assert len(items) == 3
    assert [it["clean_query"] for it in items] == [
        "Latte scremato",
        "Miele",
        "Fette wasa",
    ]
    assert [it["owner_tag"] for it in items] == ["B", "L", None]
    assert [it["quantity"] for it in items] == ["2x", "2x", None]
