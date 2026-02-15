"""RDF ontology schema (TBox) — class and property definitions for the risk knowledge graph."""

from __future__ import annotations

from rdflib import RDF, RDFS, XSD, Graph, Literal, Namespace, URIRef

from policy_analyzer.config import Settings


def get_namespace(settings: Settings | None = None) -> Namespace:
    settings = settings or Settings()
    return Namespace(settings.rdf_namespace)


def build_tbox(ns: Namespace | None = None) -> Graph:
    """Build the ontology schema graph (TBox) with all classes, properties, and enums."""
    if ns is None:
        ns = get_namespace()

    g = Graph()
    g.bind("ex", ns)
    g.bind("rdf", RDF)
    g.bind("rdfs", RDFS)
    g.bind("xsd", XSD)

    # ── Classes ──
    classes = [
        "PolicySource",
        "PolicyClause",
        "Trigger",
        "Rule",
        "ProceduralRule",
        "ComplianceRule",
        "RiskType",
        "RiskScenario",
        "RiskEvent",
        "RiskTreatment",
        "Control",
        "EvidenceRequirement",
        "LexicalUnit",
        "DataCategory",
        "ProcessingActivity",
        "RiskRating",
    ]
    for cls_name in classes:
        g.add((ns[cls_name], RDF.type, RDFS.Class))

    # Subclass relationships
    g.add((ns["ProceduralRule"], RDFS.subClassOf, ns["Rule"]))
    g.add((ns["ComplianceRule"], RDFS.subClassOf, ns["Rule"]))

    # ── Properties ──
    properties = [
        # traceability
        ("hasClause", "PolicySource", "PolicyClause"),
        ("derivedFrom", "Rule", "PolicyClause"),
        # triggering
        ("activates", "Trigger", "Rule"),
        ("appliesToRisk", "Rule", "RiskType"),
        ("hasPrecondition", "Rule", "Trigger"),
        # outputs
        ("producesRating", "ProceduralRule", "RiskRating"),
        ("riskRatingValue", "RiskRating", None),  # range is xsd:string
        ("requiresEvidence", "ComplianceRule", "EvidenceRequirement"),
        ("recommendsControl", "Rule", "Control"),
        ("indicatesScenario", "Rule", "RiskScenario"),
        # scenario chain
        ("leadsToEvent", "RiskScenario", "RiskEvent"),
        ("mitigatedBy", "RiskScenario", "RiskTreatment"),
        ("implementsControl", "RiskTreatment", "Control"),
        # lexical mapping
        ("mapsToTrigger", "LexicalUnit", "Trigger"),
        ("mapsToDataCategory", "LexicalUnit", "DataCategory"),
        ("mapsToActivity", "LexicalUnit", "ProcessingActivity"),
        ("relatedLexical", "LexicalUnit", "LexicalUnit"),
    ]
    for prop_name, domain, range_ in properties:
        prop = ns[prop_name]
        g.add((prop, RDF.type, RDF.Property))
        g.add((prop, RDFS.domain, ns[domain]))
        if range_ is not None:
            g.add((prop, RDFS.range, ns[range_]))
        else:
            g.add((prop, RDFS.range, XSD.string))

    # ── Risk rating enum instances ──
    ratings = {
        "ratingLow": "Low",
        "ratingMedium": "Medium",
        "ratingMedHigh": "Medium-High",
        "ratingHigh": "High",
    }
    for local, value in ratings.items():
        node = ns[local]
        g.add((node, RDF.type, ns["RiskRating"]))
        g.add((node, ns["riskRatingValue"], Literal(value)))

    # ── Data categories ──
    data_cats = {
        "PersonalInformation": "Personal Information (PI)",
        "SensitivePersonalInformation": "Sensitive Personal Information (SPI)",
    }
    for local, label in data_cats.items():
        node = ns[local]
        g.add((node, RDF.type, ns["DataCategory"]))
        g.add((node, RDFS.label, Literal(label)))

    # ── Processing activities ──
    activities = [
        "Collect",
        "Store",
        "Use",
        "Disclose",
        "Transfer",
        "Delete",
        "Log",
        "TrainML",
    ]
    for act in activities:
        node = ns[act]
        g.add((node, RDF.type, ns["ProcessingActivity"]))
        g.add((node, RDFS.label, Literal(act)))

    return g


def serialize_tbox(output_path: str, ns: Namespace | None = None) -> None:
    """Write schema.ttl to disk."""
    g = build_tbox(ns)
    g.serialize(destination=output_path, format="turtle")
