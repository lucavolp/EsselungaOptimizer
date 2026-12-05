"""Esselunga product-to-department/aisle lookup client with rate limiting and fallback."""

from __future__ import annotations

import asyncio
import difflib
import logging
import re
import time
import weakref
from collections import Counter
from typing import Any

import httpx

logger = logging.getLogger(__name__)

BASE_URL = "https://spesaonline.esselunga.it"
HOME_URL = f"{BASE_URL}/commerce/nav/supermercato/store/home"
SEARCH_FACET_URL = f"{BASE_URL}/commerce/resources/search/facet"
BREADCRUMBS_URL_TEMPLATE = f"{BASE_URL}/commerce/resources/displayable/detail/code/{{code}}/breadcrumbs"

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Content-Type": "application/json;charset=UTF-8",
    "Origin": BASE_URL,
    "Referer": HOME_URL,
    "X-PAGE-PATH": "supermercato",
}

# Real Modena store metadata discovered from /commerce/resources/onboarding/drives/
STORE_METADATA: dict[str, dict[str, Any]] = {
    "modena_morane": {
        "esselunga_id": 1027,
        "esselunga_code": "464",
        "esselunga_name": "MODL",
        "aisle_count": 14,
    },
    "modena_canaletto": {
        "esselunga_id": 1081,
        "esselunga_code": "469",
        "esselunga_name": "ETTL",
        "aisle_count": 12,
    },
}

# Canonical Esselunga departments -> typical numbered aisle (None = perimeter zone)
DEPARTMENT_AISLE_MAP: dict[str, int | None] = {
    # Perimeter: Ingresso / Ortofrutta
    "frutta": None,
    "verdura": None,
    "frutta e verdura": None,
    "ortofrutta": None,
    "fiori e piante": None,
    # Perimeter: Banco Freschi / Latticini / Macelleria / Pescheria / Panetteria
    "latte, yogurt e uova": None,
    "salumi e formaggi": None,
    "carne": None,
    "macelleria": None,
    "pesce": None,
    "pescheria": None,
    "pane e pasticceria": None,
    "gastronomia": None,
    "gastronomia e piatti pronti": None,
    # Numbered dry-goods / beverage / household aisles
    "caffè, colazione e merende": 1,
    "biscotti e merendine": 1,
    "pasta, riso e sughi": 2,
    "condimenti e conserve": 3,
    "dispensa": 3,
    "olio, aceto e spezie": 3,
    "snack salati": 4,
    "patatine e snack": 4,
    "acqua, bibite e birra": 5,
    "vini e liquori": 6,
    "cura casa e detersivi": 7,
    "cura persona": 8,
    "prima infanzia": 9,
    "animali": 10,
    # Perimeter: Surgelati
    "surgelati e gelati": None,
    "surgelati": None,
}

# Heuristic fallback rules: (keywords_tuple, canonical_department, default_aisle_or_none)
_FALLBACK_RULES: list[tuple[tuple[str, ...], str, int | None]] = [
    (
        ("mela", "mele", "pera", "pere", "banana", "banane", "arancia", "arance", "limone", "limoni",
         "fragole", "uva", "kiwi", "insalata", "pomodoro", "pomodori", "zucchine", "patate",
         "carote", "cipolle", "aglio", "verdur", "frutta", "basilico", "prezzemolo"),
        "Frutta e Verdura",
        None,
    ),
    (
        ("surgelat", "gelat", "ghiacciol", "cono ", "coni ", "piselli surg", "spinaci surg",
         "bastoncini", "pizza surg"),
        "Surgelati e Gelati",
        None,
    ),
    (
        ("latte", "yogurt", "kefir", "uova", "uovo", "burro", "panna fresca", "ricotta",
         "mozzarella", "parmigiano", "grana", "pecorino", "formaggi", "formaggio", "stracchino",
         "prosciutto", "salame", "mortadella", "bresaola", "speck", "affettat", "salumi",
         "pollo", "tacchino", "manzo", "vitello", "maiale", "salsiccia", "carne", "macinato",
         "hamburger", "salmone", "pesce", "orata", "branzino", "gamberi", "merluzzo",
         "pane", "focaccia", "pizza fresca", "cornetti", "brioche", "gastronomia"),
        "Banco Freschi",
        None,
    ),
    (
        ("caffe", "caffè", "the", "tè", "tisana", "biscotti", "fette biscottate", "fette wasa",
         "wasa", "marmellata", "miele", "nutella", "crema spalmabile", "cereali", "corn flakes",
         "merendine", "brioches", "cornetto", "zucchero", "cacao"),
        "Caffè, Colazione e Merende",
        1,
    ),
    (
        ("pasta", "spaghetti", "penne", "fusilli", "rigatoni", "farfalle", "tagliatelle",
         "lasagne", "gnocchi", "riso", "risotto", "sugo", "passata", "polpa", "pelati",
         "pesto", "ragù", "ragu"),
        "Pasta, Riso e Sughi",
        2,
    ),
    (
        ("tonno", "sgombro", "sardine", "fagioli", "ceci", "lenticchie", "mais", "olive",
         "sottoli", "olio", "aceto", "sale", "pepe", "spezie", "farina", "lievito",
         "maionese", "ketchup", "senape", "brodo", "dado"),
        "Dispensa",
        3,
    ),
    (
        ("patatine", "cracker", "grissini", "taralli", "popcorn", "noccioline", "arachidi",
         "pistacchi", "mandorle", "snack"),
        "Snack Salati",
        4,
    ),
    (
        ("acqua", "bibita", "bibite", "cola", "aranciata", "succo", "succhi", "birra",
         "birre", "chinotto", "tonica", "tè freddo"),
        "Acqua, bibite e birra",
        5,
    ),
    (
        ("vino", "prosecco", "spumante", "chianti", "lambrusco", "amaro", "liquore", "gin", "rum"),
        "Vini e Liquori",
        6,
    ),
    (
        ("detersivo", "ammorbidente", "candeggina", "sgrassatore", "piatti", "lavastoviglie",
         "bucato", "spugna", "spugne", "scottex", "carta cucina", "tovaglioli",
         "carta igienica", "sacchetti", "pellicola", "alluminio", "carta forno"),
        "Cura Casa e Detersivi",
        7,
    ),
    (
        ("shampoo", "bagnoschiuma", "sapone", "dentifricio", "spazzolino", "deodorante",
         "crema", "rasoio", "lamette", "fazzoletti", "assorbenti", "cotton fioc"),
        "Cura Persona",
        8,
    ),
    (
        ("pannolini", "omogeneizzato", "latte in polvere", "salviette bimbi"),
        "Prima Infanzia",
        9,
    ),
    (
        ("croccantini", "cibo gatto", "cibo cane", "lettiera", "scatolette gatto", "cane", "gatto"),
        "Animali",
        10,
    ),
]

