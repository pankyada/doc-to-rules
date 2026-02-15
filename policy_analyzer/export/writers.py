"""Export writers — Turtle, JSON, and Markdown output formats."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import yaml

from policy_analyzer.config import Settings
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.documents import SourceMetadata
from policy_analyzer.models.risk import InternalRiskRule, LexicalUnit, RuleEnrichment
from policy_analyzer.ontology.builder import build_abox
from policy_analyzer.ontology.schema import get_namespace, serialize_tbox


def write_turtle(
    output_dir: Path,
    source: SourceMetadata,
    rules: list[ConsolidatedRule],
    enrichments: list[RuleEnrichment],
    lexical_units: list[LexicalUnit],
    settings: Settings | None = None,
) -> tuple[Path, Path]:
    """Write schema.ttl and {docname}_risk_graph.ttl to output_dir."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    ns = get_namespace(settings)

    # Schema (TBox)
    schema_path = output_dir / "schema.ttl"
    serialize_tbox(str(schema_path), ns)

    # Instance data (ABox)
    g = build_abox(source, rules, enrichments, lexical_units, settings)
    doc_stem = Path(source.filename).stem
    data_path = output_dir / f"{doc_stem}_risk_graph.ttl"
    g.serialize(destination=str(data_path), format="turtle")

    return schema_path, data_path


def write_json(
    output_dir: Path,
    source: SourceMetadata,
    rules: list[ConsolidatedRule],
    enrichments: list[RuleEnrichment],
    lexical_units: list[LexicalUnit],
    internal_rules: list[InternalRiskRule],
) -> Path:
    """Write a flat JSON representation of the risk graph."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    enrichment_map = {e.rule_id: e for e in enrichments}

    entries = []
    for rule in rules:
        enrich = enrichment_map.get(rule.rule_id)
        entry = {
            "rule": rule.model_dump(),
            "enrichment": enrich.model_dump() if enrich else None,
        }
        entries.append(entry)

    output = {
        "generated_at": datetime.utcnow().isoformat(),
        "source": source.model_dump(),
        "total_rules": len(rules),
        "entries": entries,
        "lexical_units": [lu.model_dump() for lu in lexical_units],
        "internal_bank_rules": [rule.model_dump() for rule in internal_rules],
    }

    doc_stem = Path(source.filename).stem
    json_path = output_dir / f"{doc_stem}_risk_graph.json"
    json_path.write_text(json.dumps(output, indent=2, default=str))

    return json_path


def write_internal_rules_json(
    output_dir: Path,
    source: SourceMetadata,
    internal_rules: list[InternalRiskRule],
) -> Path:
    """Write structured internal bank rules as a dedicated JSON file."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    output = {
        "generated_at": datetime.utcnow().isoformat(),
        "source": source.model_dump(),
        "total_internal_rules": len(internal_rules),
        "rules": [rule.model_dump() for rule in internal_rules],
    }

    doc_stem = Path(source.filename).stem
    out_path = output_dir / f"{doc_stem}_internal_rules.json"
    out_path.write_text(json.dumps(output, indent=2, default=str))
    return out_path


def write_markdown(
    output_dir: Path,
    source: SourceMetadata,
    rules: list[ConsolidatedRule],
    enrichments: list[RuleEnrichment],
    lexical_units: list[LexicalUnit],
    internal_rules: list[InternalRiskRule],
) -> Path:
    """Write a human-readable Markdown summary."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    enrichment_map = {e.rule_id: e for e in enrichments}
    lines: list[str] = []

    lines.append(f"# Risk Register: {source.title or source.filename}")
    lines.append(f"Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    lines.append(f"Source: {source.filename}")
    if source.jurisdiction:
        lines.append(f"Jurisdiction: {source.jurisdiction}")
    lines.append("")
    lines.append(f"## Rules ({len(rules)})")
    lines.append("")

    for rule in rules:
        lines.append(f"### {rule.rule_id}: {rule.title}")
        lines.append(f"**Type**: {rule.rule_type} | **Obligation**: {rule.obligation_type} | **Actors**: {', '.join(rule.actors)}")
        lines.append(f"**Description**: {rule.description}")
        lines.append(f"**Source**: {', '.join(rule.source_clause_refs)}")
        lines.append("")

        enrich = enrichment_map.get(rule.rule_id)
        if not enrich:
            lines.append("_No enrichment data available._")
            lines.append("")
            continue

        if enrich.risk_rating:
            lines.append(f"**Inherent Risk Rating**: {enrich.risk_rating}")
            lines.append("")

        # Triggers
        if enrich.triggers:
            lines.append("#### Triggers")
            lines.append("| ID | Label |")
            lines.append("|---|---|")
            for t in enrich.triggers:
                lines.append(f"| {t.trigger_id} | {t.label} |")
            lines.append("")

        # Scenarios & Events
        if enrich.scenarios:
            lines.append("#### Risk Scenarios & Events")
            for scn in enrich.scenarios:
                lines.append(f"- **{scn.scenario_id}**: {scn.label}")
                for evt in scn.events:
                    lines.append(f"  - {evt.event_id}: {evt.label} _{evt.technology_vector}_")
            lines.append("")

        # Controls
        if enrich.controls:
            lines.append("#### Controls")
            lines.append("| ID | Control | ")
            lines.append("|---|---|")
            for c in enrich.controls:
                lines.append(f"| {c.control_id} | {c.label} |")
            lines.append("")

        # Treatments
        if enrich.treatments:
            lines.append("#### Risk Treatments")
            for trt in enrich.treatments:
                lines.append(f"- **{trt.treatment_id}**: {trt.label} → [{', '.join(trt.control_ids)}]")
            lines.append("")

        # Evidence
        if enrich.evidence_requirements:
            lines.append("#### Evidence Requirements")
            for evr in enrich.evidence_requirements:
                lines.append(f"- **{evr.evidence_id}**: {evr.label}")
            lines.append("")

        lines.append("---")
        lines.append("")

    # Lexical units summary
    if lexical_units:
        lines.append("## Lexical Signal Map")
        lines.append("| Phrase | Trigger | Data Category | Activity |")
        lines.append("|---|---|---|---|")
        for lu in lexical_units:
            lines.append(
                f"| {lu.phrase} | {lu.maps_to_trigger or '-'} | "
                f"{lu.maps_to_data_category or '-'} | {lu.maps_to_activity or '-'} |"
            )
        lines.append("")

    if internal_rules:
        lines.append("## Internal Bank Rules (Structured)")
        lines.append("| ID | Source | Audience | Rules | InherentRisk | Impact | Likelihood |")
        lines.append("|---|---|---|---|---|---|---|")
        for item in internal_rules:
            lines.append(
                f"| {item.internal_rule_id} | {item.source_rule_id} | {item.audience} | "
                f"{item.Rules} | {item.InherentRisk} | {item.Impact} | {item.Likelihood} |"
            )
        lines.append("")

    doc_stem = Path(source.filename).stem
    md_path = output_dir / f"{doc_stem}_summary.md"
    md_path.write_text("\n".join(lines))

    return md_path
