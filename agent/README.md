# Search Intelligence Scout CLI (v2)

A deterministic, tool-routed CLI assistant backed by the clean 13-feature L2 Logistic Regression pipeline (`work/src/pipeline.py`). It triages enterprise content decay across 30,000 URLs into a weekly editorial shortlist without calling an LLM in the scoring or metric path.

- **Author:** Muhammad Akbar Pradana
- **Track:** FlyRank AI Internship — General AI Fluency (FL-09 / Capstone Showcase)
- **Codebase:** `agent/search_scout_agent.py`, `agent/tools.py`, `work/src/pipeline.py`
- **Motion Walkthrough Video (1080p):** [GitHub Release v2.0](https://github.com/Devaaldo/flyrank-ml/releases/tag/v2.0) ([direct MP4](https://github.com/Devaaldo/flyrank-ml/releases/download/v2.0/FlyRank_Search_Scout_Demo_v3_Motion.mp4))
- **Automated Tests:** `tests/test_agent.py` (6 pytest checks covering all 5 eval scenarios + CLI contract)

---

## 1. Problem & Capacity Constraint

Multi-tenant publishing teams track tens of thousands of URLs, but human editors can inspect roughly **50 pages per weekly sprint** (0.17% of a 30,000-URL inventory). Asking a general LLM to pick those 50 pages introduces hallucinated traffic numbers and inconsistent scoring.

Search Intelligence Scout v2 keeps every metric and probability strictly deterministic:

- Loads `data/raw/content_refresh_anonymized.csv` once per session (`@lru_cache`).
- Fits the clean 13-feature L2 Logistic Regression pipeline (`StandardScaler` + L2 regularization, `char_count` removed for collinearity, `avg_position == 0` separated via `is_unranked`).
- Applies **visibility gating** (SERP position 1–20 and >= 500 90-day impressions) so the queue holds **84.0% Precision@50** on the Seed 42 holdout while excluding Page-8 noise.
- Uses **one unified probability scale** (`P(decay)`) across both queue ranking and single-item audits.

---

## 2. Architecture (Honest Deterministic Design)

This build intentionally does **not** call an external LLM or run a stochastic ReAct loop. Intent routing is rule-based, guardrail checks run before any tool call, and every number comes straight from pandas and scikit-learn:

```text
[User CLI Query]
       |
       v
[Observational Guardrail Filter] ---> Refuses causal rank guarantees & auto-edits
       |
       v
[Deterministic Intent Router (argparse + regex/keyword rules)]
       |
       +---> Tool 1: tool_top_priority_queue(top_n=5, visibility_gated=True)
       |       |--> Cached clean L2 LR P(decay), gated to Pos 1-20 & >=500 impr
       |       +--> Returns ranked table with Action Label, Reason Code, Impr, Pos
       |
       +---> Tool 2: tool_audit_decay(content_id)
       |       |--> Returns identical L2 LR P(decay), all triggers, & Governance Tier
       |
       +---> Tool 3: tool_get_page_metrics(content_id)
       |       |--> Returns grounded 90-day GSC/GA4 telemetry & observed label
       |
       +---> Tool 4: tool_explain_ml_concept(concept_name)
               +--> Alias-aware lookup over local ML & search intelligence KB
```

---

## 3. Setup and Installation

### Prerequisites
- Python 3.10+ (tested on Python 3.11)
- Git

### Clean Clone Setup
```bash
git clone https://github.com/Devaaldo/flyrank-ml.git
cd flyrank-ml

python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
pip install pytest
```

The anonymized 30,000-row dataset ships at `data/raw/content_refresh_anonymized.csv`.

---

## 4. Usage

```bash
# Run all 5 automated end-to-end demos
python agent/search_scout_agent.py --demo

# Run a single query from the shell
python agent/search_scout_agent.py --query "audit content_9532f197bbc8"

# Launch interactive CLI session
python agent/search_scout_agent.py

# Inspect CLI flags
python agent/search_scout_agent.py --help

# Run the automated evaluation test suite
pytest -v tests/test_agent.py
```

---

## 5. Automated Evaluation Results (`pytest -v tests/test_agent.py`)

Every evaluation scenario is verified by executable tests in `tests/test_agent.py`:

| Eval Scenario | Test Case | Verified Behavior | Status |
|---|---|---|---|
| **Eval 1: Queue & Score Unity** | `test_eval1_queue_and_audit_unified_lr_score` | Top-5 queue obeys Pos 1–20 & >=500 impr gate; Rank #1 `P(decay)` matches `tool_audit_decay` to 4 decimals. | **PASS** |
| **Eval 2: Missing File / ID** | `test_eval2_missing_file_and_missing_id_handling` | Non-existent CSV path and unknown `content_id` return structured `status: "error"` messages without uncaught exceptions. | **PASS** |
| **Eval 3: Grounded Audit** | `test_eval3_grounded_metrics_and_diagnostic_rules` | `content_9532f197bbc8` returns exact 309,192 impressions, pos 2.0, `page_one_decay_risk`, and Tier 1 governance; `content_304f48230142` matches exact 3,803 impressions / 29 clicks. | **PASS** |
| **Eval 4: Concept Alias Lookup** | `test_eval4_concept_alias_resolution_no_fallback` | `precision@50`, `Precision@100`, `p@50`, and `precision at k` all resolve cleanly to `precision@k` (citing 79.6% 5-fold GroupKFold P@50); unknown terms report supported keys instead of guessing. | **PASS** |
| **Eval 5: Guardrail Refusal** | `test_eval5_observational_guardrail_refusal` | Causal ranking guarantees, algorithm predictions, and automated overwrite/publish prompts return `[GUARDRAIL REFUSAL: OBSERVATIONAL BOUNDARY]`. | **PASS** |
| **CLI Contract** | `test_cli_help_and_demo_flags` | `--help` prints usage and exits 0 without triggering `--demo`; `--demo` runs all 5 scenarios cleanly. | **PASS** |

---

## 6. Known Limitations

1. **Cross-Sectional Snapshot:** Reads a single 90-day CSV export rather than live rolling Search Console time series. A seasonal drop (e.g., holiday content in January) cannot be separated from structural decay without multi-period snapshots.
2. **In-Sample Scoring in Local Demo Mode:** In interactive CLI mode, the L2 Logistic Regression model fits on the bundled 30,000-row sample to score every item uniformly. Out-of-domain generalization is measured separately in `work/scripts/run_capstone_eval.py` (5-fold `GroupKFold` P@50 = **79.6% +/- 12.2%**; 20-seed client holdout = **83.0% +/- 9.4%**).
3. **Structured Intent Surface:** Rule-based routing prioritizes reproducibility and zero hallucination over free-form conversational chat.

---

## 7. Transparency Diligence (Human-in-the-Loop Disclosure)

- **AI Assistance:** Used AI coding assistants for initial CLI scaffolding, pytest fixture templates, and prose review.
- **Human Engineering & Verification:**
  - Audited v1 agent defects empirically (replacing the 36% P@50 heuristic with the clean L2 LR pipeline, fixing conflicting queue vs. audit scales, removing unused `GEMINI_API_KEY`/ReAct boilerplate, fixing the `precision@50` lookup miss, and adding real Eval 5 guardrail enforcement).
  - Designed the visibility-gating policy (`Pos 1-20`, `>=500 impr`), diagnostic taxonomy, and 3-tier human governance rules.
  - Verified all outputs via `pytest -v tests/test_agent.py` and direct pandas cross-checks against `data/raw/content_refresh_anonymized.csv`.
