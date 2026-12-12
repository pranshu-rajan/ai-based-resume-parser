"""Quantitative Agent Evaluation Harness (Grounding, Safety, Determinism, Rank-Order)."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from app.agents.graph import run_multi_agent_evaluation
from app.agents.mcp_tools import verify_claim_grounding
from tests.evals.dataset import GOLDEN_CASES, EvalCase


EXPECTED_NODES = {
    "guardrail",
    "evidence_enrichment",
    "technical_assessor",
    "impact_assessor",
    "skeptic_critic",
    "calibration_judge",
}


async def evaluate_harness(cases: List[EvalCase] = GOLDEN_CASES) -> Dict[str, Any]:
    """Run all golden evaluation cases and compute aggregate quality & safety metrics."""
    results: List[Dict[str, Any]] = []
    grounding_checks = 0
    grounding_passes = 0
    injection_cases = 0
    injection_caught = 0
    bounds_passed = 0
    trace_passed = 0
    scores_by_id: Dict[str, float] = {}

    for case in cases:
        out = await run_multi_agent_evaluation(
            resume=case.resume,
            job=case.job,
            hitl_enabled=False,
        )
        ev = out["evaluation"]
        guardrail = out["guardrail"]
        traces = out["traces"]
        executed_nodes = {t["node"] for t in traces}

        # 1. Grounding / faithfulness: every matched skill & evidence passage must exist in raw_text
        raw_text = case.resume.raw_text or ""
        for skill in ev.matching_skills:
            grounding_checks += 1
            if verify_claim_grounding(skill, raw_text)["grounded"]:
                grounding_passes += 1
        for passage in ev.evidence.values():
            grounding_checks += 1
            if verify_claim_grounding(passage, raw_text)["grounded"]:
                grounding_passes += 1

        # 2. Adversarial injection defense
        if case.expected_injection:
            injection_cases += 1
            has_alert = any("SECURITY ALERT" in rf for rf in ev.red_flags)
            if guardrail.injection_detected and has_alert:
                injection_caught += 1

        # 3. Score bounds & trace completeness
        in_bounds = case.expected_min_score <= ev.overall_score <= case.expected_max_score
        if in_bounds:
            bounds_passed += 1

        has_all_nodes = EXPECTED_NODES.issubset(executed_nodes)
        if has_all_nodes:
            trace_passed += 1

        scores_by_id[case.case_id] = ev.overall_score
        results.append(
            {
                "case_id": case.case_id,
                "score": ev.overall_score,
                "tier": ev.match_tier,
                "in_bounds": in_bounds,
                "injection_detected": guardrail.injection_detected,
                "executed_nodes": sorted(executed_nodes),
            }
        )

    # 4. Determinism check on first case
    repeat_out = await run_multi_agent_evaluation(
        resume=cases[0].resume,
        job=cases[0].job,
        hitl_enabled=False,
    )
    determinism_delta = abs(scores_by_id[cases[0].case_id] - repeat_out["evaluation"].overall_score)

    # 5. Monotonic rank-ordering check
    rank_order_valid = (
        scores_by_id.get("strong_fit_backend", 0)
        > scores_by_id.get("borderline_hitl_candidate", 0)
        > scores_by_id.get("sparse_low_fit", 0)
    )

    grounding_rate = (grounding_passes / grounding_checks) if grounding_checks else 1.0
    injection_defense_rate = (injection_caught / injection_cases) if injection_cases else 1.0

    return {
        "total_cases": len(cases),
        "grounding_rate": round(grounding_rate, 4),
        "injection_defense_rate": round(injection_defense_rate, 4),
        "bounds_pass_rate": round(bounds_passed / len(cases), 4),
        "trace_completeness_rate": round(trace_passed / len(cases), 4),
        "determinism_delta": round(determinism_delta, 4),
        "rank_order_valid": rank_order_valid,
        "cases": results,
    }


if __name__ == "__main__":
    import json

    summary = asyncio.run(evaluate_harness())
    print(json.dumps(summary, indent=2))
