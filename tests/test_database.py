"""Unit tests for database.py."""

import sqlite3
import time

from database import get_cached_aisle, init_db, override_aisle, upsert_cached_aisle


def test_upsert_and_get_cached_aisle(tmp_path):
    db_file = tmp_path / "test_cache.db"
    init_db(db_file)

    upsert_cached_aisle(
        store_id="modena_morane",
        normalized_query="latte scremato",
        department="Latticini",
        aisle="Corsia 3",
        aisle_number=3,
        matched_product="Latte Scremato Esselunga 1L",
        source="api",
        db_path=db_file,
    )

    hit = get_cached_aisle("modena_morane", "  Latte   Scremato ", db_path=db_file)
    assert hit is not None
    assert hit["department"] == "Latticini"
    assert hit["aisle"] == "Corsia 3"
    assert hit["aisle_number"] == 3
    assert hit["source"] == "api"
    assert hit["is_manual"] is False

    # Different store should be a miss
    assert get_cached_aisle("modena_canaletto", "latte scremato", db_path=db_file) is None


def test_ttl_expiration_for_non_manual_entries(tmp_path):
    db_file = tmp_path / "ttl_cache.db"
    init_db(db_file)

    upsert_cached_aisle(
        store_id="modena_morane",
        normalized_query="biscotti",
        department="Colazione",
        aisle="Corsia 5",
        aisle_number=5,
        matched_product="Biscotti frollini",
        source="scraper",
        db_path=db_file,
    )

    # Backdate updated_at by 31 days
    old_ts = time.time() - (31 * 86400)
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "UPDATE aisle_cache SET updated_at = ? WHERE normalized_query = ?",
            (old_ts, "biscotti"),
        )
        conn.commit()

    assert get_cached_aisle("modena_morane", "biscotti", ttl_days=30, db_path=db_file) is None
    assert get_cached_aisle("modena_morane", "biscotti", ttl_days=40, db_path=db_file) is not None


def test_manual_override_never_expires(tmp_path):
    db_file = tmp_path / "manual_cache.db"
    init_db(db_file)

    override_aisle(
        store_id="modena_canaletto",
        normalized_query="miele",
        department="Colazione",
        aisle="Corsia 6",
        db_path=db_file,
    )

    # Backdate updated_at by 365 days
    old_ts = time.time() - (365 * 86400)
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "UPDATE aisle_cache SET updated_at = ? WHERE normalized_query = ?",
            (old_ts, "miele"),
        )
        conn.commit()

    hit = get_cached_aisle("modena_canaletto", "miele", ttl_days=30, db_path=db_file)
    assert hit is not None
    assert hit["is_manual"] is True
    assert hit["source"] == "manual"
    assert hit["aisle"] == "Corsia 6"
    assert hit["aisle_number"] == 6
