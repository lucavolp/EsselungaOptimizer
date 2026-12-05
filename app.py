"""FastAPI web application for Esselunga Optimizer."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import database
import parser as list_parser
import router
import scraper

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
LOOKUP_CONCURRENCY = 4


class OptimizeRequest(BaseModel):
    store_id: str = Field(..., min_length=1)
    raw_list: str = Field(default="")


class CacheOverrideRequest(BaseModel):
    store_id: str = Field(..., min_length=1)
    clean_query: str = Field(..., min_length=1)
    department: str = Field(..., min_length=1)
    aisle: str | None = Field(default=None)
    aisle_number: int | None = Field(default=None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db_path = getattr(app.state, "db_path", database.DEFAULT_DB_PATH)
    database.init_db(db_path=db_path)
    yield


app = FastAPI(
    title="Esselunga Optimizer",
    description="Ottimizzatore del percorso spesa per Esselunga Modena",
    version="1.0.0",
    lifespan=lifespan,
)
app.state.db_path = database.DEFAULT_DB_PATH

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def _get_db_path() -> Path | str:
    return getattr(app.state, "db_path", database.DEFAULT_DB_PATH)


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    """Serve the mobile-first PWA shell."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/stores")
async def list_stores() -> dict[str, Any]:
    """Return configured Esselunga stores."""
    return {"stores": router.get_stores()}


@app.post("/api/optimize")
async def optimize_shopping_list(payload: OptimizeRequest) -> dict[str, Any]:
    """Parse raw list, resolve aisles via cache/scraper, and return S-Shape optimized route."""
    try:
        router.get_store_config(payload.store_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    parsed_items = list_parser.parse_list(payload.raw_list)
    if not parsed_items:
        return router.optimize_route([], store_id=payload.store_id)

    db_path = _get_db_path()
    database.init_db(db_path=db_path)

    resolved_by_query: dict[str, dict[str, Any]] = {}
    misses: dict[str, str] = {}

    for item in parsed_items:
        norm_q = item["normalized_query"]
        if norm_q in resolved_by_query or norm_q in misses:
            continue
        cached = database.get_cached_aisle(
            payload.store_id, norm_q, db_path=db_path
        )
        if cached is not None:
            resolved_by_query[norm_q] = {
                "department": cached["department"],
                "aisle": cached["aisle"],
                "aisle_number": cached["aisle_number"],
                "matched_product": cached["matched_product"],
                "source": "manual" if cached.get("is_manual") else "cache",
            }
        else:
            misses[norm_q] = item["clean_query"]

    if misses:
        semaphore = asyncio.Semaphore(LOOKUP_CONCURRENCY)

        async def _lookup_one(norm_q: str, clean_q: str) -> tuple[str, dict[str, Any]]:
            async with semaphore:
                res = await scraper.lookup_product_aisle(clean_q, payload.store_id)
                return norm_q, res

        lookup_results = await asyncio.gather(
            *[_lookup_one(nq, cq) for nq, cq in misses.items()]
        )

        for norm_q, res in lookup_results:
            department = res.get("department") or "Non trovato"
            aisle = res.get("aisle")
            aisle_number = res.get("aisle_number")
            matched_product = res.get("matched_product")
            source = res.get("source") or "fallback"

            database.upsert_cached_aisle(
                store_id=payload.store_id,
                normalized_query=norm_q,
                department=department,
                aisle=aisle,
                aisle_number=aisle_number,
                matched_product=matched_product,
                source=source,
                is_manual=False,
                db_path=db_path,
            )
            resolved_by_query[norm_q] = {
                "department": department,
                "aisle": aisle,
                "aisle_number": aisle_number,
                "matched_product": matched_product,
                "source": source,
            }

    enriched_items: list[dict[str, Any]] = []
    for item in parsed_items:
        loc = resolved_by_query[item["normalized_query"]]
        enriched_items.append(
            {
                "raw_line": item["raw_line"],
                "clean_query": item["clean_query"],
                "normalized_query": item["normalized_query"],
                "owner_tag": item["owner_tag"],
                "quantity": item["quantity"],
                "department": loc["department"],
                "aisle": loc["aisle"],
                "aisle_number": loc["aisle_number"],
                "matched_product": loc["matched_product"],
                "source": loc["source"],
            }
        )

    return router.optimize_route(enriched_items, store_id=payload.store_id)


@app.post("/api/cache/override")
async def override_cache_entry(payload: CacheOverrideRequest) -> dict[str, Any]:
    """Manually override department/aisle for (store_id, clean_query)."""
    try:
        router.get_store_config(payload.store_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    parsed = list_parser.parse_line(payload.clean_query)
    normalized_query = parsed["normalized_query"] or " ".join(
        payload.clean_query.lower().split()
    )

    db_path = _get_db_path()
    entry = database.override_aisle(
        store_id=payload.store_id,
        normalized_query=normalized_query,
        department=payload.department.strip(),
        aisle=payload.aisle.strip() if payload.aisle else None,
        aisle_number=payload.aisle_number,
        db_path=db_path,
    )
    return {"status": "ok", "item": entry}
