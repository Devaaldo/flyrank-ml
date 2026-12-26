# ML-12 Shareable Cuts — FlyRank Content Refresh Capstone

All numbers below are grounded in `work/outputs/benchmark_summary.json` and `work/outputs/playbook_summary.json`.

---

## 1. Five-Minute Technical Demo Outline

- **0:00 – 0:50 | The Editorial Bottleneck:** Enterprise publishing teams manage 30,000+ URLs across 32 client domains, yet human editors can audit roughly 50 articles per weekly sprint (0.17% of inventory). The goal is ranking precision at `K = 50` on unseen client domains.
- **0:50 – 2:00 | Why Single Random Splits Mislead:** A naive random row split puts pages from the same client into both train and test, pushing Random Forest above 90% Precision@50 by memorizing tenant traffic scale. Under 20-seed client-grouped holdouts, Random Forest drops as low as **48% P@50** (below the 54.6% average base rate), while L2 Logistic Regression never drops below **64%**.
- **2:00 – 3:10 | Clean 13-Feature L2 Logistic Regression:** Dropping collinear `char_count` (`r = 0.971` with `word_count`) and separating 1,205 unranked zero-position rows (`is_unranked` + `avg_position_clean = 100`) lifts 5-fold `GroupKFold` Precision@50 to **79.6% +/- 12.2%** (vs 75.6% RF, 61.6% DT, and 45.2% heuristic baseline). On the Seed 42 holdout (`N = 6,163`), LR hits **86.0% P@50** vs RF **62.0%** (`DeLong AUC diff = +0.0217, p = 0.0001`).
- **3:10 – 4:15 | Visibility-Gated Playbook:** Un-gated exposure weighting (`P * log(impressions)`) lowers Seed 42 P@50 from 86% to 74% and drags in Page-8 outliers (`pos 76.4`). Visibility gating (`Pos 1-20` & `>=500 impr`, ranked by pure `P(decay)`) keeps **84.0% P@50** with zero Page-8 noise.
- **4:15 – 5:00 | Governance & Deterministic CLI:** Walk through the 3-tier human sign-off rules, the No-Go automation list, and `python agent/search_scout_agent.py --demo` + `pytest -v tests/test_agent.py` (6/6 passing).

---

## 2. Social-Post Cut (LinkedIn / Technical Community)

When 30,000 URLs compete for 50 weekly editorial review slots, the failure mode is rarely global ROC-AUC — it is single-client concentration and split leakage.

During my Machine Learning internship at FlyRank AI, I built and audited a multi-tenant content decay ranking pipeline across 32 client domains. Under a naive random split, Random Forest looked unbeatable (>90% Precision@50). Switching to strict client-grouped evaluation (`5-fold GroupKFold` and 20-seed `GroupShuffleSplit`) exposed a much harder reality: Random Forest had a worst-case holdout floor of 48% (below the 54.6% base rate), whereas a cleaned 13-feature L2 Logistic Regression model averaged 79.6% 5-fold P@50 (83.0% across 20 seeds, floor 64%) and beat Random Forest by +24 percentage points on the Seed 42 holdout (86% vs 62%, DeLong p = 0.0001).

Two unglamorous data fixes mattered most: dropping collinear `char_count` (r = 0.971 with `word_count`) and explicitly flagging 1,205 unranked `avg_position = 0` pages. And on the operational side, replacing un-gated exposure multiplication with visibility gating (`Pos 1-20`, `>=500 impr`) eliminated Page-8 outliers while holding 84% holdout Precision@50.

Full paper, interactive deck, reproducible notebooks, and pytest-verified CLI:
- Paper: https://devaaldo.github.io/flyrank-ml/
- Deck: https://devaaldo.github.io/flyrank-ml/deck.html
- Code: https://github.com/Devaaldo/flyrank-ml

---

## 3. Employer-Facing Three-Sentence Summary

1. **What I Built:** Engineered an end-to-end content decay ranking pipeline, editorial playbook, and deterministic CLI triage tool across 30,000 multi-tenant Search Console and GA4 pages (32 enterprise domains) constrained to 50 weekly editorial slots.
2. **What the Evidence Showed:** Replaced fragile single-seed checks with 5-fold `GroupKFold`, 20-seed client-holdout tests, and DeLong/bootstrap verification, showing that a cleaned 13-feature L2 Logistic Regression pipeline leads at **79.6% 5-fold P@50** (20-seed floor **64%** vs Random Forest's **48%** collapse; Seed 42 **86% vs 62%**, `DeLong p = 0.0001`).
3. **Operational Delivery:** Designed a visibility-gated Top-50 queue (**84.0% holdout P@50**, max position 18.6, 3-tier human governance), shipped a pytest-verified deterministic CLI (`6/6` tests passing), and published reproducible notebooks, interactive web paper, and slide deck on GitHub Pages.
