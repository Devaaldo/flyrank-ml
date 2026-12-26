# Live Terminal Demo Script (v2 — 3.5 Minutes, No Slides)

**Target artifact:** `agent/search_scout_agent.py` + `tests/test_agent.py`  
**Audience:** Engineering hiring managers, ML leads, and FlyRank reviewers  
**Format:** Clean 1080p terminal walkthrough + live charts (`work/figures/`), zero slides

---

## 0:00 – 0:35 | 1. The Operational Bottleneck
**Terminal commands:**
```bash
ls agent/
wc -l data/raw/content_refresh_anonymized.csv
```
**Key points:**
- Enterprise SEO teams track 30,000+ URLs across 32 client domains, but human editors can review only ~50 pages per weekly sprint (0.17% of inventory).
- The core question is ranking precision under strict capacity: which 50 pages deserve human inspection first before Page-1 traffic erodes.

## 0:35 – 1:50 | 2. Live End-to-End CLI Run (`--demo`)
**Terminal command:**
```bash
python agent/search_scout_agent.py --demo
```
**Walkthrough:**
- **Demo 1 (Top-5 Queue):** Visibility-gated (`Pos 1-20`, `>=500 impr`) and ranked by the clean 13-feature L2 Logistic Regression pipeline (`79.6%` 5-fold GroupKFold P@50; `84.0%` on Seed 42 holdout).
- **Demo 2 (Single-Item Audit):** Auditing Rank #1 (`content_c8e9d6ab9013`, 208,678 impressions, 0 clicks, pos 9.7) returns the exact same `P(decay) = 0.9213` as the queue, plus `page_one_decay_risk` and Tier 2 governance.
- **Demo 3 (Raw Metrics):** Grounded 90-day GSC/GA4 telemetry directly from the CSV (`content_304f48230142`: 3,803 impressions, 29 clicks, pos 10.6).
- **Demo 4 (Concept Alias Lookup):** `Explain precision@50 concept` resolves cleanly to `PRECISION@K` with verified CV numbers — no generic fallback.
- **Demo 5 (Observational Guardrail):** Asking whether a refresh guarantees a #1 Google ranking triggers `[GUARDRAIL REFUSAL: OBSERVATIONAL BOUNDARY]`.

## 1:50 – 2:35 | 3. Defensible Design Decision & Automated Evals
**Terminal command:**
```bash
pytest -v tests/test_agent.py
```
**Key point to defend in any code review:**
- Strict deterministic grounding over LLM wrapping: no language model touches the numeric or routing path. Every probability comes from the L2 LR pipeline (`work/src/pipeline.py`), cached once per session, and verified by 6 executable pytest checks (`6 passed`).
- Show how refactoring v1 -> v2 eliminated a 36% P@50 heuristic, unified queue and audit scoring, and fixed collinearity (`char_count`) and unranked zero-position (`avg_position == 0`) bugs.

## 2:35 – 3:15 | 4. Honest Limitation & Governance Boundary
**Visuals shown:** `work/figures/model_benchmark_cv.png` & `work/figures/queue_policy_tradeoff.png`
**Key point:**
- The dataset is a single cross-sectional 90-day snapshot. It cannot separate annual seasonality (e.g., holiday guides dropping in January) from structural content decay.
- Therefore the output is strictly a decision-support triage queue for human editors under a 3-tier sign-off protocol — never an automated overwrite or redirect pipeline.

## 3:15 – 3:35 | 5. Reproducibility Wrap-Up
- Public repository: `https://github.com/Devaaldo/flyrank-ml`
- Live research paper: `https://devaaldo.github.io/flyrank-ml/`
- Interactive deck: `https://devaaldo.github.io/flyrank-ml/deck.html`
- Recorded 1080p motion walkthrough (v2.0): `https://github.com/Devaaldo/flyrank-ml/releases/tag/v2.0` (`FlyRank_Search_Scout_Demo_v3_Motion.mp4`)
- Clone, install `requirements.txt`, run `--demo` and `pytest`, and verify every figure locally.
