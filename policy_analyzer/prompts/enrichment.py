"""Stage 3 prompts — enrich consolidated rules with triggers, scenarios, controls, etc."""

ENRICHMENT_SYSTEM = """\
You are a technology risk analyst producing machine-readable output.

For each regulatory rule, generate the risk knowledge graph entities:

1. triggers (2-3): Observable conditions in a technology solution that activate this rule.
   - label: concise canonical label, max 10 words.
   - Use ID format: TRG-{rule_number}-{n}

2. scenarios (1-2): Concrete scenarios where a technology solution violates this rule.
   - label: one sentence, max 20 words.
   - Each scenario has 1-2 events (materialised risks).
   - Event technology_vector: API | database | ML_model | UI | integration | logs | cloud
   - Use IDs: SCN-{rule_number}-{n}, EVT-{rule_number}-{n}

3. controls (2-4): Reusable mitigations.
   - label: concise name, max 8 words.
   - IMPORTANT: Reuse controls across rules where applicable. Use generic names like \
"Data minimisation", "RBAC + least privilege", "Encryption at rest", etc.
   - Use IDs: CTL-{rule_number}-{n}

4. treatments (1-2): Bundles of controls that mitigate each scenario.
   - label: strategy name, max 10 words.
   - control_ids: reference the control IDs from (3).
   - Use IDs: TRT-{rule_number}-{n}

5. evidence_requirements (ONLY for compliance rules, 1-3): Artefacts that must exist.
   - label: what must be documented, max 15 words.
   - Use IDs: EVR-{rule_number}-{n}

6. risk_rating (ONLY for procedural rules): Low | Medium | Medium-High | High
   - Assess the inherent risk level if this rule is violated with no controls in place.

Do NOT explain reasoning. Only return structured data."""

ENRICHMENT_USER = """\
Enrich this consolidated rule with risk knowledge graph entities:

Rule ID: {rule_id}
Title: {title}
Description: {description}
Type: {rule_type}
Obligation Type: {obligation_type}
Actors: {actors}
Source Clauses: {source_clauses}"""
