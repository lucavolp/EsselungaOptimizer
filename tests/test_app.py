"""Tests for the FastAPI web application (app.py)."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

import app as web_app
import database


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test_cache.db"
    web_app.app.state.db_path = db_file
    database.init_db(db_path=db_file)
    with TestClient(web_app.app) as test_client:
        yield test_client


def test_serve_index(client: TestClient) -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "Esselunga Optimizer" in resp.text


def test_list_stores(client: TestClient) -> None:
    resp = client.get("/api/stores")
    assert resp.status_code == 200
    data = resp.json()
    store_ids = [s["store_id"] for s in data["stores"]]
    assert "modena_morane" in store_ids
    assert "modena_canaletto" in store_ids


def test_optimize_unknown_store(client: TestClient) -> None:
    resp = client.post(
        "/api/optimize",
        json={"store_id": "modena_inesistente", "raw_list": "Latte B"},
    )
    assert resp.status_code == 404


def test_optimize_empty_list(client: TestClient) -> None:
    resp = client.post(
        "/api/optimize",
        json={"store_id": "modena_morane", "raw_list": "   \n  "},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_items"] == 0
    assert data["sections"] == []


def test_optimize_uses_cache_and_deduplicates_lookups(client: TestClient) -> None:
    async def fake_lookup(query: str, store_id: str) -> dict:
        q = query.lower()
        if "latte" in q:
            return {
                "query": query,
                "store_id": store_id,
                "department": "Latticini e Freschi",
                "aisle": "Corsia 2",
                "aisle_number": 2,
                "matched_product": "Latte Scremato Esselunga",
                "confidence": 0.95,
                "source": "api",
            }
        return {
            "query": query,
            "store_id": store_id,
            "department": "Ortofrutta",
            "aisle": None,
            "aisle_number": None,
            "matched_product": "Banane",
            "confidence": 0.9,
            "source": "api",
        }

    with patch("app.scraper.lookup_product_aisle", new=AsyncMock(side_effect=fake_lookup)) as mock_lookup:
        resp1 = client.post(
            "/api/optimize",
            json={
                "store_id": "modena_morane",
                "raw_list": "2x Latte scremato B\nLatte scremato L\nBanane 1kg T",
            },
        )
        assert resp1.status_code == 200
        data1 = resp1.json()
        assert data1["total_items"] == 3
        assert mock_lookup.await_count == 2  # "latte scremato" deduplicated

        # Order: Ingresso/Ortofrutta first, then Corsia 2
        assert data1["sections"][0]["id"] == "zone:ingresso_ortofrutta"
        assert data1["sections"][1]["id"] == "aisle:2"
        assert data1["sections"][1]["direction"] == "Ingresso -> Fondo"
        aisle2_items = data1["sections"][1]["items"]
        assert len(aisle2_items) == 2
        assert aisle2_items[0]["owner_tag"] == "B"
        assert aisle2_items[0]["quantity"] == "2x"
        assert aisle2_items[1]["owner_tag"] == "L"
        assert aisle2_items[1]["quantity"] is None

        # Second call should hit SQLite cache and NOT call scraper
        resp2 = client.post(
            "/api/optimize",
            json={
                "store_id": "modena_morane",
                "raw_list": "Latte scremato B",
            },
        )
        assert resp2.status_code == 200
        data2 = resp2.json()
        assert mock_lookup.await_count == 2
        assert data2["sections"][0]["items"][0]["source"] == "cache"


def test_cache_override_updates_route(client: TestClient) -> None:
    override_resp = client.post(
        "/api/cache/override",
        json={
            "store_id": "modena_canaletto",
            "clean_query": "Fette wasa",
            "department": "Corsie",
            "aisle": "Corsia 7",
        },
    )
    assert override_resp.status_code == 200
    assert override_resp.json()["item"]["is_manual"] is True
    assert override_resp.json()["item"]["aisle_number"] == 7

    with patch("app.scraper.lookup_product_aisle", new=AsyncMock()) as mock_lookup:
        opt_resp = client.post(
            "/api/optimize",
            json={
                "store_id": "modena_canaletto",
                "raw_list": "Fette wasa TL",
            },
        )
        assert opt_resp.status_code == 200
        mock_lookup.assert_not_awaited()
        data = opt_resp.json()
        assert data["sections"][0]["id"] == "aisle:7"
        item = data["sections"][0]["items"][0]
        assert item["source"] == "manual"
        assert item["owner_tag"] == "TL"
