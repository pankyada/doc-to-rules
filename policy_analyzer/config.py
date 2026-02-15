"""Application configuration via environment variables."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # LLM
    api_key: str = "sk-placeholder"
    api_base: str = "http://localhost:4000"
    model_name: str = "gpt-4o"
    temperature: float = 0.0
    max_tokens: int = 4096

    # Chunking
    chunk_size: int = 2000
    chunk_overlap: int = 200
    min_chunk_size: int = 100

    # Processing
    extraction_concurrency: int = 5
    enrichment_batch_size: int = 3
    progress_log_interval: int = 10
    dedup_similarity_threshold: float = 0.4
    focus_bank_technology: bool = True
    focus_target_min_rules: int = 30
    focus_target_max_rules: int = 50
    focus_obligation_min_score: int = 2
    focus_rule_min_score: int = 3
    max_obligations_for_consolidation: int = 400
    max_rules_for_enrichment: int = 60
    max_triggers_for_lexical: int = 180
    max_rules_for_postprocess: int = 60

    # RDF
    rdf_namespace: str = "http://org.example/risk#"

    # Output
    output_dir: str = "./output"

    model_config = {"env_prefix": "POLICY_", "env_file": ".env"}
