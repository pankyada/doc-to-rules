# Policy Analyzer — Architecture Documentation

**Version:** 0.1.0
**Last Updated:** 2026-02-15

---

## Table of Contents

1. [Overview](#overview)
2. [System Context](#system-context)
3. [Architecture Principles](#architecture-principles)
4. [Component Architecture](#component-architecture)
5. [Data Flow](#data-flow)
6. [Ontology Design](#ontology-design)
7. [LLM Integration](#llm-integration)
8. [Scalability & Performance](#scalability--performance)
9. [Extensibility](#extensibility)
10. [Deployment](#deployment)

---

## Overview

### Purpose

The Policy Analyzer is a Python-based agent system that transforms large regulatory/policy documents (e.g., Australian Privacy Principles, GDPR, internal compliance policies) into a structured **RDF risk knowledge graph**. The output is designed for consumption by downstream risk assessment agents and compliance automation systems.

### Core Value Proposition

- **Conciseness**: Reduces 80+ raw obligations to ~20-30 consolidated rules via intelligent deduplication
- **Structure**: Produces machine-readable linked data (RDF/Turtle) conforming to a formal ontology
- **Signal Detection**: Generates lexical units (key phrases) that enable downstream NLP-based risk detection
- **Technology Risk Focus**: Enriches regulatory rules with technology-specific risk scenarios, events, and mitigations
- **Operational Resilience**: Supports checkpointed stage execution with resume/start-from controls

### Key Outputs

1. **`schema.ttl`** — Ontology TBox (class/property definitions)
2. **`{document}_risk_graph.ttl`** — Instance data (ABox) with full linked graph
3. **`{document}_risk_graph.json`** — JSON representation for programmatic use
4. **`{document}_internal_rules.json`** — Structured bank-internal rules for risk operations
5. **`{document}_summary.md`** — Human-readable Markdown report

---

## System Context

### Actors

- **Compliance Analysts**: Upload regulatory documents, review Markdown summaries
- **Risk Assessment Agents**: Consume RDF/JSON outputs to evaluate technology solutions
- **Solution Architects**: Use lexical signal mappings to identify triggering conditions
- **Auditors**: Trace rules back to source clauses via `derivedFrom` links

### External Systems

- **LLM Provider** (via LiteLLM): OpenAI-compatible API for structured extraction
- **Document Sources**: PDF/DOCX/TXT files (regulatory guidelines, internal policies)
- **SPARQL Endpoints** (future): Query knowledge graph via RDF standards

### Boundaries

**In Scope:**
- Document ingestion and chunking
- Obligation extraction and consolidation
- Risk knowledge graph generation
- RDF/JSON/Markdown export

**Out of Scope:**
- Real-time risk assessment (downstream responsibility)
- Multi-document cross-referencing (single-doc analysis only)
- Version control of policies (handled externally)
- User interface (CLI only)

---

## Architecture Principles

### 1. **Single Responsibility**
Each module has one clearly defined purpose:
- `ingestion/` → Load and chunk documents
- `agents/nodes/` → LLM-based extraction stages
- `ontology/` → RDF schema and graph construction
- `export/` → Serialization to output formats

### 2. **Separation of Concerns**
- **Data Models** (Pydantic) are independent of LLM logic
- **Ontology Schema** (TBox) is separate from instance data (ABox)
- **Prompts** are externalized from node implementations

### 3. **Fail-Safe Degradation**
- TF-IDF pre-grouping falls back to individual rules if LLM consolidation fails
- Failed chunk extractions are logged but don't halt the pipeline
- Empty/malformed responses are handled gracefully

### 4. **Explainability**
- Every rule traces back to source clauses via `derivedFrom`
- `merged_from` links show which raw obligations contributed
- `confidence` scores indicate consolidation certainty

### 5. **LiteLLM Compatibility**
- All LLM calls use OpenAI's `ChatOpenAI` with configurable `base_url`
- Supports any LiteLLM-proxied model (Anthropic, Cohere, Azure, etc.)

### 6. **Staged Durability**
- Stage outputs are persisted to checkpoint files (`ingest.json`, `extract.json`, etc.)
- Analysis can resume from completed checkpoints to avoid repeated LLM spend
- Operators can restart from a chosen stage (`--start-from`) and halt after a stage (`--stop-after`)

---

## Component Architecture

### High-Level Structure

```
policy_analyzer/
├── models/          # Pydantic schemas (data contracts)
├── ingestion/       # Document loading & chunking
├── agents/          # LangGraph pipeline orchestration
│   ├── nodes/       # Individual pipeline stages
│   └── checkpoints.py # Checkpoint store for staged execution
├── llm/             # LLM client factory
├── prompts/         # Extraction prompt templates
├── ontology/        # RDF schema (TBox) & builder (ABox)
├── export/          # Output serializers
├── config.py        # Settings (pydantic-settings)
└── cli.py           # Typer CLI entrypoint
```

---

### Component Details

#### **1. Models (`models/`)**

**Purpose:** Define structured data contracts for the pipeline.

**Files:**
- `documents.py` → `SourceMetadata`, `DocumentChunk`
- `extraction.py` → `RawObligation`, `ChunkExtractionResult`
- `consolidated.py` → `ConsolidatedRule`, `ConsolidationOutput`
- `risk.py` → `Trigger`, `RiskScenario`, `RiskEvent`, `Control`, `RiskTreatment`, `EvidenceRequirement`, `LexicalUnit`, `RuleEnrichment`
- `output.py` → `PolicyRiskGraph` (final composite model)

**Design Decisions:**
- All models use **Pydantic v2** for validation and structured output
- `Field(description=...)` doubles as LLM schema documentation
- Enum literals for controlled vocabularies (`RiskRating`, `obligation_type`)

---

#### **2. Ingestion (`ingestion/`)**

**Purpose:** Load documents and split into semantically coherent chunks.

**Files:**
- `loader.py` → Unified loader for PDF/DOCX/TXT (LangChain loaders)
- `chunker.py` → Section-aware chunking with recursive fallback

**Chunking Strategy:**
```python
# Phase 1: Split at section boundaries (APP 1, Section 26WA, etc.)
SECTION_PATTERN = re.compile(
    r"^(?:Part|Section|Chapter|APP|Principle)\s+\d+[\.\d]*",
    re.MULTILINE
)

# Phase 2: Sub-split oversized sections with RecursiveCharacterTextSplitter
# Phase 3: Filter out fragments below min_size (100 chars)
```

**Parameters:**
- `target_size: 2000 chars` — Sweet spot for regulatory text (1-3 paragraphs)
- `overlap: 200 chars` — Capture boundary-spanning obligations
- `min_size: 100 chars` — Discard noise fragments

**Rationale:**
Regulatory documents have strong structural signals. Section-aware splitting yields semantically coherent chunks, improving LLM extraction quality.

---

#### **3. Agents (`agents/`)**

**Purpose:** Define stage topology in LangGraph and execute the same topology via a checkpoint-aware staged runner.

**Pipeline Topology:**
```
[START] → [ingest] → [extract_chunks] → [consolidate]
        → [enrich_rules] → [lexical] → [postprocess] → [END]
```

**Execution Mode:**
- Runtime executes the same stage order in a checkpoint-aware staged runner.
- Checkpoints are written to `output/checkpoints/<document-stem>/`.
- `run_pipeline(...)` accepts `checkpoint_dir`, `resume`, `start_from`, and `stop_after`.

**State Management (`state.py`):**
```python
class PipelineState(TypedDict):
    # Inputs
    file_path: str
    settings: Settings | None

    # Stage outputs
    source_meta: SourceMetadata | None
    chunks: list[DocumentChunk]
    chunk_extractions: list[ChunkExtractionResult]
    consolidated_rules: list[ConsolidatedRule]
    enrichments: list[RuleEnrichment]
    lexical_units: list[LexicalUnit]
    internal_rules: list[InternalRiskRule]

    # Error handling
    error: str | None
```

**Node Descriptions:**

##### **Stage 0: `ingest_node`**
- **Input:** `file_path`
- **Output:** `source_meta`, `chunks`
- **Logic:** Load document → chunk via section-aware splitter
- **Concurrency:** N/A (sequential)
- **Checkpoint:** `ingest.json`

##### **Stage 1: `extract_chunks_node`**
- **Input:** `chunks`
- **Output:** `chunk_extractions`
- **Logic:** For each chunk, LLM extracts `RawObligation` instances
- **Concurrency:** `asyncio.Semaphore(5)` — up to 5 chunks processed in parallel
- **Structured Output:** `ChunkExtractionResult` Pydantic model
- **Progress Logging:** Emits progress every `progress_log_interval` completed chunks
- **Checkpoint:** `extract.json`

**Prompt Philosophy:**
```
You are a regulatory obligation extractor producing machine-readable output.
- title: imperative form, max 12 words
- description: one sentence, max 30 words
- Do NOT explain reasoning. Only return structured data.
```

##### **Stage 2: `consolidate_node`**
- **Input:** `chunk_extractions` (flattened to `list[RawObligation]`)
- **Output:** `consolidated_rules`
- **Logic:**
  1. **TF-IDF Pre-Grouping:** Cluster similar obligations (cosine similarity > 0.4)
  2. **LLM Merge:** For each cluster, LLM merges into `ConsolidatedRule`
  3. **Classification:** LLM assigns `rule_type: procedural | compliance`
- **Cost Guardrail:** `max_obligations_for_consolidation` caps upstream obligation volume
- **Progress Logging:** Emits progress every `progress_log_interval` processed clusters
- **Checkpoint:** `consolidate.json`

**Deduplication Algorithm:**
```python
# Phase 1: Compute TF-IDF vectors
tfidf = TfidfVectorizer(stop_words="english").fit_transform(descriptions)
similarity = (tfidf * tfidf.T).toarray()

# Phase 2: Agglomerative clustering
clustering = AgglomerativeClustering(
    distance_threshold=1.0 - threshold,
    metric="precomputed",
    linkage="average"
)

# Phase 3: LLM merge per cluster
for cluster in clusters:
    llm.invoke(consolidation_prompt, cluster)
```

**Reduction Rate:** Typically **60-80%** (80 obligations → 20 rules)

##### **Stage 3: `enrich_rules_node`**
- **Input:** `consolidated_rules`
- **Output:** `enrichments` (one per rule)
- **Logic:** For each rule, LLM generates:
  - **Triggers** (2-3): Observable conditions
  - **Scenarios** (1-2): Technology risk scenarios
  - **Events** (1-2 per scenario): Materialised risks
  - **Controls** (2-4): Reusable mitigations
  - **Treatments** (1-2): Bundled controls
  - **Evidence** (compliance rules): Required artefacts
  - **Risk Rating** (procedural rules): Low/Medium/Medium-High/High

**Concurrency:** `asyncio.Semaphore(5)` — 5 rules in parallel
- **Cost Guardrail:** `max_rules_for_enrichment` caps per-rule enrichment calls
- **Progress Logging:** Emits progress every `progress_log_interval` processed rules
- **Checkpoint:** `enrich.json`

##### **Stage 4: `lexical_node`**
- **Input:** `enrichments` (extract unique triggers)
- **Output:** `lexical_units`
- **Logic:** For each trigger, LLM extracts 3-5 key phrases that indicate the trigger in solution docs
- **Cost Guardrail:** `max_triggers_for_lexical` caps lexical extraction volume
- **Progress Logging:** Emits progress every `progress_log_interval` processed batches
- **Checkpoint:** `lexical.json`

**Example:**
```json
{
  "phrase": "Splunk logs",
  "maps_to_trigger": "TRG-006-1",
  "maps_to_data_category": "PersonalInformation",
  "maps_to_activity": "Log",
  "related_phrases": ["application logs", "telemetry data"]
}
```

**Purpose:** Enable downstream regex/NLP-based signal detection.

##### **Stage 5: `postprocess_internal_rules_node`**
- **Input:** `consolidated_rules`, `enrichments`
- **Output:** `internal_rules`
- **Logic:** LLM-based contextual rewrite of extracted rules into bank-internal structured statements for two audiences:
  - `RiskExecutiveLLM` (procedural): risk-rating rule (`InherentRisk` always populated; `Impact/Likelihood` populated when inferable)
  - `EngineeringTeams` (compliance): compliance-check rule (`InherentRisk/Impact/Likelihood` set to `NA`)
- **Format:** `{Rules, InherentRisk, Impact, Likelihood}` plus traceability fields
- **Cost Guardrail:** `max_rules_for_postprocess` caps LLM rewrite calls
- **Progress Logging:** Emits progress every `progress_log_interval` processed rules
- **Failure Strategy:** Falls back to deterministic rewrite when an LLM call fails
- **Checkpoint:** `postprocess.json`

---

#### **4. LLM Client (`llm/`)**

**Purpose:** Abstract LLM provider behind a consistent interface.

**Key Functions:**
```python
def get_llm(settings: Settings | None = None) -> ChatOpenAI:
    return ChatOpenAI(
        model=settings.model_name,      # e.g., "gpt-4o"
        temperature=0.0,                 # deterministic extraction
        api_key=settings.api_key,
        base_url=settings.api_base,      # LiteLLM proxy
        max_tokens=4096,
    )

def get_structured_llm(schema, settings=None):
    llm = get_llm(settings)
    return llm.with_structured_output(schema)  # Pydantic binding
```

**LiteLLM Compatibility:**
- `base_url` parameter allows proxying to any LiteLLM endpoint
- Supports OpenAI, Anthropic, Cohere, Azure, local models

---

#### **5. Ontology (`ontology/`)**

**Purpose:** Define and populate the RDF knowledge graph.

##### **TBox (`schema.py`)**
Defines the ontology schema (classes, properties, enums):

**Classes:**
```turtle
ex:PolicySource a rdfs:Class .
ex:PolicyClause a rdfs:Class .
ex:Trigger a rdfs:Class .
ex:Rule a rdfs:Class .
ex:ProceduralRule rdfs:subClassOf ex:Rule .
ex:ComplianceRule rdfs:subClassOf ex:Rule .
ex:RiskScenario a rdfs:Class .
ex:RiskEvent a rdfs:Class .
ex:Control a rdfs:Class .
ex:RiskTreatment a rdfs:Class .
ex:EvidenceRequirement a rdfs:Class .
ex:LexicalUnit a rdfs:Class .
```

**Properties:**
```turtle
ex:derivedFrom rdfs:domain ex:Rule ; rdfs:range ex:PolicyClause .
ex:activates rdfs:domain ex:Trigger ; rdfs:range ex:Rule .
ex:hasPrecondition rdfs:domain ex:Rule ; rdfs:range ex:Trigger .
ex:leadsToEvent rdfs:domain ex:RiskScenario ; rdfs:range ex:RiskEvent .
ex:mitigatedBy rdfs:domain ex:RiskScenario ; rdfs:range ex:RiskTreatment .
ex:implementsControl rdfs:domain ex:RiskTreatment ; rdfs:range ex:Control .
ex:mapsToTrigger rdfs:domain ex:LexicalUnit ; rdfs:range ex:Trigger .
```

**Enums:**
```turtle
ex:ratingLow a ex:RiskRating ; ex:riskRatingValue "Low" .
ex:ratingMedium a ex:RiskRating ; ex:riskRatingValue "Medium" .
ex:ratingMedHigh a ex:RiskRating ; ex:riskRatingValue "Medium-High" .
ex:ratingHigh a ex:RiskRating ; ex:riskRatingValue "High" .
```

##### **ABox (`builder.py`)**
Populates instance data from Pydantic models:

**URI Minting:**
```python
# Rules: RULE-001 → ex:RULE_001
# Triggers: TRG-001-1 → ex:TRG_001_1
# Controls: CTL-001-2 → ex:CTL_001_2
```

**Deduplication:**
Controls and triggers are deduplicated globally:
```python
control_uris: dict[str, URIRef] = {}
for ctrl in all_controls:
    if ctrl.control_id not in control_uris:
        control_uris[ctrl.control_id] = ns[safe_uri(ctrl.control_id)]
        g.add((control_uris[ctrl.control_id], RDF.type, ns["Control"]))
```

**Traceability:**
Every rule links back to source clauses:
```python
for clause_ref in rule.source_clause_refs:
    clause_uri = ns[safe_uri(clause_ref)]
    g.add((rule_uri, ns["derivedFrom"], clause_uri))
    g.add((source_uri, ns["hasClause"], clause_uri))
```

---

#### **6. Export (`export/`)**

**Purpose:** Serialize the knowledge graph to multiple formats.

**Writers:**

##### **Turtle (`write_turtle`)**
- **TBox:** `schema.ttl` (ontology definitions)
- **ABox:** `{doc}_risk_graph.ttl` (instance data)
- **Format:** RDF Turtle (most compact, standards-compliant)

##### **JSON (`write_json`)**
- **Structure:** Flat JSON with `rules`, `enrichments`, `lexical_units`, `internal_bank_rules`
- **Use Case:** Programmatic consumption by downstream agents
- **Format:**
```json
{
  "generated_at": "2026-02-15T12:00:00Z",
  "source": {...},
  "total_rules": 12,
  "entries": [
    {
      "rule": {...},
      "enrichment": {
        "triggers": [...],
        "scenarios": [...],
        "controls": [...]
      }
    }
  ],
  "lexical_units": [...],
  "internal_bank_rules": [
    {
      "Rules": "Collects/Handles Sensitive Personal Information",
      "InherentRisk": "High",
      "Impact": "NA",
      "Likelihood": "NA"
    }
  ]
}
```

##### **Internal Rules JSON (`write_internal_rules_json`)**
- **Structure:** Dedicated structured rule set for internal use by risk teams and LLM evaluators
- **Use Case:** Apply standardized bank risk logic to technology applications

##### **Markdown (`write_markdown`)**
- **Structure:** Human-readable report with tables
- **Sections:**
  1. Document metadata
  2. Rules (with triggers, scenarios, controls, evidence)
  3. Lexical signal map
  4. Internal bank structured rules

**Example:**
```markdown
## RULE-001: Protect personal information from misuse

**Type**: procedural | **Inherent Risk**: High

#### Triggers
| ID | Label |
|---|---|
| TRG-001-1 | Personal information stored or processed |

#### Risk Scenarios & Events
- **SCN-001-1**: Weak access controls
  - EVT-001-1: Unauthorised access to customer PI _database_

#### Controls
| ID | Control |
|---|---|
| CTL-001-1 | RBAC + least privilege |
| CTL-001-2 | Encryption at rest |
```

---

## Data Flow

### End-to-End Flow

```
┌──────────────┐
│ Input Doc    │ (PDF/DOCX/TXT)
│ APP.pdf      │
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ Ingest       │ → Load via LangChain → Section-aware chunking
│              │    (2000 chars, 200 overlap)
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ Extract      │ → Per-chunk LLM calls (async, semaphore=5)
│ 45 chunks    │    → 87 RawObligations
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ Consolidate  │ → TF-IDF pre-group (15 clusters)
│              │    → LLM merge per cluster
│              │    → 22 ConsolidatedRules (75% reduction)
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ Enrich       │ → Per-rule LLM calls (async, semaphore=5)
│              │    → 22 RuleEnrichments
│              │       (triggers, scenarios, controls, etc.)
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ Lexical      │ → Collect unique triggers (38 triggers)
│              │    → Extract phrases per trigger
│              │    → 142 LexicalUnits
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ Build RDF    │ → Mint URIs (ex:RULE_001, ex:TRG_001_1)
│ Graph        │    → Deduplicate controls/triggers
│              │    → Link: Rule ←derivedFrom→ Clause
│              │           Trigger ←activates→ Rule
│              │           Scenario ←leadsToEvent→ Event
└──────┬───────┘
       │
       ▼
┌──────────────┐
│ Export       │ → schema.ttl (TBox)
│              │    → APP_risk_graph.ttl (ABox)
│              │    → APP_risk_graph.json
│              │    → APP_summary.md
└──────────────┘
```

---

## Ontology Design

### Conceptual Model

The ontology implements a **multi-layered risk knowledge graph**:

```
PolicySource
    └─ hasClause → PolicyClause
                       ↓ derivedFrom
                    Rule (ProceduralRule | ComplianceRule)
                       ├─ hasPrecondition → Trigger
                       │                       ↓ activates (back to Rule)
                       ├─ indicatesScenario → RiskScenario
                       │                           ├─ leadsToEvent → RiskEvent
                       │                           └─ mitigatedBy → RiskTreatment
                       │                                                 └─ implementsControl → Control
                       ├─ recommendsControl → Control
                       ├─ requiresEvidence → EvidenceRequirement (compliance only)
                       └─ producesRating → RiskRating (procedural only)

LexicalUnit
    ├─ mapsToTrigger → Trigger
    ├─ mapsToDataCategory → DataCategory
    ├─ mapsToActivity → ProcessingActivity
    └─ relatedLexical → LexicalUnit
```

### Key Design Patterns

#### **1. Rule Type Polymorphism**
```turtle
ex:Rule a rdfs:Class .
ex:ProceduralRule rdfs:subClassOf ex:Rule .
ex:ComplianceRule rdfs:subClassOf ex:Rule .
```

**Distinction:**
- **ProceduralRule:** Produces a risk rating (used in risk assessment calculations)
- **ComplianceRule:** Requires evidence artefacts (used in compliance checklists)

#### **2. Trigger Activation Pattern**
```turtle
ex:Trigger --ex:activates--> ex:Rule
ex:Rule --ex:hasPrecondition--> ex:Trigger
```

**Bidirectional links** enable two query patterns:
1. "What rules does this trigger activate?" (forward)
2. "What triggers activate this rule?" (backward)

#### **3. Scenario → Event → Treatment Chain**
```turtle
ex:RiskScenario --ex:leadsToEvent--> ex:RiskEvent
ex:RiskScenario --ex:mitigatedBy--> ex:RiskTreatment
ex:RiskTreatment --ex:implementsControl--> ex:Control
```

Enables queries like:
```sparql
# Find all controls that mitigate a specific scenario
SELECT ?control WHERE {
  ex:SCN_001_1 ex:mitigatedBy ?treatment .
  ?treatment ex:implementsControl ?control .
}
```

#### **4. Lexical Signal Layer**
```turtle
ex:LexicalUnit --ex:mapsToTrigger--> ex:Trigger
ex:LexicalUnit --ex:relatedLexical--> ex:LexicalUnit
```

**Purpose:** Enable downstream NLP agents to detect triggers in solution descriptions.

**Example Query:**
```sparql
# Find all triggers indicated by phrases containing "database"
SELECT ?trigger WHERE {
  ?lex a ex:LexicalUnit ;
       rdfs:label ?phrase ;
       ex:mapsToTrigger ?trigger .
  FILTER (CONTAINS(LCASE(?phrase), "database"))
}
```

---

## LLM Integration

### Structured Output Strategy

All LLM calls use **function calling / structured output mode** via LangChain's `with_structured_output()`:

```python
llm = ChatOpenAI(model="gpt-4o", temperature=0.0, ...)
structured_llm = llm.with_structured_output(ChunkExtractionResult)

messages = [
    SystemMessage(content=EXTRACTION_SYSTEM),
    HumanMessage(content=EXTRACTION_USER.format(...))
]

result: ChunkExtractionResult = structured_llm.invoke(messages)
```

**Benefits:**
- **Type Safety:** Guaranteed valid Pydantic instances
- **No Parsing:** No regex/JSON parsing failures
- **Schema Enforcement:** LLM sees Pydantic `Field(description=...)` as schema docs

### Conciseness Enforcement

Every prompt includes:
```
Do NOT explain reasoning. Do NOT add preamble.
Only return structured data.
```

Every Pydantic field has length constraints:
```python
title: str = Field(description="Short imperative title, max 12 words")
description: str = Field(description="One sentence, max 30 words")
```

These constraints are visible in the JSON schema sent to the LLM.

### Temperature & Determinism

- **Temperature:** `0.0` for all extraction/consolidation/enrichment calls
- **Rationale:** Regulatory analysis demands consistency across runs

### Error Handling

```python
tasks = [asyncio.create_task(run_item(item)) for item in items]
for task in asyncio.as_completed(tasks):
    try:
        result = await task
    except Exception as e:
        logger.warning("Stage item failed: %s", e)
    # Progress is emitted every N completions
```

Failed LLM calls are logged but don't halt the pipeline.

---

## Scalability & Performance

### Current Performance Profile

**Benchmark:** 45 chunks, 87 raw obligations, 22 consolidated rules

| Stage | Time | Concurrency | Bottleneck |
|-------|------|-------------|------------|
| Ingest | 0.2s | Sequential | File I/O |
| Extract | 12s | 5 parallel | LLM API |
| Consolidate | 8s | Sequential (per cluster) | LLM API |
| Enrich | 15s | 5 parallel | LLM API |
| Lexical | 6s | 5 parallel | LLM API |
| Postprocess | 4s | 5 parallel | LLM API |
| Build RDF | 0.1s | Sequential | CPU |
| **Total** | **~46s** | | |

### Optimization Opportunities

#### **1. Increase Concurrency**
Current: `semaphore(5)`
Tunable via: `POLICY_EXTRACTION_CONCURRENCY=10`

**Trade-off:** Higher concurrency → more LLM API rate limit risk

#### **2. Batch LLM Calls**
Current: 1 chunk → 1 LLM call
Potential: 3 chunks → 1 LLM call (with structured output array)

**Trade-off:** Increased latency per call, reduced total calls

#### **3. Caching**
- Stage checkpoints now skip already completed work across reruns.
- Additional opportunity: cache TF-IDF similarity matrices for consolidation pre-grouping.

#### **4. Streaming**
For large documents (500+ chunks), stream chunks through pipeline without loading all into memory.

### Operational Cost Controls

The runtime includes explicit cost/time guardrails:

- `max_obligations_for_consolidation` (default: `400`)
- `max_rules_for_enrichment` (default: `60`)
- `max_triggers_for_lexical` (default: `180`)
- `max_rules_for_postprocess` (default: `60`)
- `progress_log_interval` (default: `10`)

For focused bank-tech output:
- `focus_target_min_rules` / `focus_target_max_rules` (default: `30-50`)

---

## Extensibility

### Adding New Document Formats

**Location:** `ingestion/loader.py`

```python
_LOADER_MAP = {
    ".pdf": ("langchain_community.document_loaders", "PyPDFLoader"),
    ".docx": ("langchain_community.document_loaders", "Docx2txtLoader"),
    ".txt": ("langchain_community.document_loaders", "TextLoader"),
    # Add new format:
    ".md": ("langchain_community.document_loaders", "UnstructuredMarkdownLoader"),
}
```

### Adding New Ontology Classes

**Steps:**
1. Add class to `ontology/schema.py`:
   ```python
   g.add((ns["NewClass"], RDF.type, RDFS.Class))
   ```
2. Add Pydantic model to `models/risk.py`
3. Update `enrichment.py` prompt to extract instances
4. Update `ontology/builder.py` to serialize instances

### Adding New Pipeline Stages

**Example:** Add a "summarization" stage after enrichment.

1. Create `agents/nodes/summarize.py`:
   ```python
   def summarize_node(state: dict) -> dict:
       rules = state["consolidated_rules"]
       summary = llm.invoke("Summarize these rules...")
       return {"document_summary": summary}
   ```

2. Update `agents/graph.py`:
   ```python
   graph.add_node("summarize", summarize_node)
   graph.add_edge("enrich_rules", "summarize")
   graph.add_edge("summarize", "lexical")
   ```

3. Update `agents/state.py`:
   ```python
   class PipelineState(TypedDict):
       ...
       document_summary: Annotated[str, _replace]
   ```

---

## Deployment

### Development Setup

```bash
# 1. Clone repository
cd /path/to/CBA

# 2. Create virtual environment
python3.9 -m venv venv
source venv/bin/activate

# 3. Install dependencies
pip install -e ".[dev]"

# 4. Configure environment
cp .env.example .env
# Edit .env with your LLM API credentials

# 5. Run tests
pytest tests/ -v

# 6. Analyze a sample document (resumable + cost guarded)
python -m policy_analyzer.cli tests/fixtures/sample_policy.txt \
  --output ./output \
  --resume \
  --focus-bank-tech \
  --focus-min-rules 30 \
  --focus-max-rules 50 \
  --max-enrichment-rules 60 \
  --verbose
```

### Production Deployment Options

#### **Option 1: Docker Container**

```dockerfile
FROM python:3.11-slim

WORKDIR /app
COPY . /app

RUN pip install --no-cache-dir -e .

ENTRYPOINT ["python", "-m", "policy_analyzer"]
```

**Usage:**
```bash
docker build -t policy-analyzer .
docker run -v ./docs:/docs -v ./output:/output \
  -e POLICY_API_KEY=sk-... \
  policy-analyzer /docs/APP.pdf --output /output --resume
```

#### **Option 2: Cloud Function**

Package as a serverless function (AWS Lambda, GCP Cloud Functions):

```python
def handler(event, context):
    file_path = download_from_s3(event['bucket'], event['key'])
    state = run_pipeline(file_path, settings)
    upload_to_s3(state['turtle_path'], ...)
    return {"statusCode": 200}
```

#### **Option 3: REST API**

Wrap with FastAPI:

```python
from fastapi import FastAPI, UploadFile

app = FastAPI()

@app.post("/analyze")
async def analyze(file: UploadFile):
    temp_path = save_upload(file)
    state = run_pipeline(temp_path, settings)
    return {
        "turtle_url": upload_to_storage(state['turtle_path']),
        "json_url": upload_to_storage(state['json_path']),
    }
```

### Configuration Management

All settings are managed via `pydantic-settings`:

**Hierarchy:**
1. `.env` file (development)
2. Environment variables (production)
3. CLI flags (one-off overrides)

**Environment Variables:**
```bash
POLICY_API_KEY=sk-...
POLICY_API_BASE=http://localhost:4000
POLICY_MODEL_NAME=gpt-4o
POLICY_TEMPERATURE=0.0
POLICY_CHUNK_SIZE=2000
POLICY_RDF_NAMESPACE=http://yourorg.com/risk#
POLICY_PROGRESS_LOG_INTERVAL=10
POLICY_MAX_OBLIGATIONS_FOR_CONSOLIDATION=400
POLICY_MAX_RULES_FOR_ENRICHMENT=60
POLICY_MAX_TRIGGERS_FOR_LEXICAL=180
POLICY_MAX_RULES_FOR_POSTPROCESS=60
POLICY_FOCUS_TARGET_MIN_RULES=30
POLICY_FOCUS_TARGET_MAX_RULES=50
```

---

## Appendix

### Dependencies

**Core:**
- `langchain-openai` — LLM client with structured output
- `langgraph` — Pipeline orchestration
- `pydantic>=2.0` — Data validation
- `rdflib` — RDF graph manipulation
- `scikit-learn` — TF-IDF for deduplication

**CLI:**
- `typer` — CLI framework
- `rich` — Terminal UI

**Document Parsing:**
- `pypdf` — PDF extraction
- `python-docx` — DOCX extraction
- `langchain-text-splitters` — Recursive chunking

**Python 3.9 Compatibility:**
- `eval_type_backport` — Enables `X | Y` syntax with Pydantic v2

### File Counts

- **Python modules:** 25
- **Tests:** 21 test cases across 3 files
- **Lines of code:** ~1,800 (excluding tests)

### License

MIT License (assumed — update if different)

### Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/new-stage`)
3. Add tests for new functionality
4. Ensure all tests pass (`pytest tests/ -v`)
5. Submit a pull request

---

**End of Architecture Document**
