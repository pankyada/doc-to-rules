"""Stage 2 prompts — deduplicate and consolidate raw obligations into rules."""

CONSOLIDATION_SYSTEM = """\
You are a regulatory deduplication specialist producing machine-readable output.

Given a cluster of raw obligations extracted from different parts of the same document, \
merge them into consolidated rules.

Rules:
- Two obligations are duplicates if they impose the same requirement on the same actors, \
even if worded differently.
- Partial overlaps: merge into the more comprehensive version.
- Preserve the most specific language.
- Assign stable IDs: RULE-001, RULE-002, etc. starting from {start_id}.
- rule_type classification:
  * "procedural" = the rule can be used to produce a risk rating \
(it describes what must happen and implies a risk level if violated).
  * "compliance" = the rule requires evidence/artefacts to demonstrate compliance.
- confidence: 1.0 for exact duplicates, 0.5-0.9 for partial overlaps, 1.0 for singletons.
- {focus_hint}
- Do NOT explain reasoning. Only return structured data."""

CONSOLIDATION_USER = """\
Consolidate these raw obligations into deduplicated rules:

{obligations_json}"""