_TOKEN_RE = re.compile(r"[a-z0-9àèéìòù]+", re.IGNORECASE)


def _normalize_text(text: str) -> str:
    return " ".join(_TOKEN_RE.findall(text.lower()))


def _fuzzy_score(query: str, candidate: str) -> float:
    """Compute a 0..1 similarity score combining token overlap and SequenceMatcher."""
    q_norm = _normalize_text(query)
    c_norm = _normalize_text(candidate)
    if not q_norm or not c_norm:
        return 0.0
    q_tokens = set(q_norm.split())
    c_tokens = set(c_norm.split())
    overlap = len(q_tokens & c_tokens) / len(q_tokens) if q_tokens else 0.0
    seq_ratio = difflib.SequenceMatcher(None, q_norm, c_norm).ratio()
    return round(min(1.0, 0.65 * overlap + 0.35 * seq_ratio), 4)


def _map_department_to_aisle(department: str, store_id: str) -> tuple[str | None, int | None]:
    """Map a canonical Esselunga department name to (aisle_label, aisle_number)."""
    dept_lower = department.strip().lower()
    raw_num: int | None = None

    if dept_lower in DEPARTMENT_AISLE_MAP:
        raw_num = DEPARTMENT_AISLE_MAP[dept_lower]
    else:
        for key, num in DEPARTMENT_AISLE_MAP.items():
            if key in dept_lower or dept_lower in key:
                raw_num = num
                break

    if raw_num is None:
        return None, None

    aisle_count = STORE_METADATA.get(store_id, {}).get("aisle_count", 14)
    clamped = max(1, min(raw_num, int(aisle_count)))
    return f"Corsia {clamped}", clamped


def heuristic_fallback(query: str, store_id: str) -> dict[str, Any]:
    """Offline/blocked fallback using Italian grocery keyword heuristics."""
    q_lower = f" {query.strip().lower()} "
    for keywords, department, raw_aisle in _FALLBACK_RULES:
        if any(kw in q_lower for kw in keywords):
            if raw_aisle is not None:
                aisle_count = STORE_METADATA.get(store_id, {}).get("aisle_count", 14)
                clamped = max(1, min(raw_aisle, int(aisle_count)))
                aisle_str: str | None = f"Corsia {clamped}"
                aisle_num: int | None = clamped
            else:
                aisle_str = None
                aisle_num = None
            return {
                "query": query,
                "store_id": store_id,
                "department": department,
                "aisle": aisle_str,
                "aisle_number": aisle_num,
                "matched_product": None,
                "confidence": 0.45,
                "source": "fallback",
            }

    return {
        "query": query,
        "store_id": store_id,
        "department": "Non trovato",
        "aisle": None,
        "aisle_number": None,
        "matched_product": None,
        "confidence": 0.0,
        "source": "fallback",
    }


