# Capstone Report: Prioritizing Content Refresh Under Real-World Search Volatility

- **Author:** Muhammad Akbar Pradana (ML Intern @ FlyRank AI)
- **Dataset:** `data/raw/content_refresh_anonymized.csv` (30,000 pages, 32 enterprise client domains, 54.21% observed decline base rate)
- **Deployed Paper:** https://devaaldo.github.io/flyrank-ml/
- **Interactive Showcase Deck:** https://devaaldo.github.io/flyrank-ml/deck.html
- **Verified Receipts:** `work/outputs/benchmark_summary.json`, `work/outputs/playbook_summary.json`

---

## 1. Executive Summary

Enterprise editorial teams monitor tens of thousands of URLs, but human reviewers can deeply audit roughly **50 articles per weekly sprint** (0.17% of a 30,000-URL catalog). Evaluating content decay models across 32 client domains under **5-fold `GroupKFold`** and **20-seed client-holdout splits** yields three concrete engineering findings:

1. **Feature hygiene materially moves cross-client precision:** Removing collinear `char_count` (`r = 0.9711` with `word_count`, which caused an artificial sign flip in linear weights) and explicitly separating 1,205 unranked pages (`avg_position == 0`, 4.02% of rows) via `is_unranked` + `avg_position_clean = 100.0` lifted 5-fold `GroupKFold` Precision@50 for L2 Logistic Regression from **77.6% to 79.6%**.
2. **L2 Logistic Regression leads multi-fold CV and avoids tree tail-risk collapse:** Under 5-fold `GroupKFold`, L2 Logistic Regression achieves **79.6% +/- 12.2% Precision@50** (`P@100 = 77.2%`, `ROC-AUC = 0.676`, `PR-AUC = 0.687`) vs Random Forest **75.6% +/- 11.1%**, Decision Tree **61.6%**, and the heuristic baseline **45.2%**. Across 20 random 80/20 client-holdout seeds, LR averages **83.0% +/- 9.4%** with a worst-case floor of **64%**, whereas Random Forest averages **81.7% +/- 12.1%** and drops to **48%** on its worst seed (below the 54.6% average base rate). On the Seed 42 holdout (`N = 6,163`, 7 unseen clients, base rate 51.1%), LR scores **86.0% P@50** (`95% CI [76.0%, 94.0%]`) vs RF **62.0%** (`95% CI [48.0%, 74.0%]`) with a statistically significant ROC-AUC gain (`DeLong diff = +0.0217, z = 3.95, p = 0.0001`).
3. **Visibility gating beats un-gated exposure weighting:** Multiplying `P(decay) * log(1 + impressions)` drops Seed 42 holdout Precision@50 from **86.0% to 74.0%** and pulls Page-8 outliers (`pos 76.4`). Filtering first to actively ranking pages (`Pos 1-20` and `>= 500` 90-day impressions) and ranking by pure L2 LR `P(decay)` preserves **84.0% Precision@50** (42/50 confirmed declining, median 3,484 impressions, max position 18.6).

---

## 2. Clean 13-Feature Specification & Coefficient Reality Check

Earlier drafts described decay risk as driven by "older, less-visible pages." Direct inspection of standardized clean L2 Logistic Regression weights (`work/figures/lr_coefficients.png`) proves the empirical pattern is more specific:

