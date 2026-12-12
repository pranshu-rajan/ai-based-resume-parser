"""Multi-agent LangGraph evaluation, HITL resume, SSE streaming, and MCP discovery endpoints."""
from __future__ import annotations

import asyncio
import json
from typing import List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.agents.ats_graph import run_ats_multi_agent
from app.agents.graph import (
    get_thread_state,
    resume_multi_agent_evaluation,
    run_multi_agent_evaluation,
    stream_multi_agent_evaluation,
)
from app.agents.mcp_tools import search_talent_pool_hybrid, talentintel_mcp
from app.agents.state import HITLDecision
from app.api.v1.endpoints.match import persist
from app.config import settings
from app.db.session import get_db
from app.models.schemas import JobDescription, ParsedResume, RubricWeights

router = APIRouter(prefix="/agents", tags=["Multi-Agent Orchestration"])


class AgentEvaluationRequest(BaseModel):
    resume: ParsedResume
    job: JobDescription
    rubric: Optional[RubricWeights] = RubricWeights()
    hitl_enabled: Optional[bool] = None
    thread_id: Optional[str] = None


@router.post("/evaluate")
async def evaluate_with_multi_agent_graph(
    request: AgentEvaluationRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
    db: Session = Depends(get_db),
):
    """Execute the LangGraph multi-agent evaluation pipeline with optional HITL pause."""
    use_hitl = settings.AGENT_HITL_ENABLED if request.hitl_enabled is None else request.hitl_enabled
    result = await run_multi_agent_evaluation(
        resume=request.resume,
        job=request.job,
        rubric=request.rubric or RubricWeights(),
        api_key=x_api_key,
        model=x_groq_model,
        hitl_enabled=use_hitl,
        thread_id=request.thread_id,
    )
    if not result["interrupted"] and result["evaluation"] is not None:
        persist(db, request.job, result["evaluation"])

    return {
        "thread_id": result["thread_id"],
        "interrupted": result["interrupted"],
        "interrupt_payload": result["interrupt_payload"],
        "evaluation": result["evaluation"].model_dump() if result["evaluation"] else None,
        "traces": result["traces"],
    }


@router.post("/resume/{thread_id}")
async def resume_hitl_evaluation(
    thread_id: str,
    decision: HITLDecision,
):
    """Resume an interrupted Human-in-the-Loop evaluation thread."""
    try:
        result = await resume_multi_agent_evaluation(thread_id=thread_id, decision=decision)
        return {
            "thread_id": result["thread_id"],
            "interrupted": result["interrupted"],
            "evaluation": result["evaluation"].model_dump() if result["evaluation"] else None,
            "traces": result["traces"],
        }
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Unable to resume thread '{thread_id}': {exc}") from exc


@router.post("/stream-evaluate")
async def stream_multi_agent_workflow(
    request: AgentEvaluationRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Stream per-node LangGraph execution updates over Server-Sent Events (SSE)."""

    use_hitl = settings.AGENT_HITL_ENABLED if request.hitl_enabled is None else request.hitl_enabled
    async def event_generator():
        async for event in stream_multi_agent_evaluation(
            resume=request.resume,
            job=request.job,
            rubric=request.rubric or RubricWeights(),
            api_key=x_api_key,
            model=x_groq_model,
            hitl_enabled=use_hitl,
            thread_id=request.thread_id,
        ):
            yield {"event": "agent_update", "data": json.dumps(event)}
        yield {"event": "done", "data": json.dumps({"status": "completed"})}

    return EventSourceResponse(event_generator())


@router.get("/threads/{thread_id}")
async def inspect_agent_thread(thread_id: str):
    """Inspect a persisted LangGraph evaluation thread checkpoint."""
    state = await get_thread_state(thread_id)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Thread '{thread_id}' not found.")
    return state


class BatchAgentEvaluationRequest(BaseModel):
    resumes: List[ParsedResume]
    job: JobDescription
    rubric: Optional[RubricWeights] = RubricWeights()
    hitl_enabled: Optional[bool] = None


@router.post("/batch-evaluate")
async def batch_evaluate_with_agents(
    request: BatchAgentEvaluationRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Concurrently evaluate multiple resumes using bounded async LangGraph execution."""
    if not request.resumes:
        raise HTTPException(status_code=400, detail="Provide at least one resume.")
    if len(request.resumes) > 10:
        raise HTTPException(status_code=413, detail="Batch limit is 10 resumes.")

    use_hitl = settings.AGENT_HITL_ENABLED if request.hitl_enabled is None else request.hitl_enabled
    sem = asyncio.Semaphore(settings.MAX_CONCURRENT_EVALUATIONS)

    async def _eval_one(resume: ParsedResume):
        async with sem:
            return await run_multi_agent_evaluation(
                resume=resume,
                job=request.job,
                rubric=request.rubric or RubricWeights(),
                api_key=x_api_key,
                model=x_groq_model,
                hitl_enabled=use_hitl,
            )

    raw_results = await asyncio.gather(*(_eval_one(r) for r in request.resumes))
    items = [
        {
            "thread_id": r["thread_id"],
            "interrupted": r["interrupted"],
            "evaluation": r["evaluation"].model_dump() if r["evaluation"] else None,
            "trace_count": len(r["traces"]),
        }
        for r in raw_results
    ]
    items.sort(
        key=lambda x: (x["evaluation"]["overall_score"] if x["evaluation"] else -1.0),
        reverse=True,
    )
    return {
        "total_candidates": len(items),
        "job_title": request.job.title,
        "results": items,
    }


class ATSAgentRequest(BaseModel):
    resume: ParsedResume
    job: JobDescription


@router.post("/ats-optimize")
async def optimize_ats_with_multi_agent_graph(
    request: ATSAgentRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Run the Generator-Critic-Verifier ATS optimization LangGraph workflow."""
    return await run_ats_multi_agent(
        resume=request.resume,
        job=request.job,
        api_key=x_api_key,
        model=x_groq_model,
    )


class TalentSearchRequest(BaseModel):
    query: str
    required_skills: Optional[list[str]] = None
    top_k: int = 5


@router.post("/talent-search")
async def search_talent_pool(request: TalentSearchRequest):
    """Search evaluated candidates using Hybrid Vector + Lexical Reciprocal Rank Fusion (RRF)."""
    return search_talent_pool_hybrid(
        query=request.query,
        required_skills=request.required_skills,
        top_k=request.top_k,
    )


@router.get("/mcp-tools")
async def list_mcp_tools():
    """List standardized MCP tools, resources, and prompts exposed by TalentIntel."""
    tools = await talentintel_mcp.list_tools()
    resources = await talentintel_mcp.list_resources()
    prompts = await talentintel_mcp.list_prompts()
    return {
        "server": talentintel_mcp.name,
        "tools": [
            {"name": tool.name, "description": tool.description or ""}
            for tool in tools
        ],
        "resources": [
            {"uri": str(res.uri), "name": res.name or ""}
            for res in resources
        ],
        "prompts": [
            {"name": p.name, "description": p.description or ""}
            for p in prompts
        ],
    }
