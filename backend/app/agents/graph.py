"""LangGraph stateful multi-agent workflow for TalentIntel."""
from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Literal, Optional

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.agents.mcp_tools import (
    calculate_hybrid_similarity,
    extract_skill_evidence,
)
from app.agents.vector_store import talent_vector_store
from app.config import settings
from app.agents.pydantic_agents import (
    run_guardrail_agent,
    run_impact_agent,
    run_skeptic_agent,
    run_technical_agent,
)
from app.agents.state import EvaluationGraphState, HITLDecision
from app.models.schemas import (
    CandidateEvaluation,
    JobDescription,
    ParsedResume,
    RubricWeights,
    ScoreBreakdown,
)


def _trace(node: str, start_ts: float, status: str = "completed", detail: str = "") -> Dict[str, Any]:
    return {
        "node": node,
        "status": status,
        "duration_ms": round((time.perf_counter() - start_ts) * 1000.0, 2),
        "detail": detail,
    }


async def guardrail_node(state: EvaluationGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    report = await run_guardrail_agent(
        resume=state["resume"],
        api_key=state.get("api_key"),
        model_name=state.get("model"),
    )
    status = "warning" if report.injection_detected else "completed"
    detail = "Adversarial prompt-injection detected." if report.injection_detected else "No injection signals."
    return {
        "guardrail": report,
        "traces": [_trace("guardrail", t0, status=status, detail=detail)],
    }


async def evidence_enrichment_node(state: EvaluationGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    resume = state["resume"]
    job = state["job"]
    resume_raw = resume.raw_text or " ".join(resume.skills)
    job_raw = job.raw_text or f"{job.title} {' '.join(job.required_skills)} {' '.join(job.responsibilities)}"

    sim = calculate_hybrid_similarity(resume_raw, job_raw)
    ev_data = extract_skill_evidence(resume_raw, job.required_skills)
    next_iter = state.get("iteration", 0) + 1

    if settings.VECTOR_SEARCH_ENABLED:
        talent_vector_store.upsert_candidate(
            candidate_id=resume.id or (resume.file_name or resume.name or "cand"),
            name=resume.name or resume.file_name or "Anonymous Candidate",
            raw_text=resume_raw,
            skills=list(ev_data["matched_skills"]) or list(resume.skills),
        )

    return {
        "iteration": next_iter,
        "semantic_similarity": sim,
        "evidence_map": dict(ev_data["evidence"]),
        "traces": [
            _trace(
                "evidence_enrichment",
                t0,
                status="looped" if next_iter > 1 else "completed",
                detail=f"Pass {next_iter}: similarity={sim}%, matched={len(ev_data['matched_skills'])}",
            )
        ],
    }


async def technical_node(state: EvaluationGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    assessment = await run_technical_agent(
        resume=state["resume"],
        job=state["job"],
        evidence_map=state.get("evidence_map", {}),
        api_key=state.get("api_key"),
        model_name=state.get("model"),
    )
    return {
        "technical": assessment,
        "traces": [
            _trace(
                "technical_assessor",
                t0,
                detail=f"skills_score={assessment.skills_score}, matched={len(assessment.matched_skills)}",
            )
        ],
    }


async def impact_node(state: EvaluationGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    assessment = await run_impact_agent(
        resume=state["resume"],
        job=state["job"],
        api_key=state.get("api_key"),
        model_name=state.get("model"),
    )
    return {
        "impact": assessment,
        "traces": [
            _trace(
                "impact_assessor",
                t0,
                detail=f"exp={assessment.experience_score}, impact={assessment.impact_score}",
            )
        ],
    }


async def skeptic_critic_node(state: EvaluationGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    critique = await run_skeptic_agent(
        resume=state["resume"],
        job=state["job"],
        technical=state["technical"],
        impact=state["impact"],
        guardrail=state["guardrail"],
        iteration=state.get("iteration", 1) - 1,
        api_key=state.get("api_key"),
        model_name=state.get("model"),
    )
    status = "looped" if critique.requires_recheck else "completed"
    return {
        "skeptic": critique,
        "traces": [
            _trace(
                "skeptic_critic",
                t0,
                status=status,
                detail=critique.recheck_focus or f"red_flags={len(critique.red_flags)}",
            )
        ],
    }


def route_after_skeptic(state: EvaluationGraphState) -> Literal["evidence_enrichment", "calibration_judge"]:
    critique = state.get("skeptic")
    iteration = state.get("iteration", 1)
    max_iters = state.get("max_iterations", 1)
    if critique and critique.requires_recheck and iteration <= max_iters:
        return "evidence_enrichment"
    return "calibration_judge"


async def calibration_judge_node(state: EvaluationGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    resume = state["resume"]
    rubric = state.get("rubric") or RubricWeights()
    tech = state["technical"]
    impact = state["impact"]
    skeptic = state["skeptic"]
    guardrail = state["guardrail"]
    sim_score = state.get("semantic_similarity", 0.0)

    breakdown = ScoreBreakdown(
        skills_score=round(max(0.0, min(100.0, tech.skills_score)), 1),
        experience_score=round(max(0.0, min(100.0, impact.experience_score)), 1),
        education_score=round(max(0.0, min(100.0, impact.education_score)), 1),
        impact_score=round(max(0.0, min(100.0, impact.impact_score)), 1),
        trajectory_score=round(max(0.0, min(100.0, impact.trajectory_score)), 1),
        semantic_similarity=round(max(0.0, min(100.0, sim_score)), 2),
    )

    overall = (
        breakdown.skills_score * rubric.skills_weight
        + breakdown.experience_score * rubric.experience_weight
        + breakdown.education_score * rubric.education_weight
        + breakdown.impact_score * rubric.impact_weight
        + breakdown.trajectory_score * rubric.trajectory_weight
    )
    overall_score = round(max(0.0, min(100.0, overall)), 1)

    if overall_score >= 85:
        tier = "Strong Fit"
    elif overall_score >= 70:
        tier = "Good Fit"
    elif overall_score >= 50:
        tier = "Partial Fit"
    else:
        tier = "Low Fit"

    red_flags = list(skeptic.red_flags)
    if guardrail.injection_detected and not any("prompt injection" in rf.lower() for rf in red_flags):
        red_flags.insert(0, "SECURITY ALERT: Adversarial prompt injection text detected in resume.")

    hitl_enabled = state.get("hitl_enabled", settings.AGENT_HITL_ENABLED)
    hitl_required = bool(
        hitl_enabled
        and (
            guardrail.injection_detected
            or (settings.AGENT_HITL_LOWER_BOUND <= overall_score <= settings.AGENT_HITL_UPPER_BOUND)
        )
    )
    hitl_reason = (
        "Security alert requires human verification."
        if guardrail.injection_detected
        else (f"Borderline score ({overall_score}%) requires recruiter sign-off." if hitl_required else "")
    )

    evaluation = CandidateEvaluation(
        candidate_id=resume.id or f"cand_{abs(hash(resume.name or resume.file_name))}",
        file_name=resume.file_name or "Resume",
        name=resume.name or "Anonymous Candidate",
        overall_score=overall_score,
        match_tier=tier,
        score_breakdown=breakdown,
        evidence=state.get("evidence_map", {}),
        matching_skills=tech.matched_skills,
        missing_skills=tech.missing_skills,
        experience_match=impact.experience_match,
        experience_summary=impact.experience_summary,
        strengths=impact.strengths,
        red_flags=red_flags,
        recommended_interview_questions=skeptic.recommended_interview_questions,
        verdict=(
            f"{tier} ({overall_score}%): {len(tech.matched_skills)} required skills verified; "
            f"{len(tech.missing_skills)} missing."
        ),
        parsed_resume=resume,
    )

    return {
        "final_evaluation": evaluation,
        "hitl_required": hitl_required,
        "hitl_reason": hitl_reason,
        "traces": [
            _trace(
                "calibration_judge",
                t0,
                status="interrupted" if hitl_required else "completed",
                detail=f"overall={overall_score}%, tier={tier}, hitl={hitl_required}",
            )
        ],
    }


def route_hitl(state: EvaluationGraphState) -> Literal["hitl_review", "__end__"]:
    if state.get("hitl_required"):
        return "hitl_review"
    return END


async def hitl_review_node(state: EvaluationGraphState) -> Dict[str, Any]:
    t0 = time.perf_counter()
    evaluation = state["final_evaluation"]
    decision_raw = interrupt(
        {
            "thread_id": state.get("thread_id"),
            "candidate_name": evaluation.name,
            "overall_score": evaluation.overall_score,
            "match_tier": evaluation.match_tier,
            "reason": state.get("hitl_reason", "Manual review requested."),
            "red_flags": evaluation.red_flags,
        }
    )
    decision = (
        decision_raw
        if isinstance(decision_raw, HITLDecision)
        else HITLDecision(**(decision_raw or {}))
    )
    if decision.override_tier:
        evaluation.match_tier = decision.override_tier
    if decision.reviewer_note:
        evaluation.verdict = f"{evaluation.verdict} [Reviewer: {decision.reviewer_note}]"
    if not decision.approved:
        evaluation.match_tier = "Rejected (HITL)"

    return {
        "hitl_decision": decision,
        "final_evaluation": evaluation,
        "traces": [
            _trace(
                "hitl_review",
                t0,
                detail=f"approved={decision.approved}, tier={evaluation.match_tier}",
            )
        ],
    }


def build_evaluation_graph(checkpointer: Optional[Any] = None):
    """Compile the TalentIntel multi-agent LangGraph workflow."""
    builder = StateGraph(EvaluationGraphState)
    builder.add_node("guardrail", guardrail_node)
    builder.add_node("evidence_enrichment", evidence_enrichment_node)
    builder.add_node("technical_assessor", technical_node)
    builder.add_node("impact_assessor", impact_node)
    builder.add_node("skeptic_critic", skeptic_critic_node)
    builder.add_node("calibration_judge", calibration_judge_node)
    builder.add_node("hitl_review", hitl_review_node)

    builder.add_edge(START, "guardrail")
    builder.add_edge("guardrail", "evidence_enrichment")
    # Parallel fan-out to Technical and Impact specialists
    builder.add_edge("evidence_enrichment", "technical_assessor")
    builder.add_edge("evidence_enrichment", "impact_assessor")
    # Fan-in to Adversarial Skeptic
    builder.add_edge(["technical_assessor", "impact_assessor"], "skeptic_critic")
    # Cyclic self-correction edge
    builder.add_conditional_edges(
        "skeptic_critic",
        route_after_skeptic,
        {
            "evidence_enrichment": "evidence_enrichment",
            "calibration_judge": "calibration_judge",
        },
    )
    # Optional HITL interrupt edge
    builder.add_conditional_edges(
        "calibration_judge",
        route_hitl,
        {
            "hitl_review": "hitl_review",
            END: END,
        },
    )
    builder.add_edge("hitl_review", END)

    return builder.compile(checkpointer=checkpointer or MemorySaver())


# Shared fallback checkpointer for in-memory mode
_memory_checkpointer = MemorySaver()
evaluation_graph = build_evaluation_graph(checkpointer=_memory_checkpointer)


@asynccontextmanager
async def open_evaluation_graph():
    """Yield a compiled LangGraph workflow backed by SQLite (durable) or MemorySaver."""
    if settings.AGENT_CHECKPOINTER_BACKEND == "sqlite":
        async with AsyncSqliteSaver.from_conn_string("agent_checkpoints.db") as saver:
            yield build_evaluation_graph(checkpointer=saver)
    else:
        yield evaluation_graph


async def run_multi_agent_evaluation(
    resume: ParsedResume,
    job: JobDescription,
    rubric: Optional[RubricWeights] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    hitl_enabled: bool = False,
    thread_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute the full multi-agent LangGraph pipeline and return state + interrupt info."""
    tid = thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": tid}}
    initial_state: EvaluationGraphState = {
        "thread_id": tid,
        "resume": resume,
        "job": job,
        "rubric": rubric or RubricWeights(),
        "api_key": api_key,
        "model": model,
        "hitl_enabled": hitl_enabled,
        "max_iterations": settings.AGENT_MAX_ITERATIONS,
        "iteration": 0,
        "traces": [],
    }
    async with open_evaluation_graph() as graph:
        result = await graph.ainvoke(initial_state, config=config)
        snapshot = await graph.aget_state(config)
    interrupted = bool(snapshot.next)
    return {
        "thread_id": tid,
        "interrupted": interrupted,
        "interrupt_payload": snapshot.tasks[0].interrupts[0].value if interrupted and snapshot.tasks and snapshot.tasks[0].interrupts else None,
        "evaluation": result.get("final_evaluation"),
        "traces": result.get("traces", []),
        "guardrail": result.get("guardrail"),
        "skeptic": result.get("skeptic"),
    }


async def resume_multi_agent_evaluation(
    thread_id: str,
    decision: HITLDecision,
) -> Dict[str, Any]:
    """Resume an interrupted HITL evaluation thread with a human decision."""
    config = {"configurable": {"thread_id": thread_id}}
    async with open_evaluation_graph() as graph:
        result = await graph.ainvoke(Command(resume=decision), config=config)
    return {
        "thread_id": thread_id,
        "interrupted": False,
        "evaluation": result.get("final_evaluation"),
        "traces": result.get("traces", []),
    }


async def get_thread_state(thread_id: str) -> Optional[Dict[str, Any]]:
    """Inspect a checkpointed LangGraph evaluation thread by thread_id."""
    config = {"configurable": {"thread_id": thread_id}}
    async with open_evaluation_graph() as graph:
        snapshot = await graph.aget_state(config)
    if not snapshot or not snapshot.values:
        return None
    interrupted = bool(snapshot.next)
    ev = snapshot.values.get("final_evaluation")
    return {
        "thread_id": thread_id,
        "interrupted": interrupted,
        "next_nodes": list(snapshot.next),
        "interrupt_payload": (
            snapshot.tasks[0].interrupts[0].value
            if interrupted and snapshot.tasks and snapshot.tasks[0].interrupts
            else None
        ),
        "evaluation": ev.model_dump() if ev else None,
        "traces": snapshot.values.get("traces", []),
    }


async def stream_multi_agent_evaluation(
    resume: ParsedResume,
    job: JobDescription,
    rubric: Optional[RubricWeights] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    hitl_enabled: bool = False,
    thread_id: Optional[str] = None,
) -> AsyncIterator[Dict[str, Any]]:
    """Stream per-node agent execution updates for SSE clients."""
    tid = thread_id or str(uuid.uuid4())
    config = {"configurable": {"thread_id": tid}}
    initial_state: EvaluationGraphState = {
        "thread_id": tid,
        "resume": resume,
        "job": job,
        "rubric": rubric or RubricWeights(),
        "api_key": api_key,
        "model": model,
        "hitl_enabled": hitl_enabled,
        "max_iterations": settings.AGENT_MAX_ITERATIONS,
        "iteration": 0,
        "traces": [],
    }
    async with open_evaluation_graph() as graph:
        async for update in graph.astream(initial_state, config=config, stream_mode="updates"):
            for node_name, payload in update.items():
                event: Dict[str, Any] = {"thread_id": tid, "node": node_name}
                if isinstance(payload, dict):
                    if "traces" in payload:
                        event["traces"] = payload["traces"]
                    if "final_evaluation" in payload and payload["final_evaluation"] is not None:
                        event["evaluation"] = payload["final_evaluation"].model_dump()
                yield event
