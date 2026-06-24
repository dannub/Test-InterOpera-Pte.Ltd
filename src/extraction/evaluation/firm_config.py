"""Firm-specific evaluation conventions — config only, no branching on firm id in engine."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent.parent.parent
DEFAULT_CONFIG_DIR = ROOT / "configs"


@dataclass(frozen=True)
class FirmConfig:
    """House conventions that vary between administrators (Firm A vs Firm B)."""

    firm_id: str = "default"
    firm_name: str = "Default"
    aggregate_non_ig_include_fallen_angels: bool = False
    aggregate_non_ig_ig_threshold: str = "BBB-"
    aggregate_non_ig_asset_classes: tuple[str, ...] = (
        "high yield",
        "structured credit",
    )
    cash_allocation_include_mas_bills: bool = False
    liquid_assets_classes: tuple[str, ...] = (
        "Singapore Government Securities",
        "MAS Bills",
        "Cash & Cash Equivalents",
    )
    gre_aggregation: str = "issuer"  # issuer | parent_issuer
    corporate_aggregation: str = "issuer"  # issuer | parent_issuer
    percentage_format: str = "percent"  # percent | basis_points
    guideline_document: str | None = None
    rule_source_mode: str = "library_file"
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FirmConfig:
        non_ig = data.get("aggregate_non_ig") or data.get("non_ig") or {}
        concentration = data.get("issuer_concentration") or data.get("concentration") or {}
        reporting = data.get("reporting") or {}
        liquidity = data.get("liquidity") or {}

        asset_classes = non_ig.get("asset_classes")
        if asset_classes:
            normalized = tuple(
                str(c).lower().replace("structured credit (abs/mbs)", "structured credit")
                for c in asset_classes
            )
        else:
            normalized = ("high yield", "structured credit")

        gre_agg = concentration.get("gre_aggregation") or concentration.get("gre_method")
        if gre_agg == "parent_issuer_group":
            gre_agg = "parent_issuer"
        elif gre_agg in (None, "per_issuer"):
            gre_agg = "issuer"

        corp_agg = concentration.get("corporate_aggregation") or concentration.get("aggregation")
        if corp_agg == "parent_issuer":
            corp_agg = "parent_issuer"
        else:
            corp_agg = corp_agg or "issuer"

        pct_fmt = reporting.get("percentage_format") or data.get("utilization_format")
        if pct_fmt in ("truncated_bps", "basis_points"):
            pct_fmt = "basis_points"
        else:
            pct_fmt = "percent"

        cash_cfg = liquidity.get("cash_and_cash_equivalents") or {}
        liquid_cfg = liquidity.get("liquid_assets") or {}
        liquid_classes = liquid_cfg.get("asset_classes")
        if liquid_classes:
            liquid_normalized = tuple(str(c) for c in liquid_classes)
        else:
            liquid_normalized = (
                "Singapore Government Securities",
                "MAS Bills",
                "Cash & Cash Equivalents",
            )

        return cls(
            firm_id=str(data.get("firm_id", "default")),
            firm_name=str(data.get("firm_name", data.get("firm_id", "Default"))),
            aggregate_non_ig_include_fallen_angels=bool(
                non_ig.get("include_fallen_angels", False)
            ),
            aggregate_non_ig_ig_threshold=str(non_ig.get("ig_threshold", "BBB-")),
            aggregate_non_ig_asset_classes=normalized,
            cash_allocation_include_mas_bills=bool(
                cash_cfg.get("include_mas_bills", False)
            ),
            liquid_assets_classes=liquid_normalized,
            gre_aggregation=str(gre_agg),
            corporate_aggregation=str(corp_agg),
            percentage_format=str(pct_fmt),
            guideline_document=data.get("guideline_document"),
            rule_source_mode=str(data.get("rule_source_mode", "library_file")),
            extra={
                k: v
                for k, v in data.items()
                if k
                not in {
                    "firm_id",
                    "firm_name",
                    "aggregate_non_ig",
                    "non_ig",
                    "issuer_concentration",
                    "concentration",
                    "reporting",
                    "utilization_format",
                    "guideline_document",
                    "rule_source_mode",
                    "liquidity",
                }
            },
        )


def load_firm_config(path: Path | str | None = None, *, firm: str | None = None) -> FirmConfig:
    """Load YAML firm config. Use --config path or --firm A|B (maps to configs/firm_a.yaml)."""
    if path is None and firm:
        key = firm.strip().lower().replace("firm_", "").replace("firm", "")
        if key in ("a", "b"):
            path = DEFAULT_CONFIG_DIR / f"firm_{key}.yaml"
        else:
            path = DEFAULT_CONFIG_DIR / f"firm_{key}.yaml"
    if path is None:
        return FirmConfig()

    config_path = Path(path)
    if not config_path.exists():
        raise FileNotFoundError(f"Firm config not found: {config_path}")

    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Firm config must be a YAML mapping: {config_path}")
    return FirmConfig.from_dict(raw)


def format_percentage(value: float | None, config: FirmConfig | None) -> str:
    """Format portfolio percentage per firm reporting convention."""
    if value is None:
        return ""
    cfg = config or FirmConfig()
    if cfg.percentage_format == "basis_points":
        return f"{int(value * 100)} bps"
    return f"{value:.1f}%"
