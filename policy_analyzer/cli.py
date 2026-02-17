"""CLI entrypoint for the policy analyzer."""

from __future__ import annotations

import logging
import time
import warnings
from pathlib import Path
from typing import Optional

warnings.filterwarnings(
    "ignore",
    message=r".*urllib3 v2 only supports OpenSSL 1\.1\.1\+.*LibreSSL.*",
)
warnings.filterwarnings(
    "ignore",
    category=UserWarning,
    message=r"(?s)Pydantic serializer warnings:.*",
)

import typer
from rich.console import Console
from rich.logging import RichHandler

from policy_analyzer.agents.graph import run_pipeline
from policy_analyzer.config import Settings
from policy_analyzer.export.writers import (
    write_html,
    write_internal_rules_json,
    write_json,
    write_markdown,
    write_turtle,
)

app = typer.Typer(
    name="policy-analyzer",
    help="Analyze regulatory documents and produce an RDF risk knowledge graph.",
)
console = Console()


@app.command()
def analyze(
    file: Path = typer.Argument(..., help="Path to regulatory document (PDF/DOCX/TXT)"),
    output: Optional[Path] = typer.Option(None, "--output", "-o", help="Output directory"),
    model: Optional[str] = typer.Option(
        None, "--model", "-m", help="Model name (LiteLLM compatible)"
    ),
    api_base: Optional[str] = typer.Option(
        None, "--api-base", help="LLM API base URL"
    ),
    api_key: Optional[str] = typer.Option(None, "--api-key", help="API key"),
    namespace: Optional[str] = typer.Option(
        None, "--namespace", "-n", help="RDF namespace URI"
    ),
    focus_bank_tech: Optional[bool] = typer.Option(
        None,
        "--focus-bank-tech/--no-focus-bank-tech",
        help="Filter rules to obligations relevant to banking technology solutions",
    ),
    focus_min_rules: Optional[int] = typer.Option(
        None,
        "--focus-min-rules",
        help="Minimum focused rule count target",
    ),
    focus_max_rules: Optional[int] = typer.Option(
        None,
        "--focus-max-rules",
        help="Maximum focused rule count target",
    ),
    checkpoint_dir: Optional[Path] = typer.Option(
        None,
        "--checkpoint-dir",
        help="Directory for per-stage checkpoints (default: <output>/checkpoints/<doc-stem>)",
    ),
    resume: bool = typer.Option(
        True,
        "--resume/--no-resume",
        help="Resume from completed stage checkpoints if available",
    ),
    start_from: Optional[str] = typer.Option(
        None,
        "--start-from",
        help="Force rerun from stage: ingest|extract|consolidate|enrich|lexical|postprocess",
    ),
    stop_after: Optional[str] = typer.Option(
        None,
        "--stop-after",
        help="Stop after stage: ingest|extract|consolidate|enrich|lexical|postprocess",
    ),
    max_obligations: Optional[int] = typer.Option(
        None,
        "--max-obligations",
        help="Cap obligations entering consolidation to control cost",
    ),
    max_enrichment_rules: Optional[int] = typer.Option(
        None,
        "--max-enrichment-rules",
        help="Cap rules sent to enrichment stage to control cost",
    ),
    max_lexical_triggers: Optional[int] = typer.Option(
        None,
        "--max-lexical-triggers",
        help="Cap triggers sent to lexical stage to control cost",
    ),
    max_postprocess_rules: Optional[int] = typer.Option(
        None,
        "--max-postprocess-rules",
        help="Cap rules sent to LLM postprocess rewrite stage to control cost",
    ),
    progress_interval: Optional[int] = typer.Option(
        None,
        "--progress-interval",
        help="Log progress every N completed items within expensive stages",
    ),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable debug logging"),
):
    """Analyze a regulatory document and produce a risk knowledge graph."""
    # Setup logging
    log_level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(message)s",
        handlers=[RichHandler(console=console, show_time=False, show_path=False)],
    )

    if not file.exists():
        console.print(f"[red]File not found: {file}[/red]")
        raise typer.Exit(1)

    # Load defaults from .env/environment, then override only explicitly passed CLI options.
    settings = Settings()
    output_dir = output or Path(settings.output_dir)
    effective_checkpoint_dir = checkpoint_dir or (output_dir / "checkpoints" / file.stem)
    settings = settings.model_copy(
        update={
            "api_key": api_key if api_key is not None else settings.api_key,
            "api_base": api_base if api_base is not None else settings.api_base,
            "model_name": model if model is not None else settings.model_name,
            "rdf_namespace": namespace if namespace is not None else settings.rdf_namespace,
            "output_dir": str(output_dir),
            "focus_bank_technology": (
                focus_bank_tech if focus_bank_tech is not None else settings.focus_bank_technology
            ),
            "focus_target_min_rules": (
                focus_min_rules if focus_min_rules is not None else settings.focus_target_min_rules
            ),
            "focus_target_max_rules": (
                focus_max_rules if focus_max_rules is not None else settings.focus_target_max_rules
            ),
            "max_obligations_for_consolidation": (
                max_obligations
                if max_obligations is not None
                else settings.max_obligations_for_consolidation
            ),
            "max_rules_for_enrichment": (
                max_enrichment_rules
                if max_enrichment_rules is not None
                else settings.max_rules_for_enrichment
            ),
            "max_triggers_for_lexical": (
                max_lexical_triggers
                if max_lexical_triggers is not None
                else settings.max_triggers_for_lexical
            ),
            "max_rules_for_postprocess": (
                max_postprocess_rules
                if max_postprocess_rules is not None
                else settings.max_rules_for_postprocess
            ),
            "progress_log_interval": (
                progress_interval if progress_interval is not None else settings.progress_log_interval
            ),
        }
    )

    console.print(f"[bold]Policy Analyzer[/bold]")
    console.print(f"  Document: {file}")
    console.print(f"  Model: {settings.model_name}")
    console.print(f"  Output: {output_dir}")
    console.print(f"  Checkpoints: {effective_checkpoint_dir}")
    console.print(f"  Resume: {'enabled' if resume else 'disabled'}")
    if start_from:
        console.print(f"  Start from: {start_from}")
    if stop_after:
        console.print(f"  Stop after: {stop_after}")
    console.print(f"  Focus: {'bank + technology' if settings.focus_bank_technology else 'all obligations'}")
    if settings.focus_bank_technology:
        console.print(f"  Focus target rules: {settings.focus_target_min_rules}-{settings.focus_target_max_rules}")
    console.print(
        "  Cost caps: obligations<=%d, enrich_rules<=%d, lexical_triggers<=%d, postprocess_rules<=%d"
        % (
            settings.max_obligations_for_consolidation,
            settings.max_rules_for_enrichment,
            settings.max_triggers_for_lexical,
            settings.max_rules_for_postprocess,
        )
    )
    console.print()

    start = time.time()

    # Run the pipeline
    try:
        with console.status("[bold green]Running analysis pipeline..."):
            state = run_pipeline(
                str(file),
                settings,
                checkpoint_dir=str(effective_checkpoint_dir),
                resume=resume,
                start_from=start_from,
                stop_after=stop_after,
            )
    except ValueError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1)

    elapsed = time.time() - start
    source = state.get("source_meta")
    rules = state.get("consolidated_rules", [])
    enrichments = state.get("enrichments", [])
    lexical_units = state.get("lexical_units", [])
    internal_rules = state.get("internal_rules", [])

    console.print(f"\n[green]Pipeline complete in {elapsed:.1f}s[/green]")
    console.print(f"  Chunks processed: {len(state.get('chunks', []))}")
    console.print(
        f"  Raw obligations: {sum(len(e.obligations) for e in state.get('chunk_extractions', []))}"
    )
    console.print(f"  Consolidated rules: {len(rules)}")
    console.print(f"  Enrichments: {len(enrichments)}")
    console.print(f"  Lexical units: {len(lexical_units)}")
    console.print(f"  Internal bank rules: {len(internal_rules)}")

    if stop_after and stop_after != "postprocess":
        console.print(
            f"\n[yellow]Stopped after stage '{stop_after}'. Checkpoints saved in {effective_checkpoint_dir}.[/yellow]"
        )
        console.print("[yellow]Re-run with --resume to continue from the next stage.[/yellow]")
        return

    # Export all formats
    console.print("\n[bold]Exporting...[/bold]")

    if source is None:
        console.print("[red]Missing source metadata; unable to export outputs.[/red]")
        raise typer.Exit(1)

    schema_path, turtle_path = write_turtle(
        output_dir, source, rules, enrichments, lexical_units, settings
    )
    console.print(f"  Turtle schema: {schema_path}")
    console.print(f"  Turtle data:   {turtle_path}")

    json_path = write_json(output_dir, source, rules, enrichments, lexical_units, internal_rules)
    console.print(f"  JSON:          {json_path}")

    internal_rules_path = write_internal_rules_json(output_dir, source, internal_rules)
    console.print(f"  Internal JSON: {internal_rules_path}")

    md_path = write_markdown(output_dir, source, rules, enrichments, lexical_units, internal_rules)
    console.print(f"  Markdown:      {md_path}")

    html_path = write_html(output_dir, source, rules, enrichments, lexical_units, internal_rules)
    console.print(f"  HTML:          {html_path}")

    console.print("\n[bold green]Done.[/bold green]")


if __name__ == "__main__":
    app()
