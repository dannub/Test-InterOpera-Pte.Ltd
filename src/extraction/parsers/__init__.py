"""Register all deterministic parsers."""

from __future__ import annotations

from src.extraction.parsers.approved_pattern_parser import parse_approved_patterns
from src.extraction.parsers.gfoa_parser import parse_gfoa_rules
from src.extraction.parsers.ips_parser import parse_ips_rules
from src.extraction.parsers.pbgc_ips_parser import parse_pbgc_ips_rules
from src.extraction.parsers.pension_ips_parser import parse_pension_ips_rules
from src.extraction.parsers.unjspf_ips_parser import parse_unjspf_ips_rules
from src.extraction.parsers.policy_template_parser import parse_policy_template_rules
from src.extraction.parsers.prose_parser import parse_prose_rules
from src.extraction.parsers.tabular_parser import parse_tabular_rules
from src.extraction.parsers.universal_parser import parse_universal_rules

# Order: specialized first, universal fallback last.
# New document formats: add patterns to pattern_registry.json or approve via /library.
ALL_PARSERS = (
    ("pbgc_ips_parser", parse_pbgc_ips_rules),
    ("unjspf_ips_parser", parse_unjspf_ips_rules),
    ("tabular_parser", parse_tabular_rules),
    ("pension_ips_parser", parse_pension_ips_rules),
    ("gfoa_parser", parse_gfoa_rules),
    ("ips_parser", parse_ips_rules),
    ("policy_template_parser", parse_policy_template_rules),
    ("approved_pattern_parser", parse_approved_patterns),
    ("prose_parser", parse_prose_rules),
    ("universal_parser", parse_universal_rules),
)


def run_all_parsers(pages: list[tuple[int, str]]) -> list[dict]:
    rules: list[dict] = []
    for _parser_id, fn in ALL_PARSERS:
        rules.extend(fn(pages))
    return rules