| Feature | Standardized Coef | Empirical Interpretation |
|---|---:|---|
| `log_impressions_90d` | `+0.880` | Higher visibility creates higher measurable downside exposure when clicks lag |
| `word_count` | `+0.202` | Positive and stable once collinear `char_count` is removed |
| `days_since_last_update` | `+0.129` | Longer time since last CMS edit modestly raises decay risk |
| `scroll_rate` | `+0.123` | Mild positive association conditional on traffic volume |
| `days_with_impressions` | `+0.050` | Near-neutral conditional on total impressions |
| `ctr` | `-0.048` | Weak negative effect once log clicks and log impressions are controlled |
| `engagement_rate` | `-0.059` | Slight protective effect |
| `log_sessions_90d` | `-0.140` | Stronger user sessions protect against decline |
| `days_with_sessions` | `-0.194` | Consistent daily session activity is protective |
| `content_age_days` | `-0.298` | Established evergreen pages decline *less* often than newer articles |
| `avg_position_clean` | `-0.404` | Higher numerical rank (worse visibility) has less traffic left to lose |
| `log_clicks_90d` | `-0.540` | Strong click capture offsets raw impression exposure |
| `is_unranked` | `-0.598` | Unranked pages (`avg_position == 0`) rarely register a 30d-over-30d drop |

---

## 3. Benchmark Results Summary

### 5-Fold Client-Grouped CV (All 32 Clients, 30,000 Pages, Base Rate 54.21%)

| Model (Equal Balanced Class Weights) | 5-Fold P@50 (Mean +/- SD) | Fold Scores | 5-Fold P@100 | ROC-AUC | PR-AUC |
|---|---:|---|---:|---:|---:|
| **L2 Logistic Regression (Clean 13)** | **79.6% +/- 12.2%** | `[80, 88, 58, 78, 94]` | **77.2%** | 0.676 | **0.687** |
| Random Forest (`balanced_subsample`) | 75.6% +/- 11.1% | `[84, 90, 76, 70, 58]` | 73.6% | **0.682** | 0.684 |
| Decision Tree (`max_depth=5`) | 61.6% +/- 14.1% | `[56, 66, 38, 68, 80]` | 61.4% | 0.647 | 0.638 |
| Heuristic Baseline (Rule-based) | 45.2% +/- 14.9% | `[28, 42, 32, 56, 68]` | 46.2% | 0.598 | 0.595 |

### Operational Queue Policy Trade-Offs (Seed 42 Holdout, N = 6,163, Base Rate 51.1%)

| Queue Policy | Holdout P@50 | Confirmed Declining | Median 90d Impr | Max SERP Pos |
|---|---:|---:|---:|---:|
| Pure Model `P(decay)` (All pages) | 86.0% | 43 / 50 | 2,844 | 17.8 |
| **Visibility-Gated `P(decay)` (Pos 1–20, >=500 impr) [Recommended]** | **84.0%** | **42 / 50** | **3,484** | **18.6** |
| Visibility-Gated Exposure-Weighted | 76.0% | 38 / 50 | 18,374 | 19.7 |
| Un-Gated Exposure-Weighted (`P * log Impr`) | 74.0% | 37 / 50 | 23,502 | 76.4 |

---

## 4. Limitations, Governance & Methodological Audit Note

- **Observational boundary:** All results describe historical associations inside a single 90-day cross-sectional snapshot. Updating a page is not causally proven to recover rankings.
- **Temporal co-occurrence:** The 30d-over-30d label window (`trend_direction`) sits inside the 90-day aggregate window; production warehouse deployment requires strict point-in-time separation (`T_features <= T_0 < T_label`).
- **Seasonality:** One 90-day window cannot distinguish seasonal declines (e.g., holiday guides in January) from structural decay.
- **Human governance:** Tier 1 (`Pos 1-5`) requires SEO Director + Senior Editor sign-off; Tier 2 (`Pos 6-20`) requires Senior Content Specialist review. Automated LLM live overwrites and automated 301 redirects/deletions are strictly forbidden.
- **v1 -> v2 audit note:** Initial internship artifacts (v1) relied on an unsorted `unique()` Seed 42 client holdout (`N = 3,419`, LR 76% vs RF 46% where RF concentrated 48/50 slots into one low-base-rate client), included collinear `char_count`, and filled `avg_position == 0` with `0.0`. Upgrading to standard `GroupKFold(5)`, 20-seed `GroupShuffleSplit`, and the clean 13-feature pipeline makes every figure order-independent and statistically verified.
