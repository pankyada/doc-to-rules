"""Export writers — Turtle, JSON, and Markdown output formats."""

from __future__ import annotations

import json
from datetime import datetime
from html import escape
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


def write_html(
    output_dir: Path,
    source: SourceMetadata,
    rules: list[ConsolidatedRule],
    enrichments: list[RuleEnrichment],
    lexical_units: list[LexicalUnit],
    internal_rules: list[InternalRiskRule],
) -> Path:
    """Write an animated HTML report with key risk outputs."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    title = escape(source.title or source.filename)
    filename = escape(source.filename)

    def _audience_badge(audience: str) -> str:
        cls = "audience-risk" if audience == "RiskExecutiveLLM" else "audience-eng"
        return f'<span class="badge {cls}">{escape(audience)}</span>'

    internal_rows = []
    for item in internal_rules:
        internal_rows.append(
            "<tr>"
            f"<td>{escape(item.internal_rule_id)}</td>"
            f"<td>{escape(item.source_rule_id)}</td>"
            f"<td>{_audience_badge(item.audience)}</td>"
            f"<td>{escape(item.Rules)}</td>"
            f"<td>{escape(item.InherentRisk)}</td>"
            f"<td>{escape(item.Impact)}</td>"
            f"<td>{escape(item.Likelihood)}</td>"
            "</tr>"
        )

    html_doc = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Risk Register - {title}</title>
  <style>
    :root {{
      --bg: #f2f5f7;
      --card: #ffffff;
      --ink: #112433;
      --muted: #4f6677;
      --accent: #0c8a6a;
      --accent-2: #e67e22;
      --line: #d6e0e7;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Avenir Next", "Segoe UI", Helvetica, Arial, sans-serif;
      color: var(--ink);
      background: var(--bg);
      min-height: 100vh;
      overflow-x: hidden;
    }}
    body::before {{
      content: "";
      position: fixed;
      inset: -20%;
      background: radial-gradient(circle at 20% 20%, rgba(12,138,106,0.18), transparent 42%),
                  radial-gradient(circle at 80% 10%, rgba(230,126,34,0.16), transparent 35%),
                  radial-gradient(circle at 50% 90%, rgba(17,36,51,0.08), transparent 40%);
      animation: drift 18s linear infinite alternate;
      pointer-events: none;
      z-index: 0;
    }}
    @keyframes drift {{
      0% {{ transform: translate3d(-2%, -1%, 0) scale(1); }}
      100% {{ transform: translate3d(2%, 1%, 0) scale(1.04); }}
    }}
    .wrap {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 28px 18px 40px;
      position: relative;
      z-index: 1;
    }}
    .hero {{
      position: relative;
      background: linear-gradient(135deg, #0f2d3a 0%, #124f5f 45%, #1f6b68 100%);
      color: #f6fbfc;
      border-radius: 18px;
      padding: 24px;
      overflow: hidden;
      box-shadow: 0 16px 40px rgba(12, 33, 41, 0.24);
      animation: rise 700ms ease-out both;
    }}
    .hero::after {{
      content: "";
      position: absolute;
      top: 0;
      left: -120%;
      width: 100%;
      height: 100%;
      background: linear-gradient(90deg, transparent, rgba(255,255,255,0.16), transparent);
      animation: scan 4.4s ease-in-out infinite;
    }}
    @keyframes scan {{
      0% {{ left: -120%; }}
      60% {{ left: 140%; }}
      100% {{ left: 140%; }}
    }}
    @keyframes rise {{
      from {{ opacity: 0; transform: translateY(10px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}
    .hero-top {{
      display: flex;
      align-items: center;
      gap: 12px;
      margin-bottom: 10px;
    }}
    .pulse {{
      width: 14px;
      height: 14px;
      border-radius: 999px;
      background: #6dffbf;
      box-shadow: 0 0 0 0 rgba(109, 255, 191, 0.8);
      animation: pulse 2s infinite;
    }}
    @keyframes pulse {{
      0% {{ box-shadow: 0 0 0 0 rgba(109, 255, 191, 0.75); }}
      70% {{ box-shadow: 0 0 0 18px rgba(109, 255, 191, 0); }}
      100% {{ box-shadow: 0 0 0 0 rgba(109, 255, 191, 0); }}
    }}
    .kpis {{
      margin-top: 16px;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 10px;
    }}
    .kpi {{
      background: rgba(255, 255, 255, 0.12);
      border: 1px solid rgba(255,255,255,0.2);
      border-radius: 12px;
      padding: 10px 12px;
      backdrop-filter: blur(3px);
    }}
    .kpi strong {{
      display: block;
      font-size: 1.3rem;
      line-height: 1.2;
    }}
    .section {{
      margin-top: 16px;
      background: var(--card);
      border: 1px solid var(--line);
      border-radius: 14px;
      padding: 14px;
      box-shadow: 0 8px 20px rgba(15, 45, 58, 0.08);
      animation: rise 700ms ease-out both;
      animation-delay: 120ms;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.93rem;
    }}
    th, td {{
      border-bottom: 1px solid var(--line);
      text-align: left;
      vertical-align: top;
      padding: 10px 8px;
    }}
    th {{
      font-size: 0.78rem;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--muted);
    }}
    .badge {{
      display: inline-block;
      border-radius: 999px;
      padding: 3px 9px;
      font-size: 0.75rem;
      font-weight: 700;
      border: 1px solid transparent;
      white-space: nowrap;
    }}
    .audience-risk {{
      color: #0c8a6a;
      background: rgba(12, 138, 106, 0.12);
      border-color: rgba(12, 138, 106, 0.35);
    }}
    .audience-eng {{
      color: #8f4d0f;
      background: rgba(230, 126, 34, 0.12);
      border-color: rgba(230, 126, 34, 0.35);
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <section class="hero">
      <div class="hero-top">
        <div class="pulse"></div>
        <div>Animated Risk Snapshot</div>
      </div>
      <h1 style="margin:0 0 6px;">{title}</h1>
      <div style="opacity:0.9;">Source: {filename} | Generated: {generated_at}</div>
      <div class="kpis">
        <div class="kpi"><span>Total Rules</span><strong>{len(rules)}</strong></div>
        <div class="kpi"><span>Enrichments</span><strong>{len(enrichments)}</strong></div>
        <div class="kpi"><span>Lexical Units</span><strong>{len(lexical_units)}</strong></div>
        <div class="kpi"><span>Internal Rules</span><strong>{len(internal_rules)}</strong></div>
      </div>
    </section>

    <section class="section">
      <h2 style="margin: 4px 0 12px;">Internal Bank Rules (Structured)</h2>
      <table>
        <thead>
          <tr>
            <th>ID</th>
            <th>Source</th>
            <th>Audience</th>
            <th>Rules</th>
            <th>InherentRisk</th>
            <th>Impact</th>
            <th>Likelihood</th>
          </tr>
        </thead>
        <tbody>
          {''.join(internal_rows) if internal_rows else '<tr><td colspan="7">No internal rules generated.</td></tr>'}
        </tbody>
      </table>
    </section>
  </div>
</body>
</html>
"""

    doc_stem = Path(source.filename).stem
    html_path = output_dir / f"{doc_stem}_summary.html"
    html_path.write_text(html_doc)
    return html_path