class EsselungaClient:
    """Async Esselunga SpesaOnline client with polite rate limiting and session reuse."""

    def __init__(
        self,
        *,
        max_concurrency: int = 2,
        min_delay_seconds: float = 0.35,
        timeout_seconds: float = 10.0,
        top_n_results: int = 5,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._rate_lock = asyncio.Lock()
        self._min_delay = min_delay_seconds
        self._last_request_ts = 0.0
        self._timeout = timeout_seconds
        self._top_n = max(1, min(top_n_results, 5))
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(
            headers=DEFAULT_HEADERS,
            follow_redirects=True,
            timeout=timeout_seconds,
        )
        self._session_ready = False

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _polite_wait(self) -> None:
        async with self._rate_lock:
            now = time.monotonic()
            elapsed = now - self._last_request_ts
            if elapsed < self._min_delay:
                await asyncio.sleep(self._min_delay - elapsed)
            self._last_request_ts = time.monotonic()

    async def _ensure_session(self, force: bool = False) -> None:
        if self._session_ready and not force:
            return
        await self._polite_wait()
        resp = await self._client.get(HOME_URL)
        resp.raise_for_status()
        self._session_ready = True

    async def _search_products(self, query: str) -> list[dict[str, Any]]:
        await self._ensure_session()
        await self._polite_wait()
        payload = {"query": query, "start": 0, "length": self._top_n, "filters": []}
        resp = await self._client.post(SEARCH_FACET_URL, json=payload)
        if resp.status_code in (401, 403):
            await self._ensure_session(force=True)
            await self._polite_wait()
            resp = await self._client.post(SEARCH_FACET_URL, json=payload)
        resp.raise_for_status()
        data = resp.json()
        return list(data.get("displayables", {}).get("entities", []))[: self._top_n]

    async def _fetch_department_from_breadcrumbs(self, code: str) -> str | None:
        await self._polite_wait()
        url = BREADCRUMBS_URL_TEMPLATE.format(code=code)
        resp = await self._client.get(url)
        if resp.status_code != 200:
            return None
        data = resp.json()
        breadcrumbs = data.get("breadcrumbs", [])
        # Level 2 is the macro-department (e.g. "Latte, Yogurt e Uova", "Pasta, Riso e Sughi")
        for crumb in breadcrumbs:
            if crumb.get("level") == 2 and crumb.get("label"):
                return str(crumb["label"]).strip()
        if len(breadcrumbs) >= 2 and breadcrumbs[1].get("label"):
            return str(breadcrumbs[1]["label"]).strip()
        return None

    async def lookup_product_aisle(self, query: str, store_id: str) -> dict[str, Any]:
        """Lookup product department & aisle via Esselunga API, with majority vote and fallback."""
        clean_q = (query or "").strip()
        if not clean_q:
            return heuristic_fallback(query, store_id)

        try:
            async with self._semaphore:
                entities = await self._search_products(clean_q)
                if not entities:
                    return heuristic_fallback(clean_q, store_id)

                candidates: list[tuple[str, str, float]] = []
                for ent in entities:
                    code = str(ent.get("code") or "").strip()
                    desc = str(ent.get("description") or "").strip()
                    if not code or not desc:
                        continue
                    score = _fuzzy_score(clean_q, desc)
                    dept = await self._fetch_department_from_breadcrumbs(code)
                    if dept:
                        candidates.append((dept, desc, score))

                if not candidates:
                    return heuristic_fallback(clean_q, store_id)

                # Majority vote over top 3-5 results; break ties by highest fuzzy score
                dept_counts = Counter(dept for dept, _, _ in candidates)
                best_dept = max(
                    dept_counts.keys(),
                    key=lambda d: (
                        dept_counts[d],
                        max(score for dept, _, score in candidates if dept == d),
                    ),
                )
                dept_candidates = [(desc, score) for dept, desc, score in candidates if dept == best_dept]
                best_desc, best_score = max(dept_candidates, key=lambda item: item[1])

                consensus_ratio = dept_counts[best_dept] / len(candidates)
                confidence = round(min(1.0, 0.5 * consensus_ratio + 0.5 * best_score), 3)
                aisle_str, aisle_num = _map_department_to_aisle(best_dept, store_id)

                return {
                    "query": query,
                    "store_id": store_id,
                    "department": best_dept,
                    "aisle": aisle_str,
                    "aisle_number": aisle_num,
                    "matched_product": best_desc,
                    "confidence": confidence,
                    "source": "api",
                }
        except (httpx.HTTPError, ValueError, KeyError, TypeError, asyncio.TimeoutError) as exc:
            logger.warning("Esselunga API lookup failed for %r (%s): %s", clean_q, store_id, exc)
            return heuristic_fallback(clean_q, store_id)


_default_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, EsselungaClient] = (
    weakref.WeakKeyDictionary()
)


def _get_default_client() -> EsselungaClient:
    loop = asyncio.get_running_loop()
    client = _default_clients.get(loop)
    if client is None:
        client = EsselungaClient()
        _default_clients[loop] = client
    return client


async def lookup_product_aisle(query: str, store_id: str) -> dict[str, Any]:
    """Lookup department and aisle for a product query at an Esselunga Modena store."""
    client = _get_default_client()
    return await client.lookup_product_aisle(query, store_id)
