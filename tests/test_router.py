"""Unit tests for router.py and stores_config.json."""

import pytest

from router import get_store_config, get_stores, optimize_route


def test_stores_config_contains_modena_stores():
    stores = get_stores()
    store_ids = {s["store_id"] for s in stores}
    assert "modena_morane" in store_ids
    assert "modena_canaletto" in store_ids

    morane = get_store_config("modena_morane")
    assert "Morane" in morane["name"]

    with pytest.raises(ValueError):
        get_store_config("unknown_store")


def test_optimize_route_esselunga_topology_and_s_shape():
    items = [
        {
            "raw_line": "Gelato alla vaniglia",
            "clean_query": "Gelato alla vaniglia",
            "owner_tag": None,
            "quantity": None,
            "department": "Surgelati",
            "aisle": None,
            "aisle_number": None,
            "source": "fallback",
        },
        {
            "raw_line": "Prosciutto cotto L",
            "clean_query": "Prosciutto cotto",
            "owner_tag": "L",
            "quantity": None,
            "department": "Gastronomia",
            "aisle": None,
            "aisle_number": None,
            "source": "api",
        },
        {
            "raw_line": "Biscotti TL x2",
            "clean_query": "Biscotti",
            "owner_tag": "TL",
            "quantity": "2x",
            "department": "Colazione",
            "aisle": "Corsia 7",
            "aisle_number": 7,
            "source": "cache",
        },
        {
            "raw_line": "Pasta 500g B",
            "clean_query": "Pasta 500g",
            "owner_tag": "B",
            "quantity": None,
            "department": "Dispensa",
            "aisle": "Corsia 2",
            "aisle_number": 2,
            "source": "api",
        },
        {
            "raw_line": "Mele Golden",
            "clean_query": "Mele Golden",
            "owner_tag": None,
            "quantity": None,
            "department": "Ortofrutta",
            "aisle": None,
            "aisle_number": None,
            "source": "api",
        },
        {
            "raw_line": "Detergente",
            "clean_query": "Detergente",
            "owner_tag": None,
            "quantity": None,
            "department": "Cura Casa",
            "aisle": "Corsia 11",
            "aisle_number": 11,
            "source": "api",
        },
        {
            "raw_line": "Oggetto misterioso",
            "clean_query": "Oggetto misterioso",
            "owner_tag": None,
            "quantity": None,
            "department": "Non trovato",
            "aisle": None,
            "aisle_number": None,
            "source": "fallback",
        },
    ]

    route = optimize_route(items, store_id="modena_morane")
    assert route["store_id"] == "modena_morane"
    assert route["total_items"] == 7

    labels = [s["label"] for s in route["sections"]]
    assert labels == [
        "Ingresso / Ortofrutta",
        "Corsia 2",
        "Corsia 7",
        "Corsia 11",
        "Banco Freschi / Macelleria / Pescheria / Gastronomia",
        "Surgelati",
        "Casse / Non trovato",
    ]

    # Check S-Shape serpentine alternating directions on visited aisles
    aisle_sections = [s for s in route["sections"] if s["kind"] == "aisle"]
    assert [s["direction"] for s in aisle_sections] == [
        "Ingresso -> Fondo",
        "Fondo -> Ingresso",
        "Ingresso -> Fondo",
    ]


def test_duplicate_product_different_tags_kept_distinct():
    items = [
        {
            "raw_line": "Latte B",
            "clean_query": "Latte",
            "owner_tag": "B",
            "quantity": None,
            "department": "Latticini",
            "aisle": "Corsia 3",
            "aisle_number": 3,
            "source": "cache",
        },
        {
            "raw_line": "2x Latte L",
            "clean_query": "Latte",
            "owner_tag": "L",
            "quantity": "2x",
            "department": "Latticini",
            "aisle": "Corsia 3",
            "aisle_number": 3,
            "source": "cache",
        },
    ]

    route = optimize_route(items, store_id="modena_canaletto")
    assert len(route["sections"]) == 1
    corsia3 = route["sections"][0]
    assert corsia3["label"] == "Corsia 3"
    assert len(corsia3["items"]) == 2
    assert [(it["owner_tag"], it["quantity"]) for it in corsia3["items"]] == [
        ("B", None),
        ("L", "2x"),
    ]
