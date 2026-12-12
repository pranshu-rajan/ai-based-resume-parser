"""LangGraph Generator-Critic-Verifier workflow for ethical, grounded ATS resume optimization."""
from __future__ import annotations

import operator
import re
import time
from typing import Annotated, Any, Dict, List, Literal, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from pydantic_ai import Agent

from app.agents.mcp_tools import extract_skill_evidence, verify_claim_grounding
from app.agents.pydantic_agents import _build_groq_model
from app.core.logger import logger
from app.models.schemas import (
    ATSOptimizationReport,
    JobDescription,
    ParsedResume,
    STARImprovement,
)


class ATSRewriteProposal(BaseModel):
    tailored_summary: str = ""
    star_improvements: List[STARImprovement] = Field(default_factory=list)
    actionable_fixes: List[str] = Field(default_factory=list)


class ATSGraphState(TypedDict, total=False):
    resume: ParsedResume
    job: JobDescription
    api_key: Optional[str]
    model: Optional[str]
    iteration: int
    max_iterations: int
    found_keywords: List[str]
    missing_keywords: List[str]
    proposal: ATSRewriteProposal
    rejected_bullets: List[str]
    verified_bullets: List[STARImprovement]
    traces: Annotated[List[Dict[str, Any]], operator.add]
    final_report: Dict[str, Any]


def _trace(node: str, t0: float, status: str = "completed", detail: str = "") -> Dict[str, Any]:
    return {
        "node": node,
        "status": status,
        "duration_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "detail": detail,
    }


