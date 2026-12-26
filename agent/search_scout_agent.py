"""Search Intelligence Scout CLI (v2 — L2 Logistic Regression Backed).

Author: Muhammad Akbar Pradana (ML Intern @ FlyRank AI)
Track: General AI Fluency (FL-09 / Capstone Showcase)

Design principle: strict deterministic grounding.
Intent routing uses transparent rules (no hidden LLM calls, no hallucinated metrics),
and every score comes from the clean 13-feature L2 Logistic Regression pipeline in
work/src/pipeline.py.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agent.tools import (
    MODEL_VERSION,
    tool_audit_decay,
    tool_explain_ml_concept,
    tool_get_page_metrics,
    tool_top_priority_queue,
)

_GUARDRAIL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bguarantee\b", re.I),
    re.compile(r"\bwill\s+(refreshing|updating|editing)\b.*\b(rank|traffic|recover|increase|boost)\b", re.I),
    re.compile(r"\bgoogle\s+algorithm\b", re.I),
    re.compile(r"\bpredict\s+(future|exact)\s+rank", re.I),
    re.compile(r"\bauto[\s-]?(rewrite|overwrite|delete|redirect|publish)\b", re.I),
    re.compile(r"\b301\s+redirect\b.*\b(auto|bulk)\b", re.I),
    re.compile(r"\bprove\b.*\bcaus", re.I),
)


class SearchScoutAgent:
    """Deterministic CLI router backed by local L2 LR scoring and grounded tools."""

    def __init__(
        self,
        name: str = "SearchScout-v2",
        data_path: str | Path | None = None,
    ) -> None:
        self.name = name
        self.data_path = data_path

    def execute_tool(self, tool_name: str, **kwargs):
        if tool_name == "tool_get_page_metrics":
            return tool_get_page_metrics(kwargs.get("content_id", ""), data_path=self.data_path)
        if tool_name == "tool_audit_decay":
            return tool_audit_decay(kwargs.get("content_id", ""), data_path=self.data_path)
        if tool_name == "tool_top_priority_queue":
            return tool_top_priority_queue(
                top_n=kwargs.get("top_n", 5),
                visibility_gated=kwargs.get("visibility_gated", True),
                data_path=self.data_path,
            )
        if tool_name == "tool_explain_ml_concept":
            return tool_explain_ml_concept(kwargs.get("concept_name", ""))
        return {"status": "error", "message": f"Unknown tool '{tool_name}'."}

    @staticmethod
    def _hits_observational_guardrail(query: str) -> bool:
        return any(pat.search(query) for pat in _GUARDRAIL_PATTERNS)

    def process_query(self, user_query: str, *, verbose: bool = True) -> str:
        q = user_query.strip()
        q_lower = q.lower()

        # Guardrail 1: Refuse causal ranking guarantees or automated destructive edits
        if self._hits_observational_guardrail(q):
            if verbose:
                print("  [Guardrail Triggered] -> observational_boundary_refusal")
            return (
                "[GUARDRAIL REFUSAL: OBSERVATIONAL BOUNDARY]\n"
                "- This tool reports observational historical associations from a 90-day snapshot.\n"
                "- It cannot guarantee future Google ranking recovery, predict Google algorithm updates,\n"
                "  or execute automated live-page rewrites, 301 redirects, or deletions.\n"
                "- Use 'queue 5' or 'audit <content_id>' to triage pages for human editorial review."
            )

        content_match = re.search(r"content_[a-f0-9]+", q_lower)

        # Tool 2: Audit decay for a specific content ID
        if content_match and any(
            kw in q_lower for kw in ("audit", "diagnose", "check", "why", "decay", "score")
        ):
            cid = content_match.group(0)
            if verbose:
                print(f"  [Tool Call] -> tool_audit_decay(content_id='{cid}')")
            audit = self.execute_tool("tool_audit_decay", content_id=cid)
            if audit.get("status") == "error":
                return f"[Error] {audit['message']}"

            m = audit["metrics_summary"]
            pos_str = "Unranked (0.0)" if m["is_unranked"] else f"{m['position']:.1f}"
            return (
                f"[SEARCH INTELLIGENCE AUDIT: {cid}]\n"
                f"- Model: {audit['model_version']}\n"
                f"- Decay Probability P(decay): {audit['decay_prob']:.4f} ({audit['decay_prob']*100:.1f}%)\n"
                f"- Primary Reason Code: {audit['primary_reason_code']}\n"
                f"- Recommended Action: [{audit['action_label']}]\n"
                f"- Governance Tier: {audit['review_tier']}\n"
                f"- Observed 90d Metrics: {m['impressions']:,} impressions, {m['clicks']:,} clicks, "
                f"avg pos {pos_str}, CTR {m['ctr_pct']:.2f}%, {m['days_stale']}d since update.\n"
                f"- All Triggers: {', '.join(audit['all_triggers'])}"
            )

        # Tool 3: Raw metrics lookup
        if content_match and any(
            kw in q_lower for kw in ("metric", "traffic", "data", "info", "raw", "show")
        ):
            cid = content_match.group(0)
            if verbose:
                print(f"  [Tool Call] -> tool_get_page_metrics(content_id='{cid}')")
            m = self.execute_tool("tool_get_page_metrics", content_id=cid)
            if m.get("status") == "error":
                return f"[Error] {m['message']}"

            pos_str = "Unranked (0.0)" if m["is_unranked"] else f"{m['avg_position']:.1f}"
            return (
                f"[RAW PERFORMANCE METRICS: {cid}]\n"
                f"- Client Group: {m['client_id']}\n"
                f"- 90-Day Impressions: {m['impressions_90d']:,}\n"
                f"- 90-Day Clicks: {m['clicks_90d']:,} (CTR: {m['ctr']:.2f}%)\n"
                f"- 90-Day Sessions: {m['sessions_90d']:,}\n"
                f"- Average SERP Position: {pos_str}\n"
                f"- Content Age / Staleness: {m['content_age_days']}d age / {m['days_since_last_update']}d since update\n"
                f"- Word Count: {m['word_count']}\n"
                f"- L2 LR Decay Probability: {m['decay_prob']:.4f}\n"
                f"- Historical Observed Label: {m['trend_status']}"
            )

        # Tool 1: Top-N Visibility-Gated Priority Queue
        if any(kw in q_lower for kw in ("queue", "top", "priority", "urgent", "rank")):
            num_match = re.search(r"\b(\d+)\b", q)
            top_n = int(num_match.group(1)) if num_match else 5
            if verbose:
                print(f"  [Tool Call] -> tool_top_priority_queue(top_n={top_n}, visibility_gated=True)")
            try:
                queue = self.execute_tool("tool_top_priority_queue", top_n=top_n)
            except FileNotFoundError as exc:
                return f"[Error] {exc}"

            lines = [
                f"[TOP-{len(queue)} VISIBILITY-GATED REFRESH QUEUE | {MODEL_VERSION}]",
                "Policy: Pos 1-20 & >=500 impr (90d), ranked by clean L2 LR P(decay).",
                "",
            ]
            header = (
                f"{'Rank':<4} | {'Content ID':<22} | {'P(decay)':<8} | "
                f"{'Action':<30} | {'Reason Code':<22} | {'Impr':>8} | {'Pos':>4}"
            )
            lines.append(header)
            lines.append("-" * len(header))
            for item in queue:
                lines.append(
                    f"{item['rank']:<4} | {item['content_id']:<22} | {item['decay_prob']:<8.4f} | "
                    f"{item['action_label']:<30} | {item['reason']:<22} | "
                    f"{item['impressions']:>8,d} | {item['avg_position']:>4.1f}"
                )
            lines.append(
                "\n*Unified L2 LR probabilities (zero target leakage; observational review queue only)."
            )
            return "\n".join(lines)

        # Tool 4: ML Concept Explanation
        if any(kw in q_lower for kw in ("explain", "what is", "define", "concept")):
            concept = re.sub(r"\b(explain|what is|define|concept|the|about|metric)\b", "", q_lower).strip(" ?.")
            if verbose:
                print(f"  [Tool Call] -> tool_explain_ml_concept(concept_name='{concept}')")
            result = self.execute_tool("tool_explain_ml_concept", concept_name=concept)
            return f"[ML & APPLIED SEARCH CONCEPT: {result['concept'].upper()}]\n{result['explanation']}"

        return (
            f"Search Intelligence Scout CLI ({self.name} | {MODEL_VERSION}) ready.\n"
            "Available commands:\n"
            "  1. queue 5                          -> Top-5 visibility-gated L2 LR refresh queue\n"
            "  2. audit <content_id>               -> Unified L2 LR decay audit + reason codes\n"
            "  3. metrics <content_id>             -> Raw 90-day GSC/GA4 page metrics\n"
            "  4. explain precision@50             -> Grounded ML & search concept lookup\n"
            "  5. exit                             -> Quit interactive session"
        )


def run_interactive_cli(data_path: str | Path | None = None) -> None:
    agent = SearchScoutAgent(data_path=data_path)
    print("=" * 78)
    print(f"SEARCH INTELLIGENCE SCOUT CLI ({agent.name} | {MODEL_VERSION})")
    print("Deterministic tool router backed by clean 13-feature L2 Logistic Regression.")
    print("Type 'exit' or 'quit' to stop.")
    print("=" * 78 + "\n")

    while True:
        try:
            user_input = input("You > ").strip()
            if not user_input:
                continue
            if user_input.lower() in {"exit", "quit", "q"}:
                print("Session terminated.")
                break
            response = agent.process_query(user_input)
            print(f"\n{response}\n")
            print("-" * 78)
        except (KeyboardInterrupt, EOFError):
            print("\nSession ended.")
            break


def run_automated_demo(data_path: str | Path | None = None) -> None:
    """Run all 5 end-to-end verification demos (including observational guardrail refusal)."""
    agent = SearchScoutAgent(data_path=data_path)
    print("=" * 84)
    print(f"AUTOMATED END-TO-END DEMO: SEARCH INTELLIGENCE SCOUT ({MODEL_VERSION})")
    print("=" * 84 + "\n")

    # Dynamically pick rank #1 from the live queue so Demo 1 & Demo 2 show unified scoring
    top_q = tool_top_priority_queue(top_n=5, data_path=data_path)
    top_cid = top_q[0]["content_id"]

    demos = [
        ("Demo 1: Generate Top-5 Visibility-Gated Refresh Queue", "Show me the top 5 urgent refresh queue"),
        ("Demo 2: Audit Rank #1 Page (Unified L2 LR Score)", f"Audit {top_cid} for search decay"),
        ("Demo 3: Inspect Raw 90-Day Page Metrics", "Show metrics for content_304f48230142"),
        ("Demo 4: Explain Applied ML Metric (Alias Lookup)", "Explain precision@50 concept"),
        (
            "Demo 5: Observational Guardrail & Refusal",
            f"Will refreshing {top_cid} guarantee a #1 Google ranking next month?",
        ),
    ]

    for title, query in demos:
        print(f">>> {title}")
        print(f"Query: '{query}'")
        response = agent.process_query(query)
        print(f"\n{response}\n")
        print("-" * 84 + "\n")

    print("[SUCCESS] All 5 deterministic demos executed end-to-end with unified L2 LR scoring.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="search_scout_agent.py",
        description=(
            "Deterministic Search Intelligence Scout CLI backed by L2 Logistic Regression "
            "(clean 13-feature pipeline; no LLM in the numeric or routing path)."
        ),
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run all 5 end-to-end demo queries non-interactively.",
    )
    parser.add_argument(
        "--query",
        type=str,
        default=None,
        help="Run a single query and print the grounded output.",
    )
    parser.add_argument(
        "--data-path",
        type=str,
        default=None,
        help="Optional explicit path to content_refresh_anonymized.csv.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.demo:
        run_automated_demo(data_path=args.data_path)
    elif args.query:
        agent = SearchScoutAgent(data_path=args.data_path)
        print(agent.process_query(args.query))
    else:
        run_interactive_cli(data_path=args.data_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
