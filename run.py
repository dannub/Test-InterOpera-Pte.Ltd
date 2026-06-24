#!/usr/bin/env python3
"""
Deterministic Compliance Rule Extraction Engine

Usage:
    python3 run.py extract sample.pdf
    python3 run.py extract sample.pdf --scope all -o rules.json
    python3 run.py evaluate --holdings sample_holdings.csv --guideline guideline.pdf --firm A
    python3 run.py evaluate --config configs/firm_b.yaml --holdings sample_holdings.csv -g guideline.pdf
    python3 run.py library stats
    python3 run.py library list
    python3 run.py approve rules.json --index 0 --document IPS.pdf
    python3 web.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import click

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from src.env_loader import load_env

load_env()

from src.extraction.engine import extract_rules
from src.extraction.evaluation.holdings_evaluator import evaluate_holdings
from src.extraction.evaluation.firm_config import load_firm_config
from src.extraction.export.excel_export import (
    holdings_to_excel_bytes,
    rules_to_excel_bytes,
    validation_to_excel_bytes,
)
from src.extraction.ingestion.holdings_loader import load_holdings_csv
from src.extraction.library.rule_library import (
    add_library_example,
    approve_rule,
    library_stats,
    load_rule_library,
)


@click.group()
def cli():
    """Deterministic compliance extraction — regex, patterns, rule library. No AI."""


@cli.command()
@click.argument("document", type=click.Path(exists=True, path_type=Path))
@click.option("--output", "-o", type=click.Path(path_type=Path), help="Write JSON or Excel (.xlsx) to file")
@click.option(
    "--scope",
    type=click.Choice(["portfolio", "all"]),
    default="portfolio",
    help="portfolio=holdings rules only; all=include operational/reporting",
)
@click.option("--no-library", is_flag=True, help="Skip ontology/library classification")
@click.option("--filter-sections", is_flag=True, help="Pre-filter compliance pages only")
def extract(
    document: Path,
    output: Path | None,
    scope: str,
    no_library: bool,
    filter_sections: bool,
):
    """Extract compliance rules (deterministic — no LLM)."""
    click.echo(f"Extracting rules from {document.name}...", err=True)
    try:
        result = extract_rules(
            document,
            scope=scope,  # type: ignore[arg-type]
            apply_library=not no_library,
            filter_sections=filter_sections,
        )
    except (RuntimeError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    meta = result.get("meta", {})
    gap = result.get("gap_analysis", {}).get("summary", {})
    if meta:
        click.echo(
            f"  {meta['total_rules']} rules "
            f"(evaluable={gap.get('evaluable', 0)}, partial={gap.get('partial', 0)}, "
            f"not_evaluable={gap.get('not_evaluable', 0)}, "
            f"library={meta.get('library_matched', 0)})",
            err=True,
        )
        for w in meta.get("warnings", []):
            click.echo(f"  warning: {w}", err=True)

    text = json.dumps(result, indent=2)
    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.suffix.lower() == ".xlsx":
            output.write_bytes(rules_to_excel_bytes(result))
            click.echo(
                f"Wrote {meta.get('total_rules', len(result['rules']))} rules to {output}",
                err=True,
            )
        else:
            output.write_text(text, encoding="utf-8")
            click.echo(
                f"Wrote {meta.get('total_rules', len(result['rules']))} rules to {output}",
                err=True,
            )
    else:
        click.echo(text)


@cli.command("holdings")
@click.argument("csv_path", type=click.Path(exists=True, path_type=Path))
@click.option("--output", "-o", type=click.Path(path_type=Path), help="Write JSON or Excel (.xlsx)")
def holdings_cmd(csv_path: Path, output: Path | None):
    """Import portfolio holdings from CSV."""
    from src.extraction.ingestion.holdings_loader import load_holdings_csv

    try:
        data = load_holdings_csv(csv_path)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    meta = data.get("meta", {})
    summary = data.get("summary", {})
    click.echo(
        f"  {meta.get('position_count', 0)} positions · "
        f"NAV SGD {summary.get('total_nav_sgd', 0):,.0f}",
        err=True,
    )

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.suffix.lower() == ".xlsx":
            output.write_bytes(holdings_to_excel_bytes(data))
        else:
            output.write_text(json.dumps(data, indent=2), encoding="utf-8")
        click.echo(f"Wrote {output}", err=True)
    else:
        click.echo(json.dumps(data, indent=2))


@cli.command("evaluate")
@click.option("--holdings", type=click.Path(exists=True, path_type=Path), required=True)
@click.option("--guideline", "-g", type=click.Path(exists=True, path_type=Path), default=None)
@click.option("--config", "-c", type=click.Path(exists=True, path_type=Path), default=None)
@click.option("--firm", type=click.Choice(["A", "B", "a", "b"]), default=None)
@click.option("--rules", "-r", type=click.Path(exists=True, path_type=Path), default=None)
@click.option("--output", "-o", type=click.Path(path_type=Path), default=None)
def evaluate_cmd(
    holdings: Path,
    guideline: Path | None,
    config: Path | None,
    firm: str | None,
    rules: Path | None,
    output: Path | None,
):
    """Evaluate holdings against guidelines using firm config (Firm A / Firm B)."""
    try:
        firm_config = load_firm_config(config, firm=firm)
    except (FileNotFoundError, ValueError) as exc:
        raise click.ClickException(str(exc)) from exc

    try:
        holdings_data = load_holdings_csv(holdings)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    extracted = None
    rule_source = firm_config.rule_source_mode
    library_doc = firm_config.guideline_document

    if rules:
        payload = json.loads(rules.read_text(encoding="utf-8"))
        extracted = payload.get("rules", payload if isinstance(payload, list) else [])
        rule_source = "extracted"
    elif guideline:
        library_doc = guideline.name
        rule_source = "library_file"
    elif not library_doc:
        raise click.ClickException("Provide --guideline or set guideline_document in firm config")

    validation = evaluate_holdings(
        holdings_data,
        rule_source_mode=rule_source,  # type: ignore[arg-type]
        extracted_rules=extracted,
        library_document=library_doc,
        firm_config=firm_config,
    )
    summary = validation.get("summary", {})

    click.echo(
        f"  firm={summary.get('firm_name') or summary.get('firm_id')} · "
        f"rules={summary.get('rules_in_scope', 0)} · "
        f"evaluated={summary.get('evaluated', 0)} · "
        f"passed={summary.get('passed', 0)} · "
        f"breached={summary.get('breached', 0)} · "
        f"partial={summary.get('partial_matches', 0)}",
        err=True,
    )

    shown: set[str] = set()
    for r in validation.get("results", []):
        name = r.get("rule_name") or ""
        low = name.lower()
        if not any(k in low for k in ("non-ig", "gre", "single issuer")):
            continue
        if name in shown:
            continue
        shown.add(name)
        util = r.get("utilization_display") or ""
        extra = f" util={util}" if util else ""
        click.echo(f"  · {name}: {r.get('computed_value')} → {r.get('status')}{extra}", err=True)

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.suffix.lower() == ".xlsx":
            output.write_bytes(validation_to_excel_bytes(validation))
        else:
            output.write_text(json.dumps(validation, indent=2), encoding="utf-8")
        click.echo(f"Wrote {output}", err=True)
    else:
        click.echo(json.dumps(validation, indent=2))


@cli.command("validate")
@click.argument("csv_path", type=click.Path(exists=True, path_type=Path))
@click.option("--rules", "-r", type=click.Path(exists=True, path_type=Path), help="Extracted rules JSON (for --rule-source extracted)")
@click.option("--output", "-o", type=click.Path(path_type=Path), help="Write JSON or Excel (.xlsx)")
@click.option(
    "--rule-source",
    type=click.Choice(["extracted", "library", "library_file"]),
    default="library",
    help="extracted=from rules JSON; library=full library; library_file=one library document",
)
@click.option("--library-document", "-d", type=str, default=None, help="Library document name (library_file)")
def validate_cmd(
    csv_path: Path,
    rules: Path | None,
    output: Path | None,
    rule_source: str,
    library_document: str | None,
):
    """Check holdings against selected rule source."""
    try:
        holdings = load_holdings_csv(csv_path)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    extracted = None
    if rules:
        payload = json.loads(rules.read_text(encoding="utf-8"))
        extracted = payload.get("rules", payload if isinstance(payload, list) else [])

    mode = rule_source
    if mode == "extracted" and not extracted:
        raise click.ClickException("--rules JSON required when --rule-source extracted")

    validation = evaluate_holdings(
        holdings,
        rule_source_mode=mode,  # type: ignore[arg-type]
        extracted_rules=extracted,
        library_document=library_document,
    )
    summary = validation.get("summary", {})
    click.echo(
        f"  rules={summary.get('rules_in_scope', summary.get('rules_in_library', 0))} · "
        f"evaluated={summary.get('evaluated', 0)} · "
        f"passed={summary.get('passed', 0)} · "
        f"breached={summary.get('breached', 0)} · "
        f"all_pass={summary.get('all_pass', False)}",
        err=True,
    )

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.suffix.lower() == ".xlsx":
            output.write_bytes(validation_to_excel_bytes(validation))
        else:
            output.write_text(json.dumps(validation, indent=2), encoding="utf-8")
        click.echo(f"Wrote {output}", err=True)
    else:
        click.echo(json.dumps(validation, indent=2))


@cli.group()
def library():
    """Rule library — knowledge accumulation, not model training."""


@library.command("list")
def library_list():
    types = load_rule_library()
    for name, spec in sorted(types.items()):
        n_ex = len(spec.get("examples", []))
        click.echo(f"{name}: {spec.get('rule_category')} ({n_ex} examples)")


@library.command("stats")
def library_stats_cmd():
    click.echo(json.dumps(library_stats(), indent=2))


@library.command("add-example")
@click.argument("text")
@click.option("--type", "rule_type", required=True)
def library_add_example(text: str, rule_type: str):
    valid = load_rule_library()
    if rule_type not in valid:
        raise click.ClickException(f"Unknown rule_type. Valid: {', '.join(sorted(valid))}")
    add_library_example(text, rule_type)
    click.echo(f"Added → {rule_type}")


@cli.command("approve")
@click.argument("rules_file", type=click.Path(exists=True, path_type=Path))
@click.option("--index", type=int, default=0)
@click.option("--document", required=True)
@click.option("--by", "approved_by", default="reviewer")
def approve_cmd(rules_file: Path, index: int, document: str, approved_by: str):
    data = json.loads(rules_file.read_text(encoding="utf-8"))
    rules = data.get("rules", [])
    if index < 0 or index >= len(rules):
        raise click.ClickException(f"Index {index} out of range (0-{len(rules) - 1})")
    try:
        record = approve_rule(rules[index], source_document=document, approved_by=approved_by)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Approved → {record['id']} ({record['rule_type']})")


@cli.command("learn")
@click.argument("text")
@click.option("--type", "rule_type", required=True)
def learn_alias(text: str, rule_type: str):
    ctx = click.get_current_context()
    ctx.invoke(library_add_example, text=text, rule_type=rule_type)


if __name__ == "__main__":
    cli()
