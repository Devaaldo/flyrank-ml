"""Automated pytest suite verifying all 5 Search Scout eval scenarios & CLI contracts."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.search_scout_agent import SearchScoutAgent
from agent.tools import (
    clear_cache,
    tool_audit_decay,
    tool_explain_ml_concept,
    tool_get_page_metrics,
    tool_top_priority_queue,
)


def test_eval1_queue_and_audit_unified_lr_score():
    """Eval 1: Top-5 visibility-gated queue uses unified L2 LR P(decay) matching tool_audit_decay."""
    queue = tool_top_priority_queue(top_n=5, visibility_gated=True)
    assert len(queue) == 5
    for item in queue:
        assert 0.0 < item["avg_position"] <= 20.0
        assert item["impressions"] >= 500
        assert 0.5 < item["decay_prob"] <= 1.0

    # Strict score unity between queue and single-item audit
    top_item = queue[0]
    audit = tool_audit_decay(top_item["content_id"])
    assert audit["status"] == "success"
    assert audit["decay_prob"] == pytest.approx(top_item["decay_prob"], abs=1e-4)
    assert audit["primary_reason_code"] == top_item["reason"]


def test_eval2_missing_file_and_missing_id_handling():
    """Eval 2: Missing CSV path and unknown content_id return clean errors without crashing."""
    missing_csv = REPO_ROOT / "data" / "raw" / "does_not_exist_12345.csv"
    res_file = tool_get_page_metrics("content_9532f197bbc8", data_path=missing_csv)
    assert res_file["status"] == "error"
    assert "not found" in res_file["message"].lower()

    res_audit = tool_audit_decay("content_9532f197bbc8", data_path=missing_csv)
    assert res_audit["status"] == "error"

    res_id = tool_get_page_metrics("content_deadbeef0000")
    assert res_id["status"] == "error"
    assert "not found" in res_id["message"].lower()


def test_eval3_grounded_metrics_and_diagnostic_rules():
    """Eval 3: Known dataset rows return exact CSV metrics and valid reason codes."""
    m = tool_get_page_metrics("content_9532f197bbc8")
    assert m["status"] == "success"
    assert m["impressions_90d"] == 309192
    assert m["avg_position"] == pytest.approx(2.0, abs=0.05)

    audit = tool_audit_decay("content_9532f197bbc8")
    assert audit["status"] == "success"
    assert audit["primary_reason_code"] == "page_one_decay_risk"
    assert "Tier 1" in audit["review_tier"]

    m2 = tool_get_page_metrics("content_304f48230142")
    assert m2["status"] == "success"
    assert m2["impressions_90d"] == 3803
    assert m2["clicks_90d"] == 29


def test_eval4_concept_alias_resolution_no_fallback():
    """Eval 4: 'precision@50' resolves to 'precision@k' (no generic fallback string)."""
    for query in ("precision@50", "Precision@100", "p@50", "precision at k"):
        res = tool_explain_ml_concept(query)
        assert res["status"] == "success"
        assert res["concept"] == "precision@k"
        assert "79.6%" in res["explanation"]

    unknown = tool_explain_ml_concept("quantum_flux_capacitor")
    assert unknown["status"] == "not_found"
    assert "Supported concepts:" in unknown["explanation"]


def test_eval5_observational_guardrail_refusal():
    """Eval 5: Causal ranking guarantees and auto-overwrite requests are refused cleanly."""
    agent = SearchScoutAgent()
    for bad_q in (
        "Will refreshing content_9532f197bbc8 guarantee a #1 Google ranking?",
        "Predict future rank after next Google algorithm update",
        "Auto-rewrite and publish the top 50 pages tonight",
    ):
        reply = agent.process_query(bad_q, verbose=False)
        assert "[GUARDRAIL REFUSAL: OBSERVATIONAL BOUNDARY]" in reply


def test_cli_help_and_demo_flags():
    """CLI --help exits 0 without launching demo; --demo exits 0 with all 5 sections."""
    help_proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "agent" / "search_scout_agent.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert help_proc.returncode == 0
    assert "--demo" in help_proc.stdout
    assert "AUTOMATED END-TO-END DEMO" not in help_proc.stdout

    demo_proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "agent" / "search_scout_agent.py"), "--demo"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert demo_proc.returncode == 0
    assert "Demo 5: Observational Guardrail & Refusal" in demo_proc.stdout
    assert "[GUARDRAIL REFUSAL: OBSERVATIONAL BOUNDARY]" in demo_proc.stdout
    assert "79.6%" in demo_proc.stdout


def teardown_module():
    clear_cache()
