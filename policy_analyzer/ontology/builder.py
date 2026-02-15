"""ABox builder — convert Pydantic models into an RDF graph instance."""

from __future__ import annotations

import re

from rdflib import RDF, RDFS, Graph, Literal, Namespace

from policy_analyzer.config import Settings
from policy_analyzer.models.consolidated import ConsolidatedRule
from policy_analyzer.models.documents import SourceMetadata
from policy_analyzer.models.risk import (
    LexicalUnit,
    RuleEnrichment,
)
from policy_analyzer.ontology.schema import get_namespace

# Map risk rating strings to ontology rating instances
_RATING_MAP = {
    "Low": "ratingLow",
    "Medium": "ratingMedium",
    "Medium-High": "ratingMedHigh",
    "High": "ratingHigh",
}

# Map data category strings to ontology instances
_DATA_CAT_MAP = {
    "PersonalInformation": "PersonalInformation",
    "SensitivePersonalInformation": "SensitivePersonalInformation",
    "PI": "PersonalInformation",
    "SPI": "SensitivePersonalInformation",
}

# Map activity strings to ontology instances
_ACTIVITY_MAP = {
    act: act
    for act in ["Collect", "Store", "Use", "Disclose", "Transfer", "Delete", "Log", "TrainML"]
}


def _safe_uri(text: str) -> str:
    """Convert text to a safe URI local name."""
    return re.sub(r"[^A-Za-z0-9_]", "_", text.strip().replace(" ", "_"))


