# FlyRank Content Refresh Prioritization & Search Intelligence Scout

End-to-end machine learning ranking pipeline, editorial action playbook, interactive research paper/deck, and deterministic triage CLI built during the **FlyRank AI Machine Learning Internship** (Muhammad Akbar Pradana).

- **Deployed Research Paper (ML-11):** https://devaaldo.github.io/flyrank-ml/
- **Interactive 5-Slide Showcase Deck (ML-12):** https://devaaldo.github.io/flyrank-ml/deck.html
- **Motion Walkthrough Video (v2.0 Release, 1080p):** [Release v2.0](https://github.com/Devaaldo/flyrank-ml/releases/tag/v2.0) ([direct MP4](https://github.com/Devaaldo/flyrank-ml/releases/download/v2.0/FlyRank_Search_Scout_Demo_v3_Motion.mp4))
- **Deterministic Triage CLI (FL-09):** [`agent/README.md`](agent/README.md) (`pytest`: 6/6 passing)
- **Full Capstone Notebook:** [`work/notebooks/capstone.ipynb`](work/notebooks/capstone.ipynb)
- **Dataset Attribution:** Anonymized 30,000-row Search Console + GA4 research slice provided by [FlyRank AI](https://flyrank.ai)

---

## Why This Project Exists

Multi-tenant SEO teams manage tens of thousands of published URLs, yet human editors can audit roughly **50 articles per weekly sprint** (0.17% of a 30,000-page catalog). Global classification metrics hide what matters operationally: how many of the **top 50 flagged pages on unseen client domains** are genuinely declining, and whether each pick comes with an actionable diagnostic reason.

---

## Verified Benchmark Results (`work/outputs/benchmark_summary.json`)

All models use equal class balancing (`class_weight="balanced"` / `"balanced_subsample"`) on the **clean 13-feature set** (collinear `char_count` removed, `r = 0.9711` with `word_count`; 1,205 unranked `avg_position == 0` rows explicitly flagged via `is_unranked` and `avg_position_clean = 100.0`). Zero target or sub-window fields enter `X`.

### 1. Five-Fold Client-Grouped CV (All 32 Clients, 30,000 Pages, Base Rate 54.2%)

| Model | 5-Fold P@50 (Mean +/- SD) | Per-Fold P@50 (%) | 5-Fold P@100 | ROC-AUC | PR-AUC |
|---|---:|---|---:|---:|---:|
| **L2 Logistic Regression (Clean 13)** | **79.6% +/- 12.2%** | `80, 88, 58, 78, 94` | **77.2%** | 0.676 | **0.687** |
| Random Forest (`balanced_subsample`) | 75.6% +/- 11.1% | `84, 90, 76, 70, 58` | 73.6% | **0.682** | 0.684 |
| Decision Tree (`max_depth=5`) | 61.6% +/- 14.1% | `56, 66, 38, 68, 80` | 61.4% | 0.647 | 0.638 |
| Heuristic Baseline (Rule-based) | 45.2% +/- 14.9% | `28, 42, 32, 56, 68` | 46.2% | 0.598 | 0.595 |

### 2. Stability & Statistical Verification

- **20-Seed Client Holdout (`GroupShuffleSplit`, seeds `0..19`):** L2 LR averages **83.0% +/- 9.4% P@50** with a worst-case floor of **64%**, compared to Random Forest at **81.7% +/- 12.1%** with a worst-case collapse to **48%** (below the 54.6% average holdout base rate).
- **Seed 42 Holdout (`N = 6,163`, 7 unseen clients, base rate 51.1%):** L2 LR scores **86.0% P@50** (`95% CI [76.0%, 94.0%]`, `ROC-AUC = 0.636`) vs Random Forest **62.0%** (`95% CI [48.0%, 74.0%]`, `ROC-AUC = 0.615`), with a statistically significant ROC-AUC difference (`DeLong diff = +0.0217, z = 3.95, p = 0.0001`).
- **Queue Policy Trade-Off:** Un-gated exposure multiplication (`P(decay) * log(1 + impressions)`) drops Seed 42 P@50 to **74.0%** and pulls Page-8 pages (`pos 76.4`). **Visibility gating** (`Pos 1-20` and `>= 500` 90-day impressions, ranked by pure `P(decay)`) retains **84.0% P@50** (42/50 declining, median 3,484 impressions, max position 18.6).

---

## Editorial Figures

| Model Generalization & 20-Seed Floor | Clean L2 LR Coefficients |
|---|---|
| ![5-Fold GroupKFold and 20-Seed Holdout](docs/figures/model_benchmark_cv.png) | ![Clean L2 LR Coefficients](docs/figures/lr_coefficients.png) |

| Queue Policy Trade-Off & Visibility-Gated Top-50 | Editorial Action Mix |
|---|---|
| ![Queue Policy Trade-Off](docs/figures/queue_policy_tradeoff.png) | ![Editorial Action Mix](docs/figures/action_mix.png) |

---

## Repository Structure

```text
flyrank-ml/
├── agent/                  Deterministic LR-backed Search Scout CLI (v2) + README + demo script
├── tests/                  Pytest suite verifying all 5 eval scenarios & CLI contract (6 tests)
├── work/
│   ├── src/pipeline.py     Shared leakage-safe feature, CV, DeLong/CI, and playbook module
│   ├── scripts/            run_capstone_eval.py (regenerates JSON receipts & 4 PNG figures)
│   ├── notebooks/          All 10 executed ML-02..ML-12 notebooks (zero local path leaks)
│   ├── outputs/            benchmark_summary.json & playbook_summary.json
│   ├── figures/            High-DPI PNG figures mirrored into docs/figures/
│   └── capstone_report.md  Full technical write-up + shareable_cuts.md
├── docs/
│   ├── index.html          Deployed Research Paper (ML-11) on GitHub Pages
│   ├── deck.html           Interactive 5-Slide Showcase Deck (ML-12) on GitHub Pages
│   └── figures/            Figures served by GitHub Pages
├── scripts/                Pristine FlyRank reference starter pipeline (run_all.py)
├── data/raw/               Anonymized 30,000-row sample CSV (content_refresh_anonymized.csv)
└── submission/             paper_url.txt pointing to deployed GitHub Pages paper
```

---

## Quickstart & Verification

```bash
git clone https://github.com/Devaaldo/flyrank-ml.git
cd flyrank-ml

python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest

# 1. Run the pristine starter reference pipeline (CI smoke test)
python scripts/run_all.py

# 2. Reproduce full 5-fold GroupKFold, 20-seed holdout, DeLong CI & 4 figures
python work/scripts/run_capstone_eval.py

# 3. Run the deterministic LR-backed Search Scout CLI demo
python agent/search_scout_agent.py --demo

# 4. Run automated evaluation tests
pytest -v tests/test_agent.py
```

---

## Observational Boundary

All findings in this repository reflect historical associations within a single 90-day Search Console and GA4 snapshot. The pipeline prioritizes candidate URLs for human editorial review under a 3-tier sign-off protocol; it makes no causal guarantee of ranking recovery and strictly prohibits unsupervised automated rewrites or redirects.

---

## Data Credit

Built on the anonymized research slice provided by [FlyRank AI](https://flyrank.ai) for the FlyRank Machine Learning Internship.
