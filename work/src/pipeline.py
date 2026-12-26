"""Shared, leakage-safe feature engineering, model training, evaluation, and playbook ranking.

Single source of truth used by:
- work/scripts/run_capstone_eval.py (benchmark receipts & editorial figures)
- work/notebooks/w05..w07 & capstone.ipynb
- agent/tools.py (Search Scout Agent v2)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier

REPO_ROOT = Path(__file__).resolve().parents[2]
RAW_DATA_PATH = REPO_ROOT / "data" / "raw" / "content_refresh_anonymized.csv"

# 13 clean, non-collinear, non-leaking features (char_count dropped due to r=0.996 with word_count;
# avg_position==0 explicitly separated into is_unranked + avg_position_clean=100.0).
CLEAN_FEATURES: list[str] = [
    "log_impressions_90d",
    "log_clicks_90d",
    "log_sessions_90d",
    "days_with_impressions",
    "days_with_sessions",
    "content_age_days",
    "days_since_last_update",
    "avg_position_clean",
    "is_unranked",
    "ctr",
    "engagement_rate",
    "scroll_rate",
    "word_count",
]

# Legacy 13-feature set (for transparent v1 vs v2 ablation in audits & notebooks).
LEGACY_FEATURES: list[str] = [
    "log_impressions_90d",
    "log_clicks_90d",
    "log_sessions_90d",
    "days_with_impressions",
    "days_with_sessions",
    "content_age_days",
    "days_since_last_update",
    "avg_position",
    "ctr",
    "engagement_rate",
    "scroll_rate",
    "word_count",
    "char_count",
]

FEATURE_LABELS: dict[str, str] = {
    "log_impressions_90d": "Log Impressions (90d)",
    "log_clicks_90d": "Log Clicks (90d)",
    "log_sessions_90d": "Log Sessions (90d)",
    "days_with_impressions": "Days with Impressions",
    "days_with_sessions": "Days with Sessions",
    "content_age_days": "Content Age (days)",
    "days_since_last_update": "Days Since Last Update",
    "avg_position_clean": "Avg SERP Position (unranked=100)",
    "is_unranked": "Is Unranked (pos=0 flag)",
    "ctr": "Click-Through Rate (CTR)",
    "engagement_rate": "Engagement Rate",
    "scroll_rate": "Scroll Rate",
    "word_count": "Word Count",
}

FORBIDDEN_LEAKAGE_COLUMNS: tuple[str, ...] = (
    "trend_direction",
    "trend_pct",
    "impressions_last_30d",
    "clicks_last_30d",
    "sessions_last_30d",
    "impressions_prev_30d",
    "clicks_prev_30d",
    "sessions_prev_30d",
)


def resolve_data_path(explicit_path: str | Path | None = None) -> Path:
    """Resolve anonymized dataset path safely across repo root, notebooks, or agent dir."""
    if explicit_path is not None:
        p = Path(explicit_path)
        if p.exists():
            return p
        raise FileNotFoundError(f"Dataset not found at explicit path: {p}")

    candidates = [
        RAW_DATA_PATH,
        Path("data/raw/content_refresh_anonymized.csv"),
        Path("../data/raw/content_refresh_anonymized.csv"),
        Path("../../data/raw/content_refresh_anonymized.csv"),
    ]
    for path in candidates:
        if path.exists():
            return path.resolve()
    raise FileNotFoundError(
        "Dataset 'data/raw/content_refresh_anonymized.csv' not found in expected paths."
    )


def load_and_prepare_dataset(path: str | Path | None = None) -> pd.DataFrame:
    """Load anonymized CSV and add clean, zero-leakage engineered features and binary target."""
    csv_path = resolve_data_path(path)
    df = pd.read_csv(csv_path)

    # Target: observed 30d-over-30d organic decline
    df["is_declining"] = (df["trend_direction"] == "down").astype(int)

    # Safe numeric coercion
    num_cols = [
        "impressions_90d",
        "clicks_90d",
        "sessions_90d",
        "days_with_impressions",
        "days_with_sessions",
        "content_age_days",
        "days_since_last_update",
        "avg_position",
        "ctr",
        "engagement_rate",
        "scroll_rate",
        "word_count",
        "char_count",
    ]
    for col in num_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    # Log transforms for heavy-tailed volume signals
    df["log_impressions_90d"] = np.log1p(df["impressions_90d"].clip(lower=0.0))
    df["log_clicks_90d"] = np.log1p(df["clicks_90d"].clip(lower=0.0))
    df["log_sessions_90d"] = np.log1p(df["sessions_90d"].clip(lower=0.0))

    # Fix avg_position == 0 sentinel (1,205 rows = 4.02% unranked pages)
    df["is_unranked"] = (df["avg_position"] <= 0.0).astype(float)
    df["avg_position_clean"] = np.where(df["avg_position"] > 0.0, df["avg_position"], 100.0)

    return df


def compute_baseline_score(df: pd.DataFrame) -> np.ndarray:
    """Transparent rule-based heuristic benchmark (no target info, no learned weights)."""
    vis = df["impressions_90d"].rank(pct=True).fillna(0.0)
    fresh = df["days_since_last_update"].rank(pct=True).fillna(0.0)
    pos_clean = df["avg_position"].clip(lower=1.0, upper=50.0)
    pos_norm = 1.0 - ((pos_clean - 1.0) / 49.0)
    has_pos = (df["avg_position"] > 0.0).astype(float)
    pos_score = pos_norm * vis * has_pos
    return (0.40 * vis + 0.35 * fresh + 0.25 * pos_score).to_numpy(dtype=float)


def build_models(random_state: int = 42) -> dict[str, Any]:
    """Return equal-class-weighted candidate models for fair head-to-head comparison."""
    return {
        "L2 Logistic Regression": Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "clf",
                    LogisticRegression(
                        C=1.0,
                        max_iter=1000,
                        class_weight="balanced",
                        random_state=random_state,
                    ),
                ),
            ]
        ),
        "Decision Tree": DecisionTreeClassifier(
            max_depth=5,
            min_samples_leaf=20,
            class_weight="balanced",
            random_state=random_state,
        ),
        "Random Forest": RandomForestClassifier(
            n_estimators=200,
            max_depth=8,
            min_samples_leaf=10,
            class_weight="balanced_subsample",
            random_state=random_state,
            n_jobs=-1,
        ),
    }


def precision_at_k(y_true: np.ndarray, scores: np.ndarray, k: int = 50) -> float:
    """Compute Precision@K deterministically with stable ordering."""
    y_arr = np.asarray(y_true, dtype=int)
    s_arr = np.asarray(scores, dtype=float)
    if len(y_arr) == 0:
        return 0.0
    k_eff = min(k, len(y_arr))
    order = np.argsort(-s_arr, kind="mergesort")[:k_eff]
    return float(y_arr[order].mean())


def delong_roc_test(
    y_true: np.ndarray, scores_a: np.ndarray, scores_b: np.ndarray
) -> dict[str, float]:
    """Fast DeLong test (Sun & Xu 2014) for two correlated ROC-AUC curves."""
    y = np.asarray(y_true, dtype=int)
    pos_idx = np.where(y == 1)[0]
    neg_idx = np.where(y == 0)[0]
    m, n = len(pos_idx), len(neg_idx)

    def _structural_components(scores: np.ndarray) -> tuple[float, np.ndarray, np.ndarray]:
        x = scores[pos_idx]
        z = scores[neg_idx]
        # Rank-based exact placement values O((m+n) log(m+n))
        all_scores = np.concatenate([x, z])
        ranks_all = stats.rankdata(all_scores)
        ranks_x = stats.rankdata(x)
        ranks_z = stats.rankdata(z)
        v10 = (ranks_all[:m] - ranks_x) / n
        v01 = 1.0 - (ranks_all[m:] - ranks_z) / m
        auc = float(v10.mean())
        return auc, v10, v01

    auc_a, v10_a, v01_a = _structural_components(np.asarray(scores_a, dtype=float))
    auc_b, v10_b, v01_b = _structural_components(np.asarray(scores_b, dtype=float))

    s10 = np.cov(np.vstack([v10_a, v10_b]), ddof=1)
    s01 = np.cov(np.vstack([v01_a, v01_b]), ddof=1)
    s = s10 / m + s01 / n

    diff = auc_a - auc_b
    var = float(s[0, 0] + s[1, 1] - 2.0 * s[0, 1])
    se = float(np.sqrt(max(var, 1e-12)))
    z_stat = float(diff / se)
    p_val = float(2.0 * stats.norm.sf(abs(z_stat)))

    return {
        "auc_a": auc_a,
        "auc_b": auc_b,
        "diff": float(diff),
        "se": se,
        "z_stat": z_stat,
        "p_value": p_val,
    }


def bootstrap_metric_ci(
    y_true: np.ndarray,
    scores: np.ndarray,
    metric_fn,
    n_resamples: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """Row-level non-parametric percentile 95% bootstrap CI."""
    rng = np.random.default_rng(seed)
    y = np.asarray(y_true, dtype=int)
    s = np.asarray(scores, dtype=float)
    n = len(y)
    point = float(metric_fn(y, s))
    vals = np.empty(n_resamples, dtype=float)
    for i in range(n_resamples):
        idx = rng.integers(0, n, size=n)
        vals[i] = float(metric_fn(y[idx], s[idx]))
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return {"point": point, "mean": float(vals.mean()), "ci_low": float(lo), "ci_high": float(hi)}


def diagnose_page(row: pd.Series | dict[str, Any]) -> dict[str, Any]:
    """Deterministic diagnostic reason-code and editorial action assignment.

    CTR in dataset is stored in percentage points (median 0.07%, p75 0.29%).
    Rules prioritize Page-1 defense first, then striking-distance CTR leaks,
    then thin visible content, then general model-flagged review.
    """
    impr = float(row["impressions_90d"])
    pos = float(row["avg_position"])
    ctr = float(row["ctr"])
    stale = float(row["days_since_last_update"])
    age = float(row["content_age_days"])
    wc = float(row["word_count"])

    reasons: list[str] = []
    actions: list[str] = []

    if 0 < pos <= 10 and impr >= 500 and (stale >= 60 or age >= 180):
        reasons.append("page_one_decay_risk")
        actions.append("urgent_refresh_title_defense")

    if impr >= 500 and 0 < pos <= 20 and ctr < 0.30:
        reasons.append("low_ctr_visible_page")
        actions.append("optimize_snippet_meta")

    if 0 < wc < 1000 and impr >= 250 and 0 < pos <= 20:
        reasons.append("thin_visible_page")
        actions.append("expand_and_refresh")

    if stale >= 180 and impr >= 500 and "page_one_decay_risk" not in reasons:
        reasons.append("stale_visible_page")
        actions.append("urgent_refresh_title_defense")

    if not reasons:
        reasons.append("model_decay_signal")
        actions.append("routine_editorial_review")

    action_display = {
        "urgent_refresh_title_defense": "Urgent Refresh & Title Defense",
        "optimize_snippet_meta": "Optimize Snippet & Meta Tags",
        "expand_and_refresh": "Expand Depth & Refresh",
        "routine_editorial_review": "Routine Editorial Review",
    }

    return {
        "primary_reason_code": reasons[0],
        "suggested_action": actions[0],
        "action_label": action_display[actions[0]],
        "all_triggers": reasons,
    }


def evaluate_group_kfold(
    df: pd.DataFrame, features: list[str] = CLEAN_FEATURES, n_splits: int = 5
) -> dict[str, Any]:
    """Run strict client-grouped K-Fold CV across all 32 clients."""
    gkf = GroupKFold(n_splits=n_splits)
    X = df[features].to_numpy(dtype=float)
    y = df["is_declining"].to_numpy(dtype=int)
    groups = df["client_id"].to_numpy()
    base_scores = compute_baseline_score(df)

    model_names = ["Baseline Heuristic", *build_models().keys()]
    per_model: dict[str, dict[str, list[float]]] = {
        m: {"p50": [], "p100": [], "auc": [], "ap": []} for m in model_names
    }
    fold_meta: list[dict[str, Any]] = []

    for fold_idx, (tr, te) in enumerate(gkf.split(X, y, groups), start=1):
        y_te = y[te]
        fold_meta.append(
            {
                "fold": fold_idx,
                "n_rows": int(len(te)),
                "n_clients": int(len(np.unique(groups[te]))),
                "base_rate": float(y_te.mean()),
            }
        )

        # Baseline
        b_te = base_scores[te]
        per_model["Baseline Heuristic"]["p50"].append(precision_at_k(y_te, b_te, 50))
        per_model["Baseline Heuristic"]["p100"].append(precision_at_k(y_te, b_te, 100))
        per_model["Baseline Heuristic"]["auc"].append(float(roc_auc_score(y_te, b_te)))
        per_model["Baseline Heuristic"]["ap"].append(float(average_precision_score(y_te, b_te)))

        # ML models
        for name, model in build_models(random_state=42).items():
            model.fit(X[tr], y[tr])
            probs = model.predict_proba(X[te])[:, 1]
            per_model[name]["p50"].append(precision_at_k(y_te, probs, 50))
            per_model[name]["p100"].append(precision_at_k(y_te, probs, 100))
            per_model[name]["auc"].append(float(roc_auc_score(y_te, probs)))
            per_model[name]["ap"].append(float(average_precision_score(y_te, probs)))

    summary: dict[str, Any] = {}
    for name, m in per_model.items():
        summary[name] = {
            "p50_mean": float(np.mean(m["p50"])),
            "p50_std": float(np.std(m["p50"], ddof=0)),
            "p50_folds": [round(v, 4) for v in m["p50"]],
            "p100_mean": float(np.mean(m["p100"])),
            "p100_std": float(np.std(m["p100"], ddof=0)),
            "auc_mean": float(np.mean(m["auc"])),
            "auc_std": float(np.std(m["auc"], ddof=0)),
            "ap_mean": float(np.mean(m["ap"])),
            "ap_std": float(np.std(m["ap"], ddof=0)),
        }

    return {"n_splits": n_splits, "folds": fold_meta, "models": summary}


def evaluate_multi_seed_holdout(
    df: pd.DataFrame, features: list[str] = CLEAN_FEATURES, n_seeds: int = 20
) -> dict[str, Any]:
    """Evaluate LR vs RF across 20 random 80/20 client-holdout seeds (0..19)."""
    X = df[features].to_numpy(dtype=float)
    y = df["is_declining"].to_numpy(dtype=int)
    groups = df["client_id"].to_numpy()
    base_scores = compute_baseline_score(df)

    lr_p50, rf_p50, dt_p50, base_p50 = [], [], [], []
    lr_auc, rf_auc = [], []
    base_rates = []
    lr_max_share, rf_max_share = [], []

    for seed in range(n_seeds):
        gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=seed)
        tr, te = next(gss.split(X, y, groups))
        y_te = y[te]
        g_te = groups[te]
        base_rates.append(float(y_te.mean()))
        base_p50.append(precision_at_k(y_te, base_scores[te], 50))

        models = build_models(random_state=seed)
        for name, model in models.items():
            model.fit(X[tr], y[tr])
            probs = model.predict_proba(X[te])[:, 1]
            p50 = precision_at_k(y_te, probs, 50)
            top50_clients = pd.Series(g_te[np.argsort(-probs, kind="mergesort")[:50]])
            max_client_slots = int(top50_clients.value_counts().iloc[0])
            if name == "L2 Logistic Regression":
                lr_p50.append(p50)
                lr_auc.append(float(roc_auc_score(y_te, probs)))
                lr_max_share.append(max_client_slots)
            elif name == "Random Forest":
                rf_p50.append(p50)
                rf_auc.append(float(roc_auc_score(y_te, probs)))
                rf_max_share.append(max_client_slots)
            elif name == "Decision Tree":
                dt_p50.append(p50)

    lr_arr = np.asarray(lr_p50)
    rf_arr = np.asarray(rf_p50)
    diff = lr_arr - rf_arr
    t_stat, t_p = stats.ttest_rel(lr_arr, rf_arr)
    w_stat, w_p = stats.wilcoxon(diff, zero_method="wilcox")

    return {
        "n_seeds": n_seeds,
        "avg_base_rate": float(np.mean(base_rates)),
        "lr_p50_mean": float(lr_arr.mean()),
        "lr_p50_std": float(lr_arr.std(ddof=0)),
        "lr_p50_min": float(lr_arr.min()),
        "lr_p50_max": float(lr_arr.max()),
        "rf_p50_mean": float(rf_arr.mean()),
        "rf_p50_std": float(rf_arr.std(ddof=0)),
        "rf_p50_min": float(rf_arr.min()),
        "rf_p50_max": float(rf_arr.max()),
        "dt_p50_mean": float(np.mean(dt_p50)),
        "base_p50_mean": float(np.mean(base_p50)),
        "lr_auc_mean": float(np.mean(lr_auc)),
        "rf_auc_mean": float(np.mean(rf_auc)),
        "lr_vs_rf_delta_mean": float(diff.mean()),
        "lr_vs_rf_delta_std": float(diff.std(ddof=0)),
        "lr_wins": int((diff > 0).sum()),
        "ties": int((diff == 0).sum()),
        "rf_wins": int((diff < 0).sum()),
        "paired_t_stat": float(t_stat),
        "paired_t_p": float(t_p),
        "wilcoxon_stat": float(w_stat),
        "wilcoxon_p": float(w_p),
        "lr_avg_max_single_client_slots": float(np.mean(lr_max_share)),
        "rf_avg_max_single_client_slots": float(np.mean(rf_max_share)),
        "rf_max_single_client_slots_worst": int(np.max(rf_max_share)),
        "lr_max_single_client_slots_worst": int(np.max(lr_max_share)),
    }


def fit_full_lr_model(df: pd.DataFrame, features: list[str] = CLEAN_FEATURES) -> Pipeline:
    """Fit the production clean L2 Logistic Regression pipeline on all 30,000 rows."""
    model = build_models(random_state=42)["L2 Logistic Regression"]
    model.fit(df[features].to_numpy(dtype=float), df["is_declining"].to_numpy(dtype=int))
    return model


def build_operational_queue(
    scored_df: pd.DataFrame,
    *,
    score_col: str = "decay_prob",
    top_n: int = 50,
    min_impressions: int = 500,
    max_position: float = 20.0,
    visibility_gated: bool = True,
    exposure_weighted: bool = False,
) -> pd.DataFrame:
    """Construct an editorial queue under explicit policy rules (no silent conflation)."""
    cand = scored_df.copy()
    if visibility_gated:
        cand = cand[
            (cand["avg_position"] > 0.0)
            & (cand["avg_position"] <= max_position)
            & (cand["impressions_90d"] >= min_impressions)
        ].copy()

    if exposure_weighted:
        cand["rank_score"] = cand[score_col] * np.log1p(cand["impressions_90d"].clip(lower=0.0))
    else:
        cand["rank_score"] = cand[score_col]

    top = cand.sort_values(
        ["rank_score", "impressions_90d"], ascending=[False, False], kind="mergesort"
    ).head(top_n).copy()

    diags = [diagnose_page(row) for _, row in top.iterrows()]
    top["primary_reason_code"] = [d["primary_reason_code"] for d in diags]
    top["suggested_action"] = [d["suggested_action"] for d in diags]
    top["action_label"] = [d["action_label"] for d in diags]
    top["all_triggers"] = [", ".join(d["all_triggers"]) for d in diags]
    top["priority_rank"] = np.arange(1, len(top) + 1)
    return top
