"""Deterministic, LR-backed toolset for the Search Intelligence Scout CLI.

Every metric and priority probability is computed directly from
data/raw/content_refresh_anonymized.csv and the clean 13-feature L2 Logistic
Regression pipeline defined in work/src/pipeline.py. No LLM participates in
scoring or metric retrieval.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from work.src.pipeline import (
    CLEAN_FEATURES,
    build_operational_queue,
    diagnose_page,
    fit_full_lr_model,
    load_and_prepare_dataset,
    resolve_data_path,
)

MODEL_VERSION = "L2-LogReg-Clean13-v2"


@lru_cache(maxsize=4)
def _load_scored_dataset(resolved_path: str) -> pd.DataFrame:
    """Load dataset once, fit clean L2 LR once, and cache scored rows."""
    df = load_and_prepare_dataset(resolved_path)
    model = fit_full_lr_model(df, CLEAN_FEATURES)
    df = df.copy()
    df["decay_prob"] = model.predict_proba(df[CLEAN_FEATURES].to_numpy(dtype=float))[:, 1]
    return df


def _get_scored_df(data_path: str | Path | None = None) -> pd.DataFrame:
    path = resolve_data_path(data_path)
    return _load_scored_dataset(str(path))


def clear_cache() -> None:
    """Clear cached dataset and fitted model (useful in unit tests)."""
    _load_scored_dataset.cache_clear()


def _review_tier(avg_position: float) -> str:
    if 0 < avg_position <= 5:
        return "Tier 1 (High Stakes: SEO Director + Senior Editor)"
    if 5 < avg_position <= 20:
        return "Tier 2 (Standard Review: Senior Content Specialist)"
    return "Tier 3 (Routine Review: Editor / Delegable)"


def tool_get_page_metrics(
    content_id: str, *, data_path: str | Path | None = None
) -> dict[str, Any]:
    """Retrieve grounded 90-day GSC/GA4 metrics for a single content item."""
    try:
        df = _get_scored_df(data_path)
    except FileNotFoundError as exc:
        return {"status": "error", "message": str(exc)}

    cid = content_id.strip()
    row = df[df["content_id"] == cid]
    if row.empty:
        return {"status": "error", "message": f"Content ID '{cid}' not found in dataset."}

    r = row.iloc[0]
    raw_pos = float(r["avg_position"])
    is_unranked = raw_pos <= 0.0
    wc = int(r["word_count"])

    return {
        "status": "success",
        "content_id": str(r["content_id"]),
        "client_id": str(r["client_id"]),
        "impressions_90d": int(r["impressions_90d"]),
        "clicks_90d": int(r["clicks_90d"]),
        "sessions_90d": int(r["sessions_90d"]),
        "avg_position": raw_pos,
        "is_unranked": is_unranked,
        "ctr": float(r["ctr"]),
        "days_since_last_update": int(r["days_since_last_update"]),
        "content_age_days": int(r["content_age_days"]),
        "word_count": wc if wc > 0 else "Unknown/Zero",
        "decay_prob": round(float(r["decay_prob"]), 4),
        "trend_status": (
            "Observed Decline" if int(r["is_declining"]) == 1 else "Observed Stable/Growth"
        ),
    }


def tool_audit_decay(
    content_id: str, *, data_path: str | Path | None = None
) -> dict[str, Any]:
    """Audit one content item using the unified L2 LR decay probability and diagnostic rules."""
    try:
        df = _get_scored_df(data_path)
    except FileNotFoundError as exc:
        return {"status": "error", "message": str(exc)}

    cid = content_id.strip()
    row = df[df["content_id"] == cid]
    if row.empty:
        return {"status": "error", "message": f"Content ID '{cid}' not found in dataset."}

    r = row.iloc[0]
    diag = diagnose_page(r)
    pos = float(r["avg_position"])

    return {
        "status": "success",
        "content_id": cid,
        "model_version": MODEL_VERSION,
        "decay_prob": round(float(r["decay_prob"]), 4),
        "primary_reason_code": diag["primary_reason_code"],
        "suggested_action": diag["suggested_action"],
        "action_label": diag["action_label"],
        "all_triggers": diag["all_triggers"],
        "review_tier": _review_tier(pos),
        "metrics_summary": {
            "impressions": int(r["impressions_90d"]),
            "clicks": int(r["clicks_90d"]),
            "position": pos,
            "is_unranked": pos <= 0.0,
            "ctr_pct": float(r["ctr"]),
            "days_stale": int(r["days_since_last_update"]),
            "content_age_days": int(r["content_age_days"]),
        },
    }


def tool_top_priority_queue(
    top_n: int = 5,
    *,
    visibility_gated: bool = True,
    min_impressions: int = 500,
    max_position: float = 20.0,
    data_path: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Generate the top-N editorial refresh queue using unified L2 LR P(decay)."""
    df = _get_scored_df(data_path)
    top_n = max(1, min(50, int(top_n)))

    q = build_operational_queue(
        df,
        score_col="decay_prob",
        top_n=top_n,
        min_impressions=min_impressions,
        max_position=max_position,
        visibility_gated=visibility_gated,
        exposure_weighted=False,
    )

    queue: list[dict[str, Any]] = []
    for _, row in q.iterrows():
        queue.append(
            {
                "rank": int(row["priority_rank"]),
                "content_id": str(row["content_id"]),
                "decay_prob": round(float(row["decay_prob"]), 4),
                "action": str(row["suggested_action"]),
                "action_label": str(row["action_label"]),
                "reason": str(row["primary_reason_code"]),
                "impressions": int(row["impressions_90d"]),
                "avg_position": round(float(row["avg_position"]), 1),
                "ctr": round(float(row["ctr"]), 2),
                "review_tier": _review_tier(float(row["avg_position"])),
            }
        )
    return queue


