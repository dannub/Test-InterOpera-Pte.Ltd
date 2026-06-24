"""Load portfolio holdings from CSV."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

_REQUIRED_COLUMNS = frozenset(
    {
        "instrument_id",
        "instrument_name",
        "asset_class",
        "market_value_sgd",
    }
)

_COLUMN_ALIASES: dict[str, str] = {
    "id": "instrument_id",
    "instrument": "instrument_name",
    "name": "instrument_name",
    "assetclass": "asset_class",
    "asset class": "asset_class",
    "issuer": "issuer_name",
    "issuer name": "issuer_name",
    "parent issuer": "parent_issuer",
    "parent_issuer_name": "parent_issuer",
    "rating": "credit_rating",
    "credit rating": "credit_rating",
    "market value": "market_value_sgd",
    "market_value": "market_value_sgd",
    "mv": "market_value_sgd",
    "market_value_local": "market_value_sgd",
    "duration": "modified_duration",
    "modified duration": "modified_duration",
}


def _normalize_header(name: str) -> str:
    key = name.strip().lower().replace("-", "_")
    key = re.sub(r"\s+", "_", key)
    return _COLUMN_ALIASES.get(key, key)


def _parse_float(value: str | None) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def _summarize(positions: list[dict[str, Any]]) -> dict[str, Any]:
    nav = sum(p["market_value_sgd"] for p in positions)
    by_asset: dict[str, float] = {}
    by_issuer: dict[str, float] = {}
    for pos in positions:
        by_asset[pos["asset_class"]] = by_asset.get(pos["asset_class"], 0.0) + pos["market_value_sgd"]
        issuer = pos.get("issuer_name") or pos["instrument_id"]
        by_issuer[issuer] = by_issuer.get(issuer, 0.0) + pos["market_value_sgd"]

    def _rows(bucket: dict[str, float]) -> list[dict[str, Any]]:
        rows = [
            {
                "name": name,
                "market_value_sgd": value,
                "weight_pct": round(value / nav * 100, 2) if nav else 0.0,
            }
            for name, value in bucket.items()
        ]
        return sorted(rows, key=lambda r: r["market_value_sgd"], reverse=True)

    return {
        "total_nav_sgd": nav,
        "position_count": len(positions),
        "by_asset_class": _rows(by_asset),
        "by_issuer": _rows(by_issuer),
    }


def load_holdings_csv(path: Path) -> dict[str, Any]:
    """Parse holdings CSV and return positions + portfolio summary."""
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError("CSV file is empty")

    reader = csv.DictReader(text.splitlines())
    if not reader.fieldnames:
        raise ValueError("CSV has no header row")

    field_map = {_normalize_header(col): col for col in reader.fieldnames}
    missing = sorted(_REQUIRED_COLUMNS - set(field_map))
    if missing:
        raise ValueError(
            f"CSV missing required columns: {', '.join(missing)}. "
            f"Expected at least: {', '.join(sorted(_REQUIRED_COLUMNS))}"
        )

    positions: list[dict[str, Any]] = []
    for row_num, row in enumerate(reader, start=2):
        instrument_id = (row.get(field_map["instrument_id"]) or "").strip()
        instrument_name = (row.get(field_map["instrument_name"]) or "").strip()
        asset_class = (row.get(field_map["asset_class"]) or "").strip()
        market_value = _parse_float(row.get(field_map["market_value_sgd"]))

        if not instrument_id and not instrument_name and not asset_class:
            continue
        if market_value is None:
            raise ValueError(f"Row {row_num}: invalid market_value_sgd")
        if market_value < 0:
            raise ValueError(f"Row {row_num}: market_value_sgd cannot be negative")

        position: dict[str, Any] = {
            "row": row_num,
            "instrument_id": instrument_id,
            "instrument_name": instrument_name,
            "asset_class": asset_class,
            "market_value_sgd": market_value,
        }

        optional_keys = (
            "issuer_name",
            "issuer_type",
            "parent_issuer",
            "credit_rating",
            "downgraded_from",
            "modified_duration",
        )
        for key in optional_keys:
            src = field_map.get(key)
            if not src:
                continue
            raw = (row.get(src) or "").strip()
            if key == "modified_duration":
                position[key] = _parse_float(raw)
            elif raw:
                position[key] = raw

        positions.append(position)

    if not positions:
        raise ValueError("CSV contains no holdings rows")

    summary = _summarize(positions)
    nav = summary["total_nav_sgd"]
    for pos in positions:
        pos["weight_pct"] = round(pos["market_value_sgd"] / nav * 100, 2) if nav else 0.0

    return {
        "positions": positions,
        "summary": summary,
        "meta": {
            "document": path.name,
            "source": "csv",
            "position_count": len(positions),
            "total_nav_sgd": nav,
        },
    }
