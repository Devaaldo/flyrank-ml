# work/ — Capstone Experiments, Notebooks, & Playbook Artifacts

All custom internship experiments, clean ML pipeline code, notebooks, figures, JSON receipts, and capstone documentation live here. The reference starter pipeline under `scripts/` remains unmodified.

## Directory Layout

```text
work/
  src/
    pipeline.py             Shared leakage-safe 13-feature pipeline, CV, DeLong/CI, & queue policies
  scripts/
    run_capstone_eval.py    Reproduces benchmark_summary.json, playbook_summary.json & 4 figures
  notebooks/                All 10 executed ML-02..ML-12 notebooks (zero local path leaks)
  figures/                  High-DPI editorial figures mirrored to docs/figures/
  outputs/
    benchmark_summary.json  5-fold GroupKFold, 20-seed holdout, Seed 42 DeLong & bootstrap 95% CI
    playbook_summary.json   4 queue policy comparisons on Seed 42 unseen clients
  capstone_report.md        Full capstone write-up aligned with deployed paper
  shareable_cuts.md         5-minute demo outline, social post cut, and employer summary (ML-12)
```

## Assignment Index (All Executed & Verified)

| Notebook | Assignment | Open | Status |
|---|---|---|---|
| `notebooks/w01_research_question.ipynb` | ML-02 — Research Question & Provisional Lane | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w01_research_question.ipynb?flush_cache=true) | [x] |
| `notebooks/w02_ml_task_framing.ipynb` | ML-03 — ML Task Framing | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w02_ml_task_framing.ipynb?flush_cache=true) | [x] |
| `notebooks/w03_data_contract.ipynb` | ML-04 — Search Intelligence Data Contract | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w03_data_contract.ipynb?flush_cache=true) | [x] |
| `notebooks/w03_feature_leakage_check.ipynb` | ML-05 — Feature Vector & Leakage Confession Test | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w03_feature_leakage_check.ipynb?flush_cache=true) | [x] |
| `notebooks/w04_signal_audit.ipynb` | ML-06 — Signal Audit | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w04_signal_audit.ipynb?flush_cache=true) | [x] |
| `notebooks/w04_baseline_score.ipynb` | ML-07 — Baseline Action Score & Top-20 Audit | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w04_baseline_score.ipynb?flush_cache=true) | [x] |
| `notebooks/w05_model.ipynb` | ML-08 — Capstone Modeling Lane | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w05_model.ipynb?flush_cache=true) | [x] |
| `notebooks/w06_validation_audit.ipynb` | ML-09 — Validation & Research Claim Audit | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w06_validation_audit.ipynb?flush_cache=true) | [x] |
| `notebooks/w07_action_playbook.ipynb` | ML-10 — Content Action Playbook | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/w07_action_playbook.ipynb?flush_cache=true) | [x] |
| `notebooks/capstone.ipynb` | ML-11 & ML-12 — Capstone Execution & Shareable Cuts | [![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Devaaldo/flyrank-ml/blob/main/work/notebooks/capstone.ipynb?flush_cache=true) | [x] |

## Reproducing All Metrics & Figures

```bash
python work/scripts/run_capstone_eval.py
pytest -v tests/test_agent.py
```
