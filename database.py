"""SQLite cache with configurable TTL and manual overrides for product aisles."""

from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "esselunga_cache.db"
DEFAULT_TTL_DAYS = 30

_AISLE_NUM_RE = re.compile(r"(\d+)")


def _normalize_query(query: str) -> str:
    return " ".join(query.lower().split())


def _extract_aisle_number(aisle: str | None) -> int | None:
    if not aisle:
        return None
    match = _AISLE_NUM_RE.search(aisle)
    return int(match.group(1)) if match else None


def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: str | Path = DEFAULT_DB_PATH) -> None:
    """Initialize the SQLite database and create the aisle_cache table if needed."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS aisle_cache (
                store_id TEXT NOT NULL,
                normalized_query TEXT NOT NULL,
                department TEXT NOT NULL,
                aisle TEXT,
                aisle_number INTEGER,
                matched_product TEXT,
                source TEXT NOT NULL,
                is_manual INTEGER NOT NULL DEFAULT 0,
                updated_at REAL NOT NULL,
                PRIMARY KEY (store_id, normalized_query)
            )
            """
        )
        conn.commit()


def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "store_id": row["store_id"],
        "normalized_query": row["normalized_query"],
        "department": row["department"],
        "aisle": row["aisle"],
        "aisle_number": row["aisle_number"],
        "matched_product": row["matched_product"],
        "source": row["source"],
        "is_manual": bool(row["is_manual"]),
        "updated_at": float(row["updated_at"]),
    }


def get_cached_aisle(
    store_id: str,
    normalized_query: str,
    ttl_days: int | float | None = DEFAULT_TTL_DAYS,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any] | None:
    """Return cached aisle entry for (store_id, normalized_query) if present and not expired.

    Manual overrides (is_manual=True) never expire regardless of ttl_days.
    """
    init_db(db_path)
    norm_q = _normalize_query(normalized_query)

    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT store_id, normalized_query, department, aisle, aisle_number,
                   matched_product, source, is_manual, updated_at
            FROM aisle_cache
            WHERE store_id = ? AND normalized_query = ?
            """,
            (store_id, norm_q),
        ).fetchone()

    if row is None:
        return None

    result = _row_to_dict(row)
    if result["is_manual"]:
        return result

    if ttl_days is not None:
        age_seconds = time.time() - result["updated_at"]
        if age_seconds > float(ttl_days) * 86400.0:
            return None

    return result


def upsert_cached_aisle(
    store_id: str,
    normalized_query: str,
    department: str,
    aisle: str | None,
    aisle_number: int | None,
    matched_product: str | None,
    source: str,
    is_manual: bool = False,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Insert or update a cached aisle mapping for (store_id, normalized_query)."""
    init_db(db_path)
    norm_q = _normalize_query(normalized_query)
    if aisle_number is None and aisle:
        aisle_number = _extract_aisle_number(aisle)

    now = time.time()
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO aisle_cache (
                store_id, normalized_query, department, aisle, aisle_number,
                matched_product, source, is_manual, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(store_id, normalized_query) DO UPDATE SET
                department = excluded.department,
                aisle = excluded.aisle,
                aisle_number = excluded.aisle_number,
                matched_product = excluded.matched_product,
                source = excluded.source,
                is_manual = excluded.is_manual,
                updated_at = excluded.updated_at
            """,
            (
                store_id,
                norm_q,
                department,
                aisle,
                aisle_number,
                matched_product,
                source,
                1 if is_manual else 0,
                now,
            ),
        )
        conn.commit()

    return {
        "store_id": store_id,
        "normalized_query": norm_q,
        "department": department,
        "aisle": aisle,
        "aisle_number": aisle_number,
        "matched_product": matched_product,
        "source": source,
        "is_manual": bool(is_manual),
        "updated_at": now,
    }


def override_aisle(
    store_id: str,
    normalized_query: str,
    department: str,
    aisle: str | None = None,
    aisle_number: int | None = None,
    matched_product: str | None = None,
    db_path: str | Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Persist a manual aisle/department override that never expires with TTL."""
    return upsert_cached_aisle(
        store_id=store_id,
        normalized_query=normalized_query,
        department=department,
        aisle=aisle,
        aisle_number=aisle_number,
        matched_product=matched_product,
        source="manual",
        is_manual=True,
        db_path=db_path,
    )
