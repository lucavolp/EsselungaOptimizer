"""Unit tests for Esselunga scraper with mocked HTTP transport."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

import scraper
from scraper import EsselungaClient, heuristic_fallback, lookup_product_aisle

REQUIRED_KEYS = {
    "query",
    "store_id",
    "department",
    "aisle",
    "aisle_number",
    "matched_product",
    "confidence",
    "source",
}


def _make_mock_client(handler) -> httpx.AsyncClient:
    transport = httpx.MockTransport(handler)
    return httpx.AsyncClient(transport=transport, headers=scraper.DEFAULT_HEADERS)


def test_majority_vote_across_top_results():
    """Top 4 results: 3 Pasta + 1 outlier Snack -> majority vote picks Pasta, Riso e Sughi."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/store/home"):
            return httpx.Response(200, text="<html>ok</html>")
        if url.endswith("/search/facet"):
            return httpx.Response(
                200,
                json={
                    "displayables": {
                        "entities": [
                            {"code": "101", "description": "Snack Pasta Croccante 100 g"},
                            {"code": "102", "description": "Barilla Pasta Penne Rigate 500 g"},
                            {"code": "103", "description": "Esselunga Pasta Fusilli 500 g"},
                            {"code": "104", "description": "De Cecco Pasta Spaghetti 500 g"},
                        ]
                    }
                },
            )
        if "/detail/code/101/breadcrumbs" in url:
            return httpx.Response(
                200,
                json={"breadcrumbs": [{"level": 1, "label": "SUPERMERCATO"}, {"level": 2, "label": "Snack Salati"}]},
            )
        if "/breadcrumbs" in url:
            return httpx.Response(
                200,
                json={"breadcrumbs": [{"level": 1, "label": "SUPERMERCATO"}, {"level": 2, "label": "Pasta, Riso e Sughi"}]},
            )
        return httpx.Response(404)

    async def _run():
        http_client = _make_mock_client(handler)
        client = EsselungaClient(min_delay_seconds=0.0, http_client=http_client)
        try:
            res = await client.lookup_product_aisle("pasta penne", "modena_morane")
        finally:
            await http_client.aclose()
        return res

    result = asyncio.run(_run())
    assert set(result.keys()) == REQUIRED_KEYS
    assert result["query"] == "pasta penne"
    assert result["store_id"] == "modena_morane"
    assert result["department"] == "Pasta, Riso e Sughi"
    assert result["aisle"] == "Corsia 2"
    assert result["aisle_number"] == 2
    assert result["matched_product"] == "Barilla Pasta Penne Rigate 500 g"
    assert 0.5 <= result["confidence"] <= 1.0
    assert result["source"] == "api"