_CONCEPT_KB: dict[str, str] = {
    "precision@k": (
        "Precision@K measures the share of genuinely declining pages among the top K "
        "items ranked by a model. In FlyRank, Precision@50 matches an editorial team's "
        "weekly sprint capacity (~50 URLs out of 30,000). Under 5-fold client-grouped CV, "
        "the clean L2 Logistic Regression model reaches 79.6% +/- 12.2% Precision@50 "
        "against a 54.2% dataset base rate and 45.2% heuristic baseline."
    ),
    "target_leakage": (
        "Target leakage occurs when fields that directly encode or derive from the target "
        "label (such as 'trend_direction', 'trend_pct', or trailing 30d/prev-30d sub-windows) "
        "enter the feature matrix. Injecting 'trend_pct' drives ROC-AUC to 1.000; quarantining "
        "all 8 label/sub-window fields keeps evaluation honest."
    ),
    "client_holdout_split": (
        "A grouped evaluation split where entire client domains are held out of training. "
        "Random row splits let tree ensembles memorize tenant traffic baselines (94% P@50 in "
        "random split vs drops as low as 46-48% on worst unseen-client splits). GroupKFold(5) "
        "and 20-seed GroupShuffleSplit evaluate true cross-client generalization."
    ),
    "visibility_gating": (
        "Visibility gating filters candidates to actively ranking pages (SERP position 1-20, "
        ">=500 impressions in 90d) before ranking by pure L2 LR P(decay). On the Seed 42 holdout, "
        "this keeps 84.0% Precision@50 while eliminating Page-8 outliers (pos 76) caused by "
        "un-gated exposure multiplication."
    ),
    "baseline_heuristics": (
        "A transparent, non-learned rule combining impression percentile, staleness percentile, "
        "and page-1 proximity. It serves as an auditable floor (45.2% 5-fold GroupKFold P@50) "
        "that learned models must clearly outperform."
    ),
    "observational_boundary": (
        "All outputs are observational historical associations from a 90-day snapshot, not "
        "causal guarantees. The queue tells editors which pages deserve human inspection first; "
        "it cannot guarantee a Google ranking recovery after an edit."
    ),
}

_CONCEPT_ALIASES: dict[str, str] = {
    "precision@50": "precision@k",
    "precision@100": "precision@k",
    "precision_at_50": "precision@k",
    "precision_at_k": "precision@k",
    "p@50": "precision@k",
    "p@100": "precision@k",
    "p@k": "precision@k",
    "leakage": "target_leakage",
    "data_leakage": "target_leakage",
    "groupkfold": "client_holdout_split",
    "group_kfold": "client_holdout_split",
    "client_holdout": "client_holdout_split",
    "holdout": "client_holdout_split",
    "baseline": "baseline_heuristics",
    "heuristic": "baseline_heuristics",
    "gating": "visibility_gating",
    "visibility_gate": "visibility_gating",
    "policy": "visibility_gating",
    "causality": "observational_boundary",
    "observational": "observational_boundary",
    "guardrail": "observational_boundary",
}


def tool_explain_ml_concept(concept_name: str) -> dict[str, str]:
    """Return a grounded definition from the local ML & search intelligence knowledge base."""
    raw = concept_name.lower().strip().strip("?.! ")
    normalized = raw.replace(" ", "_")

    # Exact key or alias match first
    if normalized in _CONCEPT_KB:
        return {"status": "success", "concept": normalized, "explanation": _CONCEPT_KB[normalized]}
    if normalized in _CONCEPT_ALIASES:
        target = _CONCEPT_ALIASES[normalized]
        return {"status": "success", "concept": target, "explanation": _CONCEPT_KB[target]}

    # Token/substring fallback against aliases and keys
    for alias, target in _CONCEPT_ALIASES.items():
        if alias in normalized or alias.replace("_", " ") in raw:
            return {"status": "success", "concept": target, "explanation": _CONCEPT_KB[target]}
    for key, val in _CONCEPT_KB.items():
        if key in normalized or normalized in key:
            return {"status": "success", "concept": key, "explanation": val}

    supported = ", ".join(sorted(_CONCEPT_KB.keys()))
    return {
        "status": "not_found",
        "concept": concept_name.strip(),
        "explanation": (
            f"No grounded definition found for '{concept_name.strip()}'. "
            f"Supported concepts: {supported}."
        ),
    }
