"""Shopping list line parser for EsselungaOptimizer."""

from __future__ import annotations

import re
from typing import Any

# Bullet prefixes commonly found in pasted lists
_BULLET_RE = re.compile(r"^\s*(?:[-*•]+)\s+")

# Parenthesized owner tag, e.g. (B), (LT), (tl)
_PAREN_TAG_RE = re.compile(r"^\(([LTBltb]{1,2})\)$")

# Standalone owner tag, e.g. B, L, T, LT, LB, TB
_STANDALONE_TAG_RE = re.compile(r"^([LTBltb]{1,2})$")

# Piece multiplier patterns: 2x, x2, (2)
_QTY_SUFFIX_X_RE = re.compile(r"^(\d+)[xX]$")
_QTY_PREFIX_X_RE = re.compile(r"^[xX](\d+)$")
_QTY_PAREN_RE = re.compile(r"^\((\d+)\)$")
_INT_RE = re.compile(r"^\d+$")

# Number token (used to avoid treating "1 l" or "1.5 lt" as owner_tag L/LT)
_NUMBER_RE = re.compile(r"^\d+(?:[.,]\d+)?$")


def _extract_quantity_token(token: str) -> str | None:
    """Return normalized quantity like '2x' if token is an explicit multiplier."""
    for pattern in (_QTY_SUFFIX_X_RE, _QTY_PREFIX_X_RE, _QTY_PAREN_RE):
        match = pattern.match(token)
        if match:
            qty = int(match.group(1))
            if qty > 0:
                return f"{qty}x"
    return None


def parse_line(raw_line: str) -> dict[str, Any]:
    """Parse a single shopping list line into query, owner_tag, and quantity.

    Returns a dict with keys:
      - raw_line: str
      - clean_query: str
      - normalized_query: str
      - owner_tag: str | None
      - quantity: str | None
    """
    stripped = raw_line.strip()
    cleaned_prefix = _BULLET_RE.sub("", stripped)
    tokens = cleaned_prefix.split()

    owner_tag: str | None = None
    quantity: str | None = None

    # Pass 1: Extract explicit parenthesized tags, standalone tags, and explicit multipliers (2x, x2, (2))
    remaining: list[str] = []
    for idx, token in enumerate(tokens):
        paren_tag = _PAREN_TAG_RE.match(token)
        if paren_tag and owner_tag is None:
            owner_tag = paren_tag.group(1).upper()
            continue

        qty_match = _extract_quantity_token(token)
        if qty_match is not None and quantity is None:
            quantity = qty_match
            continue

        standalone_tag = _STANDALONE_TAG_RE.match(token)
        if standalone_tag and owner_tag is None:
            # Guard against volume units separated by space like "1 l" or "1.5 lt"
            tag_lower = standalone_tag.group(1).lower()
            prev_token = tokens[idx - 1] if idx > 0 else ""
            if tag_lower in {"l", "lt"} and _NUMBER_RE.match(prev_token):
                remaining.append(token)
                continue
            owner_tag = standalone_tag.group(1).upper()
            continue

        remaining.append(token)

    # Pass 2: Extract isolated integer at start or end of remaining tokens if quantity not yet found
    if quantity is None and len(remaining) > 1:
        if _INT_RE.match(remaining[0]):
            qty = int(remaining[0])
            if qty > 0:
                quantity = f"{qty}x"
                remaining = remaining[1:]
        elif _INT_RE.match(remaining[-1]):
            qty = int(remaining[-1])
            if qty > 0:
                quantity = f"{qty}x"
                remaining = remaining[:-1]

    clean_query = " ".join(remaining).strip()
    normalized_query = " ".join(clean_query.lower().split())

    return {
        "raw_line": stripped,
        "clean_query": clean_query,
        "normalized_query": normalized_query,
        "owner_tag": owner_tag,
        "quantity": quantity,
    }


def parse_list(text: str) -> list[dict[str, Any]]:
    """Parse a multi-line shopping list into a list of parsed item dicts."""
    items: list[dict[str, Any]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parsed = parse_line(line)
        if parsed["clean_query"]:
            items.append(parsed)
    return items