def test_perimeter_department_has_no_aisle_number():
    """Perimeter zones (Frutta, Surgelati, Latte) keep aisle=None and aisle_number=None."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/store/home"):
            return httpx.Response(200, text="ok")
        if url.endswith("/search/facet"):
            return httpx.Response(
                200,
                json={
                    "displayables": {
                        "entities": [
                            {"code": "201", "description": "Mela Melinda Golden 2 kg"},
                            {"code": "202", "description": "Mela Fuji Confezionata 1 kg"},
                        ]
                    }
                },
            )
        if "/breadcrumbs" in url:
            return httpx.Response(
                200,
                json={"breadcrumbs": [{"level": 1, "label": "SUPERMERCATO"}, {"level": 2, "label": "Frutta"}]},
            )
        return httpx.Response(404)

    async def _run():
        http_client = _make_mock_client(handler)
        client = EsselungaClient(min_delay_seconds=0.0, http_client=http_client)
        try:
            return await client.lookup_product_aisle("mele", "modena_canaletto")
        finally:
            await http_client.aclose()

    result = asyncio.run(_run())
    assert result["department"] == "Frutta"
    assert result["aisle"] is None
    assert result["aisle_number"] is None
    assert result["source"] == "api"


def test_session_refresh_on_401():
    """If search/facet returns 401, client refreshes session and retries cleanly."""
    calls = {"facet": 0, "home": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/store/home"):
            calls["home"] += 1
            return httpx.Response(200, text="ok")
        if url.endswith("/search/facet"):
            calls["facet"] += 1
            if calls["facet"] == 1:
                return httpx.Response(401, json={"code": "ECOM-999"})
            return httpx.Response(
                200,
                json={"displayables": {"entities": [{"code": "301", "description": "Levissima Acqua Naturale 2L"}]}},
            )
        if "/breadcrumbs" in url:
            return httpx.Response(
                200,
                json={"breadcrumbs": [{"level": 1, "label": "SUPERMERCATO"}, {"level": 2, "label": "Acqua, bibite e birra"}]},
            )
        return httpx.Response(404)

    async def _run():
        http_client = _make_mock_client(handler)
        client = EsselungaClient(min_delay_seconds=0.0, http_client=http_client)
        try:
            return await client.lookup_product_aisle("acqua", "modena_morane")
        finally:
            await http_client.aclose()

    result = asyncio.run(_run())
    assert calls["home"] == 2
    assert calls["facet"] == 2
    assert result["department"] == "Acqua, bibite e birra"
    assert result["aisle"] == "Corsia 5"
    assert result["aisle_number"] == 5
    assert result["source"] == "api"


def test_api_failure_falls_back_cleanly():
    """HTTP 500 or connection error must never crash and must return heuristic fallback."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="Service Unavailable")

    async def _run():
        http_client = _make_mock_client(handler)
        client = EsselungaClient(min_delay_seconds=0.0, http_client=http_client)
        try:
            return await client.lookup_product_aisle("detersivo piatti", "modena_canaletto")
        finally:
            await http_client.aclose()

    result = asyncio.run(_run())
    assert set(result.keys()) == REQUIRED_KEYS
    assert result["source"] == "fallback"
    assert result["department"] == "Cura Casa e Detersivi"
    assert result["aisle"] == "Corsia 7"
    assert result["aisle_number"] == 7
    assert result["matched_product"] is None


def test_unknown_product_fallback():
    """Unrecognized query returns Non trovato with confidence 0.0."""
    res = heuristic_fallback("xyzzyqwerty999", "modena_morane")
    assert set(res.keys()) == REQUIRED_KEYS
    assert res["department"] == "Non trovato"
    assert res["aisle"] is None
    assert res["aisle_number"] is None
    assert res["confidence"] == 0.0
    assert res["source"] == "fallback"


def test_empty_query_fallback():
    """Empty or whitespace query returns Non trovato without hitting network."""

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("Network should not be called for empty query")

    async def _run():
        http_client = _make_mock_client(handler)
        client = EsselungaClient(min_delay_seconds=0.0, http_client=http_client)
        try:
            return await client.lookup_product_aisle("   ", "modena_morane")
        finally:
            await http_client.aclose()

    result = asyncio.run(_run())
    assert result["department"] == "Non trovato"
    assert result["source"] == "fallback"


def test_rate_limiting_enforces_delay():
    """Consecutive requests respect min_delay_seconds."""

    async def _run():
        client = EsselungaClient(min_delay_seconds=0.05)
        try:
            t0 = time.monotonic()
            await client._polite_wait()
            await client._polite_wait()
            await client._polite_wait()
            return time.monotonic() - t0
        finally:
            await client.close()

    elapsed = asyncio.run(_run())
    assert elapsed >= 0.09


def test_module_level_lookup_uses_default_client(monkeypatch):
    """Module-level lookup_product_aisle delegates to default client."""

    async def fake_lookup(query: str, store_id: str) -> dict:
        return {
            "query": query,
            "store_id": store_id,
            "department": "Dispensa",
            "aisle": "Corsia 3",
            "aisle_number": 3,
            "matched_product": "Tonno Rio Mare",
            "confidence": 0.9,
            "source": "api",
        }

    class DummyClient:
        async def lookup_product_aisle(self, query: str, store_id: str) -> dict:
            return await fake_lookup(query, store_id)

    monkeypatch.setattr(scraper, "_get_default_client", lambda: DummyClient())
    res = asyncio.run(lookup_product_aisle("tonno", "modena_morane"))
    assert res["department"] == "Dispensa"
    assert res["aisle_number"] == 3
