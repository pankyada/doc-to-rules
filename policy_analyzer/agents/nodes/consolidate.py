"""Stage 2 node — deduplicate and consolidate raw obligations into rules."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import numpy as np
from langchain_core.messages import HumanMessage, SystemMessage
from sklearn.cluster import AgglomerativeClustering
from sklearn.feature_extraction.text import TfidfVectorizer

from policy_analyzer.config import Settings
from policy_analyzer.llm.client import get_structured_llm
from policy_analyzer.models.consolidated import ConsolidatedRule, ConsolidationOutput
from policy_analyzer.models.extraction import RawObligation
from policy_analyzer.prompts.consolidation import CONSOLIDATION_SYSTEM, CONSOLIDATION_USER

logger = logging.getLogger(__name__)

_BANK_PATTERNS = (
    r"\bbank(?:ing)?\b",
    r"\bfinancial institutions?\b",
    r"\bapra\b",
    r"\bprudential\b",
    r"\badi\b",
    r"\bauthori[sz]ed deposit[- ]taking institutions?\b",
    r"\bcredit (?:provider|reporting|reporting body|reporting participant|licensee)\b",
    r"\bloan(?:s|ing)?\b",
    r"\blend(?:er|ing)?\b",
    r"\bmortgage(?:s|d)?\b",
    r"\bpayment(?:s)?\b",
    r"\bcard (?:issuer|scheme|network)\b",
    r"\bmerchant(?:s)?\b",
    r"\bdeposit(?:s| accounts?)\b",
    r"\btransaction accounts?\b",
    r"\bfintech\b",
)

_TECH_PATTERNS = (
    r"\btechnolog(?:y|ies)\b",
    r"\btechnical\b",
    r"\bsystems?\b",
    r"\bsoftware\b",
    r"\bapplications?\b",
    r"\bplatforms?\b",
    r"\bapi(?:s)?\b",
    r"\bdatabases?\b",
    r"\bcloud\b",
    r"\bservers?\b",
    r"\bnetworks?\b",
    r"\bcyber(?:security)?\b",
    r"\bsecurity\b",
    r"\bencryption\b",
    r"\bauthentication\b",
    r"\bauthori[sz]ation\b",
    r"\baccess control\b",
    r"\baudit trail\b",
    r"\blog(?:ging|s)?\b",
    r"\bmonitor(?:ing)?\b",
    r"\bincident response\b",
    r"\bautomated\b",
    r"\balgorithm(?:s)?\b",
    r"\bmachine learning\b",
    r"\bmodels?\b",
    r"\bdigital\b",
    r"\bonline\b",
    r"\belectronic\b",
    r"\bintegration(?:s)?\b",
    r"\btokeni[sz]ation\b",
    r"\bde-?identif(?:y|ied|ication)\b",
    r"\bdata breach(?:es)?\b",
)

_DATA_OPS_PATTERNS = (
    r"\bhandle (?:credit-related )?personal information\b",
    r"\bcredit-related personal information\b",
    r"\bprocess(?:ing)? personal information\b",
    r"\bcollect personal information\b",
    r"\buse personal information\b",
    r"\bdisclos(?:e|ure) personal information\b",
    r"\bstore personal information\b",
    r"\bretain personal information\b",
    r"\bdestroy personal information\b",
    r"\bcorrection request\b",
    r"\baccess request\b",
    r"\binformation security\b",
    r"\bprivacy impact assessment\b",
)

_META_PATTERNS = (
    r"\bcreative commons\b",
    r"\bcopyright\b",
    r"\baccessibility statement\b",
    r"\bcontact oaic\b",
    r"\btable of contents\b",
    r"\bchapter overview\b",
    r"\bthis guideline\b",
    r"\bthese guidelines\b",
    r"\bread(?:ers)? should read\b",
    r"\bpublish(?:ing|er)\b",
    r"\breuse content\b",
    r"\bthird-party quotes?\b",
)


_CONTROL_PATTERNS = (
    r"\breasonable steps\b",
    r"\bimplement (?:practices|procedures|systems|controls)\b",
    r"\bprotect\b",
    r"\bsecure\b",
    r"\bcomply\b",
    r"\bconsent\b",
    r"\bnotify\b",
    r"\bresponse\b",
    r"\bassess\b",
    r"\bverify\b",
    r"\bcorrect\b",
)

_REGULATORY_PATTERNS = (
    r"\bapp\s*\d+\b",
    r"\bsection\s*\d+[a-z]*\b",
    r"\bpart\s*[ivx0-9a-z]+\b",
    r"\bprivacy act\b",
)


def _count_matches(patterns: tuple[str, ...], text: str) -> int:
    return sum(1 for pattern in patterns if re.search(pattern, text))


def _obligation_text(obligation: RawObligation) -> str:
    return " ".join(
        [
            obligation.title,
            obligation.description,
            obligation.verbatim_excerpt,
            obligation.source_clause_ref,
            " ".join(obligation.actors),
        ]
    ).lower()


def _rule_text(rule: ConsolidatedRule) -> str:
    return " ".join(
        [
            rule.title,
            rule.description,
            " ".join(rule.source_clause_refs),
            " ".join(rule.actors),
        ]
    ).lower()


def _is_meta_text(text: str) -> bool:
    return _count_matches(_META_PATTERNS, text) > 0


def _focus_relevance_score(text: str) -> int:
    if _is_meta_text(text):
        return -10

    bank_hits = _count_matches(_BANK_PATTERNS, text)
    tech_hits = _count_matches(_TECH_PATTERNS, text)
    data_hits = _count_matches(_DATA_OPS_PATTERNS, text)
    control_hits = _count_matches(_CONTROL_PATTERNS, text)
    regulatory_hits = _count_matches(_REGULATORY_PATTERNS, text)

    return (
        (2 * tech_hits)
        + (3 * data_hits)
        + (2 * control_hits)
        + min(bank_hits, 1)
        + min(regulatory_hits, 1)
    )


def _is_bank_technology_obligation(obligation: RawObligation, min_score: int = 2) -> bool:
    return _focus_relevance_score(_obligation_text(obligation)) >= min_score


def _is_bank_technology_rule(rule: ConsolidatedRule, min_score: int = 3) -> bool:
    return _focus_relevance_score(_rule_text(rule)) >= min_score


def _select_focus_rules(rules: list[ConsolidatedRule], settings: Settings) -> list[ConsolidatedRule]:
    if not rules:
        return []

    target_min = min(settings.focus_target_min_rules, settings.focus_target_max_rules)
    target_max = max(settings.focus_target_min_rules, settings.focus_target_max_rules)
    scored_rules = [(rule, _focus_relevance_score(_rule_text(rule))) for rule in rules]
    ranked = sorted(
        scored_rules,
        key=lambda item: (
            item[1],
            item[0].confidence,
            len(item[0].source_clause_refs),
            len(item[0].merged_from),
        ),
        reverse=True,
    )

    selected: list[ConsolidatedRule] = [
        rule
        for rule, score in ranked
        if score >= settings.focus_rule_min_score
    ]

    if len(selected) > target_max:
        return selected[:target_max]

    if len(selected) < target_min:
        seen = {
            (rule.title, rule.description, tuple(rule.source_clause_refs), tuple(rule.actors))
            for rule in selected
        }
        for rule, _score in ranked:
            key = (rule.title, rule.description, tuple(rule.source_clause_refs), tuple(rule.actors))
            if key in seen:
                continue
            selected.append(rule)
            seen.add(key)
            if len(selected) >= target_min:
                break

    return selected[:target_max]


def _resequence_rule_ids(rules: list[ConsolidatedRule]) -> None:
    for idx, rule in enumerate(rules, start=1):
        rule.rule_id = f"RULE-{idx:03d}"


def _pregroup_obligations(
    obligations: list[RawObligation],
    threshold: float = 0.4,
) -> list[list[RawObligation]]:
    """Group similar obligations using TF-IDF cosine similarity.

    Returns clusters of obligations that are likely duplicates or overlaps.
    Singletons are returned as single-element lists.
    """
    if len(obligations) <= 1:
        return [obligations] if obligations else []

    descriptions = [f"{o.title}. {o.description}" for o in obligations]
    tfidf = TfidfVectorizer(stop_words="english").fit_transform(descriptions)
    similarity = (tfidf * tfidf.T).toarray()

    distance = 1.0 - similarity
    np.fill_diagonal(distance, 0)
    # Clip negative values from floating point errors
    distance = np.clip(distance, 0, 2)

    if len(obligations) == 2:
        # AgglomerativeClustering needs at least 2 samples but with n_clusters=None
        # and distance_threshold it may fail. Handle directly.
        if similarity[0, 1] >= threshold:
            return [obligations]
        return [[o] for o in obligations]

    clustering = AgglomerativeClustering(
        n_clusters=None,
        distance_threshold=1.0 - threshold,
        metric="precomputed",
        linkage="average",
    ).fit(distance)

    groups: dict[int, list[RawObligation]] = {}
    for idx, label in enumerate(clustering.labels_):
        groups.setdefault(label, []).append(obligations[idx])

    return list(groups.values())


def consolidate_node(state: dict[str, Any]) -> dict[str, Any]:
    """Deduplicate and consolidate raw obligations into rules."""
    chunk_extractions = state["chunk_extractions"]
    settings: Settings = state.get("settings") or Settings()

    # Flatten all obligations
    all_obligations: list[RawObligation] = []
    for extraction in chunk_extractions:
        all_obligations.extend(extraction.obligations)

    extracted_count = len(all_obligations)

    if settings.focus_bank_technology:
        non_meta_obligations = [
            obligation for obligation in all_obligations if not _is_meta_text(_obligation_text(obligation))
        ]
        ranked_obligations = sorted(
            (
                (obligation, _focus_relevance_score(_obligation_text(obligation)))
                for obligation in non_meta_obligations
            ),
            key=lambda item: item[1],
            reverse=True,
        )
        all_obligations = [
            obligation
            for obligation, score in ranked_obligations
            if score >= settings.focus_obligation_min_score
        ]
        if len(all_obligations) < settings.focus_target_min_rules:
            backfill_target = min(
                len(ranked_obligations),
                max(settings.focus_target_max_rules * 3, settings.focus_target_min_rules),
            )
            all_obligations = [obligation for obligation, _score in ranked_obligations[:backfill_target]]

        logger.info(
            "Focus filter kept %d/%d obligations for bank technology scope",
            len(all_obligations),
            extracted_count,
        )

    if not all_obligations:
        logger.warning("No obligations extracted — nothing to consolidate")
        return {"consolidated_rules": []}

    if (
        settings.max_obligations_for_consolidation > 0
        and len(all_obligations) > settings.max_obligations_for_consolidation
    ):
        logger.warning(
            "Capping consolidation input obligations to %d/%d to control cost",
            settings.max_obligations_for_consolidation,
            len(all_obligations),
        )
        all_obligations = all_obligations[: settings.max_obligations_for_consolidation]

    logger.info("Consolidating %d raw obligations...", len(all_obligations))

    # Phase 1: TF-IDF pre-grouping
    groups = _pregroup_obligations(all_obligations, settings.dedup_similarity_threshold)
    logger.info("Pre-grouped into %d clusters", len(groups))

    # Phase 2: LLM-based merge per cluster
    llm = get_structured_llm(ConsolidationOutput, settings)
    all_rules: list[ConsolidatedRule] = []
    rule_counter = 1
    focus_hint = (
        "Prefer rules that map to technology/privacy/security controls used in banking solutions. Keep high-signal obligations even if banking terms are implicit."
        if settings.focus_bank_technology
        else "Output all rules represented in the cluster."
    )

    total_groups = len(groups)
    for group_idx, group in enumerate(groups, start=1):
        obligations_data = [o.model_dump() for o in group]
        messages = [
            SystemMessage(
                content=CONSOLIDATION_SYSTEM.format(
                    start_id=rule_counter,
                    focus_hint=focus_hint,
                )
            ),
            HumanMessage(content=CONSOLIDATION_USER.format(
                obligations_json=json.dumps(obligations_data, indent=2, default=str)
            )),
        ]

        try:
            result: ConsolidationOutput = llm.invoke(messages)
            # Reassign stable IDs
            for rule in result.rules:
                rule.rule_id = f"RULE-{rule_counter:03d}"
                rule_counter += 1
            all_rules.extend(result.rules)
        except Exception as e:
            logger.warning("Consolidation failed for a cluster of %d: %s", len(group), e)
            # Fallback: pass through as individual rules
            for obl in group:
                all_rules.append(
                    ConsolidatedRule(
                        rule_id=f"RULE-{rule_counter:03d}",
                        title=obl.title,
                        description=obl.description,
                        rule_type="compliance",
                        obligation_type=obl.obligation_type,
                        actors=obl.actors,
                        source_clause_refs=[obl.source_clause_ref],
                        merged_from=[obl.obligation_id],
                        confidence=1.0,
                    )
                )
                rule_counter += 1

        interval = max(1, settings.progress_log_interval)
        if group_idx % interval == 0 or group_idx == total_groups:
            logger.info(
                "Consolidation progress: %d/%d clusters processed",
                group_idx,
                total_groups,
            )

    if settings.focus_bank_technology:
        pre_filter_count = len(all_rules)
        all_rules = _select_focus_rules(all_rules, settings)
        logger.info(
            "Rule focus filter kept %d/%d consolidated rules (target %d-%d)",
            len(all_rules),
            pre_filter_count,
            min(settings.focus_target_min_rules, settings.focus_target_max_rules),
            max(settings.focus_target_min_rules, settings.focus_target_max_rules),
        )

    _resequence_rule_ids(all_rules)

    logger.info(
        "Consolidated %d obligations (from %d extracted) → %d rules (%.0f%% reduction)",
        len(all_obligations),
        extracted_count,
        len(all_rules),
        (1 - len(all_rules) / max(len(all_obligations), 1)) * 100,
    )

    return {"consolidated_rules": all_rules}