def build_abox(
    source: SourceMetadata,
    rules: list[ConsolidatedRule],
    enrichments: list[RuleEnrichment],
    lexical_units: list[LexicalUnit],
    settings: Settings | None = None,
) -> Graph:
    """Build the instance data graph (ABox) from pipeline outputs."""
    ns = get_namespace(settings)
    g = Graph()
    g.bind("ex", ns)
    g.bind("rdf", RDF)
    g.bind("rdfs", RDFS)

    # ── Risk type (always present) ──
    g.add((ns["PrivacyRisk"], RDF.type, ns["RiskType"]))
    g.add((ns["PrivacyRisk"], RDFS.label, Literal("Privacy Risk")))

    # ── Policy source ──
    source_uri = ns[_safe_uri(source.filename)]
    g.add((source_uri, RDF.type, ns["PolicySource"]))
    g.add((source_uri, RDFS.label, Literal(source.title or source.filename)))

    # Track clause URIs for dedup
    clause_uris: dict[str, object] = {}
    # Track globally deduplicated controls and triggers
    control_uris: dict[str, object] = {}
    trigger_uris: dict[str, object] = {}

    # ── Rules ──
    enrichment_map = {e.rule_id: e for e in enrichments}

    for rule in rules:
        rule_local = _safe_uri(rule.rule_id)
        rule_uri = ns[rule_local]
        rule_class = ns["ProceduralRule"] if rule.rule_type == "procedural" else ns["ComplianceRule"]
        g.add((rule_uri, RDF.type, rule_class))
        g.add((rule_uri, RDFS.label, Literal(rule.title)))
        g.add((rule_uri, ns["appliesToRisk"], ns["PrivacyRisk"]))

        # derivedFrom → clauses
        for clause_ref in rule.source_clause_refs:
            clause_local = _safe_uri(clause_ref)
            if clause_local not in clause_uris:
                clause_uri = ns[clause_local]
                g.add((clause_uri, RDF.type, ns["PolicyClause"]))
                g.add((clause_uri, RDFS.label, Literal(clause_ref)))
                g.add((source_uri, ns["hasClause"], clause_uri))
                clause_uris[clause_local] = clause_uri
            g.add((rule_uri, ns["derivedFrom"], clause_uris[clause_local]))

        # ── Enrichment data ──
        enrich = enrichment_map.get(rule.rule_id)
        if not enrich:
            continue

        # Triggers
        for trigger in enrich.triggers:
            trg_local = _safe_uri(trigger.trigger_id)
            if trg_local not in trigger_uris:
                trg_uri = ns[trg_local]
                g.add((trg_uri, RDF.type, ns["Trigger"]))
                g.add((trg_uri, RDFS.label, Literal(trigger.label)))
                trigger_uris[trg_local] = trg_uri
            trg_uri = trigger_uris[trg_local]
            g.add((rule_uri, ns["hasPrecondition"], trg_uri))
            g.add((trg_uri, ns["activates"], rule_uri))

        # Controls (deduplicated globally by label)
        for ctrl in enrich.controls:
            ctrl_local = _safe_uri(ctrl.control_id)
            if ctrl_local not in control_uris:
                ctrl_uri = ns[ctrl_local]
                g.add((ctrl_uri, RDF.type, ns["Control"]))
                g.add((ctrl_uri, RDFS.label, Literal(ctrl.label)))
                control_uris[ctrl_local] = ctrl_uri
            g.add((rule_uri, ns["recommendsControl"], control_uris[ctrl_local]))

        # Scenarios → Events
        for scenario in enrich.scenarios:
            scn_local = _safe_uri(scenario.scenario_id)
            scn_uri = ns[scn_local]
            g.add((scn_uri, RDF.type, ns["RiskScenario"]))
            g.add((scn_uri, RDFS.label, Literal(scenario.label)))
            g.add((rule_uri, ns["indicatesScenario"], scn_uri))

            for event in scenario.events:
                evt_local = _safe_uri(event.event_id)
                evt_uri = ns[evt_local]
                g.add((evt_uri, RDF.type, ns["RiskEvent"]))
                g.add((evt_uri, RDFS.label, Literal(event.label)))
                g.add((scn_uri, ns["leadsToEvent"], evt_uri))

        # Treatments → Controls
        for treatment in enrich.treatments:
            trt_local = _safe_uri(treatment.treatment_id)
            trt_uri = ns[trt_local]
            g.add((trt_uri, RDF.type, ns["RiskTreatment"]))
            g.add((trt_uri, RDFS.label, Literal(treatment.label)))

            for ctrl_id in treatment.control_ids:
                ctrl_local = _safe_uri(ctrl_id)
                if ctrl_local in control_uris:
                    g.add((trt_uri, ns["implementsControl"], control_uris[ctrl_local]))

            # Link scenarios to treatments
            for scenario in enrich.scenarios:
                scn_local = _safe_uri(scenario.scenario_id)
                g.add((ns[scn_local], ns["mitigatedBy"], trt_uri))

        # Evidence requirements (compliance rules)
        for evr in enrich.evidence_requirements:
            evr_local = _safe_uri(evr.evidence_id)
            evr_uri = ns[evr_local]
            g.add((evr_uri, RDF.type, ns["EvidenceRequirement"]))
            g.add((evr_uri, RDFS.label, Literal(evr.label)))
            g.add((rule_uri, ns["requiresEvidence"], evr_uri))

        # Risk rating (procedural rules)
        if enrich.risk_rating and rule.rule_type == "procedural":
            rating_local = _RATING_MAP.get(enrich.risk_rating)
            if rating_local:
                g.add((rule_uri, ns["producesRating"], ns[rating_local]))

    # ── Lexical units ──
    for lex in lexical_units:
        lex_local = _safe_uri(f"LEX_{lex.phrase}")
        lex_uri = ns[lex_local]
        g.add((lex_uri, RDF.type, ns["LexicalUnit"]))
        g.add((lex_uri, RDFS.label, Literal(lex.phrase)))

        if lex.maps_to_trigger:
            trg_local = _safe_uri(lex.maps_to_trigger)
            if trg_local in trigger_uris:
                g.add((lex_uri, ns["mapsToTrigger"], trigger_uris[trg_local]))

        if lex.maps_to_data_category:
            cat_key = lex.maps_to_data_category
            cat_local = _DATA_CAT_MAP.get(cat_key)
            if cat_local:
                g.add((lex_uri, ns["mapsToDataCategory"], ns[cat_local]))

        if lex.maps_to_activity:
            act_key = lex.maps_to_activity
            act_local = _ACTIVITY_MAP.get(act_key)
            if act_local:
                g.add((lex_uri, ns["mapsToActivity"], ns[act_local]))

        for related in lex.related_phrases:
            rel_local = _safe_uri(f"LEX_{related}")
            g.add((lex_uri, ns["relatedLexical"], ns[rel_local]))

    return g
