"""Run full FlyRank Content Refresh evaluation suite and generate editorial figures.

Outputs:
- work/outputs/benchmark_summary.json
- work/outputs/playbook_summary.json
- work/figures/ & docs/figures/:
    1. model_benchmark_cv.png
    2. lr_coefficients.png
    3. queue_policy_tradeoff.png
    4. action_mix.png
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from work.src.pipeline import (
    CLEAN_FEATURES,
    FEATURE_LABELS,
    LEGACY_FEATURES,
    bootstrap_metric_ci,
    build_models,
    build_operational_queue,
    compute_baseline_score,
    delong_roc_test,
    evaluate_group_kfold,
    evaluate_multi_seed_holdout,
    load_and_prepare_dataset,
    precision_at_k,
)

# Editorial palette (colorblind-safe, crisp light-surface contrast)
BG_COLOR = "#FAFBFD"
PANEL_BG = "#FFFFFF"
INK = "#111827"
MUTED = "#4B5563"
GRID = "#E5E7EB"
NAVY = "#0B2545"
TEAL = "#0F766E"
AMBER = "#C27803"
CORAL = "#B42318"
SLATE = "#64748B"
LIGHT_SLATE = "#CBD5E1"


def configure_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": BG_COLOR,
            "axes.facecolor": PANEL_BG,
            "axes.edgecolor": "#D1D5DB",
            "axes.linewidth": 0.9,
            "axes.labelcolor": INK,
            "text.color": INK,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "font.family": "sans-serif",
            "font.sans-serif": ["Segoe UI", "Inter", "DejaVu Sans", "Arial"],
            "axes.titleweight": "bold",
            "axes.titlesize": 12.5,
            "axes.labelsize": 10.5,
            "xtick.labelsize": 9.5,
            "ytick.labelsize": 9.5,
            "legend.frameon": True,
            "legend.facecolor": "#FFFFFF",
            "legend.edgecolor": "#E5E7EB",
            "legend.fontsize": 9.0,
        }
    )


def evaluate_seed42_detail(df: pd.DataFrame) -> dict:
    """Compute Seed 42 holdout comparison (Clean 13 vs Legacy 13), DeLong, bootstrap CI, client share."""
    groups = df["client_id"].to_numpy()
    y = df["is_declining"].to_numpy(dtype=int)
    gss = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=42)
    tr, te = next(gss.split(df, y, groups))
    y_te = y[te]
    g_te = groups[te]
    te_df = df.iloc[te].copy()

    def _run_set(features: list[str]) -> dict:
        X = df[features].to_numpy(dtype=float)
        base_s = compute_baseline_score(df)[te]
        res: dict = {
            "Baseline Heuristic": {
                "p50": precision_at_k(y_te, base_s, 50),
                "p100": precision_at_k(y_te, base_s, 100),
                "auc": float(roc_auc_score(y_te, base_s)),
                "ap": float(average_precision_score(y_te, base_s)),
            }
        }
        probs_map: dict[str, np.ndarray] = {}
        fitted_lr = None
        for name, model in build_models(random_state=42).items():
            model.fit(X[tr], y[tr])
            probs = model.predict_proba(X[te])[:, 1]
            probs_map[name] = probs
            if name == "L2 Logistic Regression":
                fitted_lr = model
            top50_idx = np.argsort(-probs, kind="mergesort")[:50]
            client_counts = pd.Series(g_te[top50_idx]).value_counts().to_dict()
            res[name] = {
                "p50": precision_at_k(y_te, probs, 50),
                "p100": precision_at_k(y_te, probs, 100),
                "auc": float(roc_auc_score(y_te, probs)),
                "ap": float(average_precision_score(y_te, probs)),
                "p50_bootstrap_95ci": bootstrap_metric_ci(
                    y_te, probs, lambda yt, sc: precision_at_k(yt, sc, 50), n_resamples=1000, seed=42
                ),
                "auc_bootstrap_95ci": bootstrap_metric_ci(
                    y_te, probs, lambda yt, sc: float(roc_auc_score(yt, sc)), n_resamples=1000, seed=42
                ),
                "top50_client_counts": {str(k): int(v) for k, v in client_counts.items()},
                "top50_n_clients": int(len(client_counts)),
                "top50_max_client_slots": int(max(client_counts.values())),
            }

        delong_lr_rf = delong_roc_test(
            y_te, probs_map["L2 Logistic Regression"], probs_map["Random Forest"]
        )
        coefs = {}
        if fitted_lr is not None:
            raw_coefs = fitted_lr.named_steps["clf"].coef_[0]
            coefs = {f: round(float(c), 4) for f, c in zip(features, raw_coefs)}
        return {
            "models": res,
            "delong_lr_vs_rf": delong_lr_rf,
            "lr_coefficients": coefs,
            "lr_probs": probs_map["L2 Logistic Regression"],
            "rf_probs": probs_map["Random Forest"],
        }

    clean = _run_set(CLEAN_FEATURES)
    legacy = _run_set(LEGACY_FEATURES)

    # Also compute per-client holdout profile for Seed 42
    client_profile = []
    for cid, grp in te_df.groupby("client_id"):
        client_profile.append(
            {
                "client_id": str(cid),
                "n_rows": int(len(grp)),
                "decline_rate": round(float(grp["is_declining"].mean()), 4),
            }
        )
    client_profile.sort(key=lambda x: -x["n_rows"])

    return {
        "n_train": int(len(tr)),
        "n_test": int(len(te)),
        "n_test_clients": int(len(np.unique(g_te))),
        "test_base_rate": float(y_te.mean()),
        "test_clients": client_profile,
        "clean": clean,
        "legacy": legacy,
        "te_df": te_df,
    }


def build_playbook_comparison(te_df: pd.DataFrame, lr_probs: np.ndarray) -> tuple[dict, pd.DataFrame]:
    """Compare all 4 operational queue policies on Seed 42 unseen clients."""
    scored = te_df.copy()
    scored["decay_prob"] = lr_probs

    configs = [
        ("pure_model_all", "Pure Model P(decay)\n(All pages)", False, False),
        ("visibility_gated_pure", "Visibility-Gated P(decay)\n(Pos 1–20, Impr ≥ 500)", True, False),
        ("exposure_weighted_all", "Exposure-Weighted\n(All pages, P × log Impr)", False, True),
        ("visibility_gated_exposure", "Visibility-Gated\nExposure-Weighted", True, True),
    ]

    policies: dict[str, dict] = {}
    recommended_q = pd.DataFrame()
    for key, label, gated, weighted in configs:
        q = build_operational_queue(
            scored,
            score_col="decay_prob",
            top_n=50,
            min_impressions=500,
            max_position=20.0,
            visibility_gated=gated,
            exposure_weighted=weighted,
        )
        action_counts = q["action_label"].value_counts().to_dict()
        reason_counts = q["primary_reason_code"].value_counts().to_dict()
        policies[key] = {
            "label": label.replace("\n", " "),
            "short_label": label,
            "n_selected": int(len(q)),
            "precision_at_50": round(float(q["is_declining"].mean()), 4),
            "true_declining_count": int(q["is_declining"].sum()),
            "median_impressions": int(round(float(q["impressions_90d"].median()))),
            "total_impressions": int(round(float(q["impressions_90d"].sum()))),
            "median_position": round(float(q["avg_position"].median()), 1),
            "max_position": round(float(q["avg_position"].max()), 1),
            "n_clients": int(q["client_id"].nunique()),
            "min_decay_prob": round(float(q["decay_prob"].min()), 4),
            "max_decay_prob": round(float(q["decay_prob"].max()), 4),
            "action_counts": {str(k): int(v) for k, v in action_counts.items()},
            "reason_counts": {str(k): int(v) for k, v in reason_counts.items()},
        }
        if key == "visibility_gated_pure":
            recommended_q = q

    return policies, recommended_q


def plot_model_benchmark_cv(cv_res: dict, multi_seed: dict, out_path: Path) -> None:
    """Figure 1: 5-Fold GroupKFold P@50 + 20-Seed Holdout Stability & Worst-Case Floor."""
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.6, 5.8), gridspec_kw={"width_ratios": [1.15, 1.0]}
    )
    fig.subplots_adjust(left=0.07, right=0.97, top=0.79, bottom=0.18, wspace=0.26)

    # --- Left Panel: 5-Fold GroupKFold P@50 ---
    order = ["Baseline Heuristic", "Decision Tree", "Random Forest", "L2 Logistic Regression"]
    short_names = ["Heuristic\nBaseline", "Decision\nTree", "Random\nForest", "L2 Logistic\nRegression"]
    colors = [SLATE, "#94A3B8", AMBER, NAVY]

    means = [cv_res["models"][m]["p50_mean"] * 100 for m in order]
    stds = [cv_res["models"][m]["p50_std"] * 100 for m in order]
    folds_list = [[v * 100 for v in cv_res["models"][m]["p50_folds"]] for m in order]

    x = np.arange(len(order))
    ax1.bar(x, means, width=0.52, color=colors, edgecolor="none", zorder=3, alpha=0.92)
    ax1.errorbar(
        x,
        means,
        yerr=stds,
        fmt="none",
        ecolor=INK,
        elinewidth=1.4,
        capsize=5,
        capthick=1.4,
        zorder=5,
    )

    # Individual fold dots placed cleanly along bar sides
    offsets = [-0.15, -0.075, 0.0, 0.075, 0.15]
    for xi, fvals in zip(x, folds_list):
        for dx, fv in zip(offsets, sorted(fvals)):
            ax1.scatter(
                xi + dx,
                fv,
                s=30,
                color="#FFFFFF",
                edgecolor=INK,
                linewidth=1.1,
                zorder=6,
            )

    # Base rate reference line with non-overlapping pill on right edge
    ax1.axhline(54.21, color=CORAL, linestyle="--", linewidth=1.3, zorder=2)
    ax1.text(
        3.46,
        52.4,
        "Base rate 54.2%",
        color=CORAL,
        fontsize=8.5,
        fontweight="bold",
        ha="right",
        va="top",
        bbox=dict(boxstyle="round,pad=0.2", facecolor="#FFF5F5", edgecolor="none", alpha=0.92),
        zorder=7,
    )

    # Place mean labels ABOVE the highest dot or error bar cap so zero collisions happen
    for xi, m_val, s_val, fvals in zip(x, means, stds, folds_list):
        top_anchor = max(m_val + s_val, max(fvals))
        ax1.text(
            xi,
            top_anchor + 3.2,
            f"{m_val:.1f}%",
            ha="center",
            va="bottom",
            fontsize=10.5,
            fontweight="bold",
            color=NAVY if xi == 3 else INK,
        )

    ax1.set_xticks(x)
    ax1.set_xticklabels(short_names, fontsize=9.8, fontweight="medium")
    ax1.set_xlim(-0.52, 3.55)
    ax1.set_ylim(0, 112)
    ax1.set_ylabel("Precision@50 (%)", fontweight="bold")
    ax1.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax1.grid(axis="y", color=GRID, linewidth=0.8, zorder=1)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.set_title("A. 5-Fold Client-Grouped CV (All 32 Clients)", loc="left", pad=10)

    # --- Right Panel: 20-Seed Holdout Distribution (Mean, SD, Min-Max Floor) ---
    ms_models = [
        ("Heuristic\nBaseline", multi_seed["base_p50_mean"] * 100, None, None, None, SLATE),
        ("Decision\nTree", multi_seed["dt_p50_mean"] * 100, None, None, None, "#94A3B8"),
        (
            "Random\nForest",
            multi_seed["rf_p50_mean"] * 100,
            multi_seed["rf_p50_std"] * 100,
            multi_seed["rf_p50_min"] * 100,
            multi_seed["rf_p50_max"] * 100,
            AMBER,
        ),
        (
            "L2 Logistic\nRegression",
            multi_seed["lr_p50_mean"] * 100,
            multi_seed["lr_p50_std"] * 100,
            multi_seed["lr_p50_min"] * 100,
            multi_seed["lr_p50_max"] * 100,
            NAVY,
        ),
    ]

    y = np.arange(len(ms_models))
    ax2.axvline(multi_seed["avg_base_rate"] * 100, color=CORAL, linestyle="--", linewidth=1.3, zorder=2)
    ax2.text(
        multi_seed["avg_base_rate"] * 100 - 1.2,
        -0.44,
        f"Avg base rate {multi_seed['avg_base_rate']*100:.1f}%",
        color=CORAL,
        fontsize=8.3,
        fontweight="bold",
        ha="right",
        va="bottom",
    )

    for yi, (lbl, mean_v, std_v, min_v, max_v, col) in enumerate(ms_models):
        if min_v is not None and max_v is not None:
            # Min-to-max range bar
            ax2.hlines(yi, min_v, max_v, color=col, linewidth=3.2, alpha=0.35, zorder=3)
            # Mean +/- 1 SD thicker band
            ax2.hlines(
                yi,
                max(0, mean_v - std_v),
                min(100, mean_v + std_v),
                color=col,
                linewidth=8.5,
                alpha=0.85,
                zorder=4,
            )
            ax2.scatter([min_v, max_v], [yi, yi], s=42, color="#FFFFFF", edgecolor=col, linewidth=1.6, zorder=5)
            ax2.scatter([mean_v], [yi], s=78, color=col, edgecolor="#FFFFFF", linewidth=1.4, zorder=6)
            ax2.text(
                min_v,
                yi + 0.24,
                f"min {min_v:.0f}%",
                ha="center",
                va="bottom",
                fontsize=8.4,
                fontweight="bold",
                color=CORAL if min_v < 54.6 else MUTED,
            )
            ax2.text(
                mean_v,
                yi - 0.30,
                f"mean {mean_v:.1f}% (±{std_v:.1f})",
                ha="center",
                va="top",
                fontsize=8.6,
                fontweight="bold",
                color=col,
            )
        else:
            ax2.barh(yi, mean_v, height=0.34, color=col, alpha=0.85, zorder=3)
            ax2.text(
                mean_v + 1.8,
                yi,
                f"mean {mean_v:.1f}%",
                va="center",
                ha="left",
                fontsize=8.8,
                fontweight="bold",
                color=INK,
            )

    ax2.set_yticks(y)
    ax2.set_yticklabels([m[0] for m in ms_models], fontsize=9.5)
    ax2.set_xlim(25, 106)
    ax2.set_ylim(-0.62, 3.62)
    ax2.set_xlabel("Holdout Precision@50 Across 20 Random Client Seeds (%)", fontweight="bold")
    ax2.xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.grid(axis="x", color=GRID, linewidth=0.8, zorder=1)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.set_title("B. 20-Seed Holdout Range (Mean, ±1 SD & Worst Floor)", loc="left", pad=10)

    fig.suptitle(
        "L2 Logistic Regression Leads Multi-Fold CV and Avoids Tree Tail-Risk Collapse",
        fontsize=14.2,
        fontweight="bold",
        x=0.07,
        ha="left",
        y=0.95,
    )
    fig.text(
        0.07,
        0.885,
        "Clean 13 features (char_count dropped; avg_position=0 separated via is_unranked). Equal balanced class weights across models.",
        fontsize=9.6,
        color=MUTED,
        ha="left",
    )
    fig.text(
        0.07,
        0.03,
        "Panel A dots show all 5 GroupKFold folds. Panel B thin bar = 20-seed min-max; thick bar = mean ± 1 SD. RF drops to 48% on its worst seed; LR floor is 64%.",
        fontsize=8.5,
        color=MUTED,
        ha="left",
    )

    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def plot_lr_coefficients(coefs: dict[str, float], n_train: int, out_path: Path) -> None:
    """Figure 2: Clean Standardized L2 LR Coefficients (diverging horizontal bar)."""
    items = sorted(coefs.items(), key=lambda kv: kv[1])
    labels = [FEATURE_LABELS.get(k, k) for k, _ in items]
    vals = [v for _, v in items]

    fig, ax = plt.subplots(figsize=(10.6, 6.2))
    fig.subplots_adjust(left=0.31, right=0.93, top=0.82, bottom=0.14)

    y = np.arange(len(items))
    colors = [CORAL if v > 0 else NAVY for v in vals]
    ax.barh(y, vals, height=0.62, color=colors, alpha=0.92, zorder=3)
    ax.axvline(0.0, color=INK, linewidth=1.1, zorder=4)

    max_abs = max(abs(v) for v in vals)
    ax.set_xlim(-max_abs * 1.28, max_abs * 1.28)

    for yi, v in zip(y, vals):
        offset = 0.025 if v >= 0 else -0.025
        ha = "left" if v >= 0 else "right"
        ax.text(
            v + offset,
            yi,
            f"{v:+.3f}",
            va="center",
            ha=ha,
            fontsize=9.2,
            fontweight="bold",
            color=CORAL if v > 0 else NAVY,
        )

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=9.8)
    ax.set_xlabel("Standardized L2 Logistic Regression Coefficient (log-odds per 1 SD)", fontweight="bold")
    ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=1)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.text(
        max_abs * 1.24,
        len(items) - 0.15,
        "Higher decay risk ->",
        ha="right",
        va="bottom",
        fontsize=9.2,
        fontweight="bold",
        color=CORAL,
    )
    ax.text(
        -max_abs * 1.24,
        len(items) - 0.15,
        "<- Lower decay risk (protective)",
        ha="left",
        va="bottom",
        fontsize=9.2,
        fontweight="bold",
        color=NAVY,
    )

    fig.suptitle(
        "What Actually Drives Observed Content Decay in L2 Logistic Regression",
        fontsize=14.0,
        fontweight="bold",
        x=0.05,
        ha="left",
        y=0.95,
    )
    fig.text(
        0.05,
        0.885,
        "High impressions paired with low clicks and active rankings raise risk; unranked pages and established age score lower.",
        fontsize=9.8,
        color=MUTED,
        ha="left",
    )
    fig.text(
        0.05,
        0.03,
        f"Fit on Seed 42 GroupShuffleSplit training fold ({n_train:,} pages, 25 clients; standardized features). Dropping collinear char_count removes the word/char sign flip.",
        fontsize=8.5,
        color=MUTED,
        ha="left",
    )

    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def plot_queue_policy_tradeoff(
    policies: dict, rec_queue: pd.DataFrame, seed42: dict, out_path: Path
) -> None:
    """Figure 3: Queue Policy Trade-Off (left) + Visibility-Gated Top-50 Queue Scatter (right)."""
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(13.8, 5.8), gridspec_kw={"width_ratios": [1.05, 1.15]}
    )
    fig.subplots_adjust(left=0.16, right=0.96, top=0.79, bottom=0.18, wspace=0.28)

    base_pct = seed42["test_base_rate"] * 100.0
    pure_p = policies["pure_model_all"]["precision_at_50"] * 100.0
    rec_p = policies["visibility_gated_pure"]["precision_at_50"] * 100.0
    exp_p = policies["exposure_weighted_all"]["precision_at_50"] * 100.0
    exp_max_pos = policies["exposure_weighted_all"]["max_position"]

    # --- Left Panel: 4 Policies Precision@50 comparison ---
    order = [
        "visibility_gated_exposure",
        "exposure_weighted_all",
        "visibility_gated_pure",
        "pure_model_all",
    ]
    p_labels = [
        "Gated Exposure-\nWeighted",
        "Exposure-Weighted\n(All Pages)",
        "Visibility-Gated\nPure P(decay) [Rec.]",
        "Pure Model P(decay)\n(All Pages)",
    ]
    p_vals = [policies[k]["precision_at_50"] * 100 for k in order]
    p_colors = [LIGHT_SLATE, SLATE, TEAL, NAVY]

    y = np.arange(len(order))
    ax1.barh(y, p_vals, height=0.56, color=p_colors, zorder=3)
    ax1.axvline(base_pct, color=CORAL, linestyle="--", linewidth=1.2, zorder=2)
    ax1.text(
        base_pct + 1.5,
        -0.46,
        f"Holdout base rate {base_pct:.1f}%",
        color=CORAL,
        fontsize=8.4,
        fontweight="bold",
    )

    for yi, k, pv in zip(y, order, p_vals):
        mp = policies[k]["max_position"]
        mi = policies[k]["median_impressions"]
        ax1.text(
            pv + 1.8,
            yi,
            f"{pv:.0f}%  (max pos {mp:.0f}, med {mi:,})",
            va="center",
            ha="left",
            fontsize=8.6,
            fontweight="bold" if k == "visibility_gated_pure" else "normal",
            color=TEAL if k == "visibility_gated_pure" else INK,
        )

    ax1.set_yticks(y)
    ax1.set_yticklabels(p_labels, fontsize=9.2)
    ax1.set_xlim(0, 148)
    ax1.set_xlabel("Holdout Precision@50 (%)", fontweight="bold")
    ax1.xaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax1.set_xticks([0, 20, 40, 60, 80, 100])
    ax1.grid(axis="x", color=GRID, linewidth=0.8, zorder=1)
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.set_title("A. Precision vs. Visibility Policy Trade-Off", loc="left", pad=10)

    # --- Right Panel: Recommended Visibility-Gated Top-50 Scatter (Pos 1-20 only) ---
    action_palette = {
        "Urgent Refresh & Title Defense": CORAL,
        "Optimize Snippet & Meta Tags": AMBER,
        "Expand Depth & Refresh": TEAL,
        "Routine Editorial Review": NAVY,
    }

    for action_name, color in action_palette.items():
        sub = rec_queue[rec_queue["action_label"] == action_name]
        if sub.empty:
            continue
        sizes = np.clip(np.log1p(sub["impressions_90d"]) * 18.0 - 70.0, 48.0, 220.0)
        ax2.scatter(
            sub["avg_position"],
            sub["decay_prob"] * 100,
            s=sizes,
            color=color,
            alpha=0.84,
            edgecolor="#FFFFFF",
            linewidth=0.9,
            label=f"{action_name} ({len(sub)})",
            zorder=4,
        )

    min_p = float(rec_queue["decay_prob"].min() * 100)
    max_p = float(rec_queue["decay_prob"].max() * 100)
    y_lo = max(50.0, min_p - 4.0)
    y_hi = min(100.5, max_p + 3.2)
    ax2.set_ylim(y_lo, y_hi)

    ax2.axvline(10.0, color=MUTED, linestyle=":", linewidth=1.3, zorder=2)
    # Place zone labels at TOP so they never collide with bottom-right legend
    ax2.text(9.6, y_hi - 0.6, "Page 1 (<=10)", ha="right", va="top", fontsize=8.5, color=MUTED, fontweight="bold")
    ax2.text(10.4, y_hi - 0.6, "Striking distance (11–20)", ha="left", va="top", fontsize=8.5, color=MUTED, fontweight="bold")

    ax2.set_xlim(0.5, 21.0)
    ax2.set_xticks([1, 5, 10, 15, 20])
    ax2.set_xlabel("Average SERP Position (1 = top rank; strictly gated <= 20)", fontweight="bold")
    ax2.set_ylabel("L2 LR Decay Probability (%)", fontweight="bold")
    ax2.yaxis.set_major_formatter(mtick.PercentFormatter(decimals=0))
    ax2.grid(True, color=GRID, linewidth=0.8, zorder=1)
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="lower right", frameon=True, fontsize=8.4)
    ax2.set_title(f"B. Visibility-Gated Top-50 ({rec_p:.0f}% P@50, Max Pos {policies['visibility_gated_pure']['max_position']:.1f})", loc="left", pad=10)

    fig.suptitle(
        "Visibility Gating Preserves High Precision While Eliminating Page-8 Noise",
        fontsize=14.0,
        fontweight="bold",
        x=0.04,
        ha="left",
        y=0.95,
    )
    fig.text(
        0.04,
        0.885,
        f"Un-gated exposure weighting drops P@50 from {pure_p:.0f}% to {exp_p:.0f}% and pulls Pos {exp_max_pos:.0f} pages. Gating Pos 1–20 & >=500 impr holds {rec_p:.0f}% P@50.",
        fontsize=9.5,
        color=MUTED,
        ha="left",
    )
    fig.text(
        0.04,
        0.025,
        f"Evaluated on Seed 42 GroupShuffleSplit holdout ({seed42['n_test']:,} pages across {seed42['n_test_clients']} unseen clients). Bubble area scales with log(90d impressions).",
        fontsize=8.5,
        color=MUTED,
        ha="left",
    )

    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def plot_action_mix(rec_queue: pd.DataFrame, policy_meta: dict, out_path: Path) -> None:
    """Figure 4: Clean Editorial Action Mix for Visibility-Gated Top-50 Queue (zero text clipping)."""
    counts = rec_queue["action_label"].value_counts()
    order = [
        "Urgent Refresh & Title Defense",
        "Optimize Snippet & Meta Tags",
        "Expand Depth & Refresh",
        "Routine Editorial Review",
    ]
    present = [(lbl, int(counts.get(lbl, 0))) for lbl in order if counts.get(lbl, 0) > 0]
    present.sort(key=lambda kv: kv[1])  # smallest bottom, largest top

    labels = [kv[0] for kv in present]
    values = [kv[1] for kv in present]
    total = sum(values)

    color_map = {
        "Urgent Refresh & Title Defense": CORAL,
        "Optimize Snippet & Meta Tags": AMBER,
        "Expand Depth & Refresh": TEAL,
        "Routine Editorial Review": NAVY,
    }
    colors = [color_map[lbl] for lbl in labels]

    fig, ax = plt.subplots(figsize=(10.2, 4.8))
    fig.subplots_adjust(left=0.32, right=0.92, top=0.77, bottom=0.17)

    y = np.arange(len(labels))
    ax.barh(y, values, height=0.58, color=colors, alpha=0.92, zorder=3)

    max_v = max(values)
    # Generous right headroom so "XX pages (YY%)" NEVER clips!
    ax.set_xlim(0, max_v * 1.38)

    for yi, val in zip(y, values):
        pct = (val / total) * 100.0
        ax.text(
            val + max_v * 0.025,
            yi,
            f"{val} pages ({pct:.0f}%)",
            va="center",
            ha="left",
            fontsize=10.2,
            fontweight="bold",
            color=INK,
        )

    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=10.0, fontweight="medium")
    ax.set_xlabel("Number of Pages in Weekly Top-50 Sprint", fontweight="bold")
    ax.grid(axis="x", color=GRID, linewidth=0.8, zorder=1)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.suptitle(
        "Prescribed Editorial Action Mix — Visibility-Gated Top-50 Queue",
        fontsize=13.8,
        fontweight="bold",
        x=0.05,
        ha="left",
        y=0.94,
    )
    fig.text(
        0.05,
        0.855,
        f"Policy: Pos 1–20 & >=500 impressions, ranked by clean L2 LR P(decay). Holdout P@50 = {policy_meta['precision_at_50']*100:.0f}% ({policy_meta['true_declining_count']}/50 confirmed declining).",
        fontsize=9.5,
        color=MUTED,
        ha="left",
    )
    fig.text(
        0.05,
        0.03,
        f"Median 90d impressions: {policy_meta['median_impressions']:,} | Max SERP position: {policy_meta['max_position']:.1f} | Unseen clients represented: {policy_meta['n_clients']}/7.",
        fontsize=8.5,
        color=MUTED,
        ha="left",
    )

    fig.savefig(out_path, dpi=300)
    plt.close(fig)


def main() -> None:
    configure_style()
    df = load_and_prepare_dataset()

    print(f"Loaded dataset: {len(df):,} rows, {df['client_id'].nunique()} clients, base rate {df['is_declining'].mean()*100:.2f}%")

    cv_clean = evaluate_group_kfold(df, CLEAN_FEATURES, n_splits=5)
    cv_legacy = evaluate_group_kfold(df, LEGACY_FEATURES, n_splits=5)
    multi_seed = evaluate_multi_seed_holdout(df, CLEAN_FEATURES, n_seeds=20)
    seed42 = evaluate_seed42_detail(df)
    policies, rec_queue = build_playbook_comparison(seed42["te_df"], seed42["clean"]["lr_probs"])

    # Clean old superseded figures
    work_fig_dir = REPO_ROOT / "work" / "figures"
    docs_fig_dir = REPO_ROOT / "docs" / "figures"
    work_fig_dir.mkdir(parents=True, exist_ok=True)
    docs_fig_dir.mkdir(parents=True, exist_ok=True)
    for stale in ("capstone_action_mix.png", "priority_vs_position.png"):
        for d in (work_fig_dir, docs_fig_dir):
            p = d / stale
            if p.exists():
                p.unlink()

    # Generate 4 crisp figures
    fig_paths = {
        "model_benchmark_cv.png": work_fig_dir / "model_benchmark_cv.png",
        "lr_coefficients.png": work_fig_dir / "lr_coefficients.png",
        "queue_policy_tradeoff.png": work_fig_dir / "queue_policy_tradeoff.png",
        "action_mix.png": work_fig_dir / "action_mix.png",
    }

    plot_model_benchmark_cv(cv_clean, multi_seed, fig_paths["model_benchmark_cv.png"])
    plot_lr_coefficients(seed42["clean"]["lr_coefficients"], seed42["n_train"], fig_paths["lr_coefficients.png"])
    plot_queue_policy_tradeoff(policies, rec_queue, seed42, fig_paths["queue_policy_tradeoff.png"])
    plot_action_mix(rec_queue, policies["visibility_gated_pure"], fig_paths["action_mix.png"])

    for name, src in fig_paths.items():
        shutil.copy2(src, docs_fig_dir / name)

    # Serialize benchmark_summary.json
    out_dir = REPO_ROOT / "work" / "outputs"
    out_dir.mkdir(parents=True, exist_ok=True)

    benchmark_payload = {
        "dataset": {
            "rows": int(len(df)),
            "clients": int(df["client_id"].nunique()),
            "base_rate": round(float(df["is_declining"].mean()), 4),
            "unranked_rows": int((df["avg_position"] <= 0.0).sum()),
            "unranked_pct": round(float((df["avg_position"] <= 0.0).mean() * 100.0), 2),
            "word_char_corr": round(float(df["word_count"].corr(df["char_count"])), 4),
        },
        "clean_features": CLEAN_FEATURES,
        "group_kfold_5_clean": cv_clean,
        "group_kfold_5_legacy": cv_legacy,
        "multi_seed_20_clean": multi_seed,
        "seed42_holdout": {
            "n_train": seed42["n_train"],
            "n_test": seed42["n_test"],
            "n_test_clients": seed42["n_test_clients"],
            "test_base_rate": round(seed42["test_base_rate"], 4),
            "test_clients": seed42["test_clients"],
            "clean_models": seed42["clean"]["models"],
            "clean_delong_lr_vs_rf": seed42["clean"]["delong_lr_vs_rf"],
            "clean_lr_coefficients": seed42["clean"]["lr_coefficients"],
            "legacy_models": seed42["legacy"]["models"],
            "legacy_delong_lr_vs_rf": seed42["legacy"]["delong_lr_vs_rf"],
            "legacy_lr_coefficients": seed42["legacy"]["lr_coefficients"],
        },
    }
    (out_dir / "benchmark_summary.json").write_text(
        json.dumps(benchmark_payload, indent=2), encoding="utf-8"
    )

    playbook_payload = {
        "recommended_policy": "visibility_gated_pure",
        "holdout_seed": 42,
        "holdout_rows": seed42["n_test"],
        "holdout_clients": seed42["n_test_clients"],
        "holdout_base_rate": round(seed42["test_base_rate"], 4),
        "policies": policies,
    }
    (out_dir / "playbook_summary.json").write_text(
        json.dumps(playbook_payload, indent=2), encoding="utf-8"
    )

    # Print crisp verification summary
    print("\n=== 5-FOLD GROUPKFOLD (CLEAN 13 FEATURES) ===")
    for m, stats_m in cv_clean["models"].items():
        print(
            f"  {m:<24} | P@50={stats_m['p50_mean']*100:5.1f}% +/- {stats_m['p50_std']*100:4.1f}% "
            f"| P@100={stats_m['p100_mean']*100:5.1f}% | AUC={stats_m['auc_mean']:.3f} | AP={stats_m['ap_mean']:.3f}"
        )
    print("\n=== 20-SEED CLIENT HOLDOUT (CLEAN 13 FEATURES) ===")
    print(
        f"  LR P@50={multi_seed['lr_p50_mean']*100:.1f}%+/-{multi_seed['lr_p50_std']*100:.1f}% "
        f"(min {multi_seed['lr_p50_min']*100:.0f}%, max {multi_seed['lr_p50_max']*100:.0f}%) "
        f"| RF P@50={multi_seed['rf_p50_mean']*100:.1f}%+/-{multi_seed['rf_p50_std']*100:.1f}% "
        f"(min {multi_seed['rf_p50_min']*100:.0f}%, max {multi_seed['rf_p50_max']*100:.0f}%)"
    )
    print(
        f"  LR wins {multi_seed['lr_wins']}/20 (ties {multi_seed['ties']}, RF {multi_seed['rf_wins']}), "
        f"paired t={multi_seed['paired_t_stat']:.3f} p={multi_seed['paired_t_p']:.4f}, "
        f"Wilcoxon p={multi_seed['wilcoxon_p']:.4f}"
    )
    print(
        f"  Avg max single-client slots in Top-50: LR={multi_seed['lr_avg_max_single_client_slots']:.1f} "
        f"(worst {multi_seed['lr_max_single_client_slots_worst']}) vs "
        f"RF={multi_seed['rf_avg_max_single_client_slots']:.1f} "
        f"(worst {multi_seed['rf_max_single_client_slots_worst']})"
    )
    print("\n=== SEED 42 CLEAN VS LEGACY ===")
    s_clean = seed42["clean"]["models"]
    s_leg = seed42["legacy"]["models"]
    print(
        f"  CLEAN : LR P@50={s_clean['L2 Logistic Regression']['p50']*100:.1f}% "
        f"95%CI [{s_clean['L2 Logistic Regression']['p50_bootstrap_95ci']['ci_low']*100:.1f}%, {s_clean['L2 Logistic Regression']['p50_bootstrap_95ci']['ci_high']*100:.1f}%] "
        f"| RF P@50={s_clean['Random Forest']['p50']*100:.1f}% "
        f"| DeLong AUC diff={seed42['clean']['delong_lr_vs_rf']['diff']:+.4f} p={seed42['clean']['delong_lr_vs_rf']['p_value']:.4f}"
    )
    print(
        f"  LEGACY: LR P@50={s_leg['L2 Logistic Regression']['p50']*100:.1f}% "
        f"| RF P@50={s_leg['Random Forest']['p50']*100:.1f}% "
        f"| DeLong AUC diff={seed42['legacy']['delong_lr_vs_rf']['diff']:+.4f} p={seed42['legacy']['delong_lr_vs_rf']['p_value']:.4f}"
    )
    print("\n=== PLAYBOOK POLICIES (SEED 42 HOLDOUT) ===")
    for k, pm in policies.items():
        print(
            f"  {k:<26} | P@50={pm['precision_at_50']*100:5.1f}% | med_impr={pm['median_impressions']:>6,} "
            f"| max_pos={pm['max_position']:4.1f} | actions={pm['action_counts']}"
        )


if __name__ == "__main__":
    main()
