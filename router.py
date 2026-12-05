"""S-Shape supermarket route optimizer for Esselunga Modena stores."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "stores_config.json"

_AISLE_NUM_RE = re.compile(r"(\d+)")

# Keyword mapping from department/aisle text to canonical perimeter zone IDs
_ZONE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    (
        "ingresso_ortofrutta",
        (
            "ingresso",
            "ortofrutta",
            "frutta",
            "verdura",
            "fiori",
            "piante",
            "biologico fresco",
        ),
    ),
    (
        "surgelati",
        (
            "surgelat",
            "gelat",
            "frozen",
        ),
    ),
    (
        "banco_freschi",
        (
            "banco freschi",
            "freschi",
            "macelleria",
            "carne",
            "carni",
            "pescheria",
            "pesce",
            "gastronomia",
            "salumi",
            "salumeria",
            "formaggi",
            "panetteria",
            "pane",
            "pasticceria",
            "rosticceria",
            "latticini",
            "yogurt",
            "uova",
        ),
    ),
    (
        "casse_non_trovato",
        (
            "casse",
            "cassa",
            "non trovato",
            "sconosciuto",
            "unknown",
            "altro",
        ),
    ),
]

_DEFAULT_ZONE_LABELS = {
    "ingresso_ortofrutta": ("Ingresso / Ortofrutta", "Ingresso -> Reparto Freschi"),
    "banco_freschi": (
        "Banco Freschi / Macelleria / Pescheria / Gastronomia",
        "Perimetro Fondo",
    ),
    "surgelati": ("Surgelati", "Verso le Casse"),
    "casse_non_trovato": ("Casse / Non trovato", "Fine percorso"),
}


def load_stores_config(config_path: str | Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load and return the full stores configuration JSON."""
    with Path(config_path).open("r", encoding="utf-8") as fh:
        return json.load(fh)


def get_stores(config_path: str | Path = DEFAULT_CONFIG_PATH) -> list[dict[str, Any]]:
    """Return the list of configured stores."""
    data = load_stores_config(config_path)
    return list(data.get("stores", []))


def get_store_config(
    store_id: str, config_path: str | Path = DEFAULT_CONFIG_PATH
) -> dict[str, Any]:
    """Return configuration for a specific store_id, or raise ValueError."""
    for store in get_stores(config_path):
        if store.get("store_id") == store_id:
            return store
    raise ValueError(f"Unknown store_id: {store_id}")


def _extract_aisle_number(item: dict[str, Any]) -> int | None:
    aisle_num = item.get("aisle_number")
    if isinstance(aisle_num, int) and aisle_num > 0:
        return aisle_num
    aisle_str = item.get("aisle")
    if isinstance(aisle_str, str):
        match = _AISLE_NUM_RE.search(aisle_str)
        if match:
            val = int(match.group(1))
            if val > 0:
                return val
    return None


def _classify_zone(department: str | None) -> str:
    text = (department or "").strip().lower()
    if not text:
        return "casse_non_trovato"
    for zone_id, keywords in _ZONE_KEYWORDS:
        if any(kw in text for kw in keywords):
            return zone_id
    return "casse_non_trovato"


def _normalize_item(item: dict[str, Any]) -> dict[str, Any]:
    clean_query = item.get("clean_query", "")
    normalized_query = item.get("normalized_query") or " ".join(clean_query.lower().split())
    aisle_number = _extract_aisle_number(item)
    aisle = item.get("aisle")
    if aisle is None and aisle_number is not None:
        aisle = f"Corsia {aisle_number}"

    return {
        "raw_line": item.get("raw_line", clean_query),
        "clean_query": clean_query,
        "normalized_query": normalized_query,
        "owner_tag": item.get("owner_tag"),
        "quantity": item.get("quantity"),
        "department": item.get("department") or "Non trovato",
        "aisle": aisle,
        "aisle_number": aisle_number,
        "matched_product": item.get("matched_product"),
        "source": item.get("source", "fallback"),
    }


def optimize_route(
    items: list[dict[str, Any]],
    store_id: str = "modena_morane",
    config_path: str | Path = DEFAULT_CONFIG_PATH,
) -> dict[str, Any]:
    """Order shopping list items following Esselunga topology and S-Shape aisle routing.

    Topology order:
      1. Ingresso / Ortofrutta
      2. Corsie numerate 1..N (S-Shape serpentine: alternating Ingresso -> Fondo / Fondo -> Ingresso)
      3. Banco Freschi / Macelleria / Pescheria / Gastronomia
      4. Surgelati
      5. Casse / Non trovato

    Duplicate products with different owner tags or quantities are preserved as distinct entries.
    """
    store_cfg = get_store_config(store_id, config_path=config_path)
    zone_meta: dict[str, tuple[str, str]] = dict(_DEFAULT_ZONE_LABELS)
    for z in store_cfg.get("zones", []):
        zid = z.get("id")
        if zid and zid in zone_meta:
            zone_meta[zid] = (z.get("label", zone_meta[zid][0]), z.get("direction", zone_meta[zid][1]))

    zone_buckets: dict[str, list[dict[str, Any]]] = {
        "ingresso_ortofrutta": [],
        "banco_freschi": [],
        "surgelati": [],
        "casse_non_trovato": [],
    }
    aisle_buckets: dict[int, list[dict[str, Any]]] = {}

    normalized_items = [_normalize_item(it) for it in items]
    for norm_item in normalized_items:
        aisle_num = norm_item["aisle_number"]
        if aisle_num is not None:
            aisle_buckets.setdefault(aisle_num, []).append(norm_item)
        else:
            zone_id = _classify_zone(norm_item.get("department"))
            zone_buckets[zone_id].append(norm_item)

    sections: list[dict[str, Any]] = []

    def _add_zone_section(zone_id: str) -> None:
        bucket = zone_buckets[zone_id]
        if not bucket:
            return
        label, direction = zone_meta[zone_id]
        sections.append(
            {
                "id": f"zone:{zone_id}",
                "label": label,
                "kind": "zone",
                "aisle_number": None,
                "direction": direction,
                "items": bucket,
            }
        )

    # 1. Ingresso / Ortofrutta
    _add_zone_section("ingresso_ortofrutta")

    # 2. Corsie numerate (S-Shape serpentine)
    for visit_idx, aisle_num in enumerate(sorted(aisle_buckets.keys())):
        direction = "Ingresso -> Fondo" if visit_idx % 2 == 0 else "Fondo -> Ingresso"
        sections.append(
            {
                "id": f"aisle:{aisle_num}",
                "label": f"Corsia {aisle_num}",
                "kind": "aisle",
                "aisle_number": aisle_num,
                "direction": direction,
                "items": aisle_buckets[aisle_num],
            }
        )

    # 3. Banco Freschi / Macelleria / Pescheria / Gastronomia
    _add_zone_section("banco_freschi")

    # 4. Surgelati
    _add_zone_section("surgelati")

    # 5. Casse / Non trovato
    _add_zone_section("casse_non_trovato")

    return {
        "store_id": store_cfg["store_id"],
        "store_name": store_cfg["name"],
        "total_items": len(normalized_items),
        "sections": sections,
    }