async def gap_analyzer_node(state: ATSGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    raw = state["resume"].raw_text or ""
    ev = extract_skill_evidence(raw, state["job"].required_skills)
    found = list(ev["matched_skills"])
    missing = list(ev["missing_skills"])
    return {
        "found_keywords": found,
        "missing_keywords": missing,
        "traces": [
            _trace(
                "gap_analyzer",
                t0,
                detail=f"found={len(found)}, missing={len(missing)}",
            )
        ],
    }


async def ethical_rewriter_node(state: ATSGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    resume = state["resume"]
    job = state["job"]
    raw = resume.raw_text or ""
    found = state.get("found_keywords", [])
    missing = state.get("missing_keywords", [])
    rejected = state.get("rejected_bullets", [])
    next_iter = state.get("iteration", 0) + 1

    model = _build_groq_model(state.get("api_key"), state.get("model"))
    if model is not None:
        try:
            agent = Agent(
                model,
                output_type=ATSRewriteProposal,
                system_prompt=(
                    "You are an ethical ATS resume editor. Propose a concise tailored_summary "
                    "and up to 4 star_improvements where original_bullet is an exact line from the "
                    "resume. CRITICAL: Never invent skills, tools, employers, or metrics not in "
                    "the source resume."
                ),
            )
            prompt = (
                f"Target Role: {job.title}\n"
                f"Required Skills: {', '.join(job.required_skills)}\n"
                f"Missing Skills: {', '.join(missing)}\n"
                f"Previously Rejected (avoid inventing): {', '.join(rejected) or 'None'}\n"
                f"Resume:\n{raw[:6000]}"
            )
            res = await agent.run(prompt)
            return {
                "iteration": next_iter,
                "proposal": res.output,
                "traces": [
                    _trace(
                        "ethical_rewriter",
                        t0,
                        status="looped" if next_iter > 1 else "completed",
                        detail=f"Pass {next_iter}: proposed {len(res.output.star_improvements)} edits",
                    )
                ],
            }
        except Exception as exc:
            logger.warning(f"ATS Rewriter PydanticAI fallback engaged: {exc}")

    # Deterministic grounded rewrite fallback
    suggestions: List[STARImprovement] = []
    for line in raw.splitlines():
        original = line.strip()
        if not original:
            continue
        revised = re.sub(
            r"^([•*\-]\s*)?(?:I was responsible for |Responsible for |Worked on )",
            "",
            original,
            flags=re.I,
        ).strip()
        if revised != original and revised:
            suggestions.append(
                STARImprovement(
                    original_bullet=original,
                    improved_bullet=revised[:1].upper() + revised[1:],
                    metrics_added="",
                    rationale="Lead directly with action and preserve your exact factual scope.",
                )
            )
        if len(suggestions) >= 4:
            break

    summary = (
        f"Candidate with verified experience in {', '.join(found[:5])} aligned to {job.title}."
        if found
        else f"Resume reviewed against {job.title}."
    )
    fixes = (
        [f"Highlight authentic projects demonstrating: {', '.join(missing[:4])}."]
        if missing
        else ["All required terms are present; focus on measurable STAR outcomes."]
    )
    return {
        "iteration": next_iter,
        "proposal": ATSRewriteProposal(
            tailored_summary=summary,
            star_improvements=suggestions,
            actionable_fixes=fixes,
        ),
        "traces": [
            _trace(
                "ethical_rewriter",
                t0,
                status="looped" if next_iter > 1 else "completed",
                detail=f"Pass {next_iter}: proposed {len(suggestions)} grounded edits",
            )
        ],
    }


async def grounding_verifier_node(state: ATSGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    raw = state["resume"].raw_text or ""
    proposal = state.get("proposal") or ATSRewriteProposal()

    verified: List[STARImprovement] = []
    rejected: List[str] = []
    for item in proposal.star_improvements:
        # Original bullet must exist in source resume, and any claimed metric digits must be grounded
        orig_ok = bool(verify_claim_grounding(item.original_bullet, raw)["grounded"])
        metric_nums = re.findall(r"\b\d+(?:\.\d+)?%?", item.improved_bullet)
        nums_ok = all(num in raw for num in metric_nums)
        if orig_ok and nums_ok:
            verified.append(item)
        else:
            rejected.append(item.improved_bullet)

    status = "warning" if rejected else "completed"
    return {
        "verified_bullets": verified,
        "rejected_bullets": rejected,
        "traces": [
            _trace(
                "grounding_verifier",
                t0,
                status=status,
                detail=f"verified={len(verified)}, rejected={len(rejected)}",
            )
        ],
    }


def route_after_verifier(state: ATSGraphState) -> Literal["ethical_rewriter", "finalize_ats"]:
    rejected = state.get("rejected_bullets", [])
    iteration = state.get("iteration", 1)
    max_iters = state.get("max_iterations", 1)
    if rejected and iteration <= max_iters:
        return "ethical_rewriter"
    return "finalize_ats"


async def finalize_ats_node(state: ATSGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    resume = state["resume"]
    found = state.get("found_keywords", [])
    missing = state.get("missing_keywords", [])
    proposal = state.get("proposal") or ATSRewriteProposal()
    verified = state.get("verified_bullets", [])
    total = len(found) + len(missing)

    report = ATSOptimizationReport(
        candidate_name=resume.name or resume.file_name or "Resume",
        keyword_match_percentage=round(100.0 * len(found) / total, 1) if total else None,
        found_keywords=found,
        critical_missing_keywords=missing,
        star_improvements=verified,
        actionable_fixes=proposal.actionable_fixes,
        overall_feedback=(
            f"{len(found)} of {total} required terms found in the document."
            if total
            else "No required terms supplied."
        ),
    )
    return {
        "final_report": {
            **report.model_dump(),
            "tailored_summary": proposal.tailored_summary,
            "rejected_ungrounded_count": len(state.get("rejected_bullets", [])),
        },
        "traces": [_trace("finalize_ats", t0, detail="ATS report finalized")],
    }


def build_ats_graph():
    builder = StateGraph(ATSGraphState)
    builder.add_node("gap_analyzer", gap_analyzer_node)
    builder.add_node("ethical_rewriter", ethical_rewriter_node)
    builder.add_node("grounding_verifier", grounding_verifier_node)
    builder.add_node("finalize_ats", finalize_ats_node)

    builder.add_edge(START, "gap_analyzer")
    builder.add_edge("gap_analyzer", "ethical_rewriter")
    builder.add_edge("ethical_rewriter", "grounding_verifier")
    builder.add_conditional_edges(
        "grounding_verifier",
        route_after_verifier,
        {
            "ethical_rewriter": "ethical_rewriter",
            "finalize_ats": "finalize_ats",
        },
    )
    builder.add_edge("finalize_ats", END)
    return builder.compile()


ats_graph = build_ats_graph()


async def run_ats_multi_agent(
    resume: ParsedResume,
    job: JobDescription,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the Generator-Critic-Verifier ATS optimization graph."""
    result = await ats_graph.ainvoke(
        {
            "resume": resume,
            "job": job,
            "api_key": api_key,
            "model": model,
            "iteration": 0,
            "max_iterations": 1,
            "traces": [],
        }
    )
    return {
        "report": result.get("final_report"),
        "traces": result.get("traces", []),
    }
