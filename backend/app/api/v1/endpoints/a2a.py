"""Agent-to-Agent (A2A) Protocol discovery card and task execution endpoints."""
from __future__ import annotations

import uuid
from typing import Any, Dict, Literal, Optional
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field

from app.agents.ats_graph import run_ats_multi_agent
from app.agents.graph import run_multi_agent_evaluation
from app.agents.mcp_tools import search_talent_pool_hybrid
from app.config import settings
from app.models.schemas import JobDescription, ParsedResume, RubricWeights

router = APIRouter(tags=["A2A Protocol"])


class A2ATaskRequest(BaseModel):
    task_id: Optional[str] = None
    skill: Literal["evaluate_candidate", "optimize_ats", "search_talent_pool"]
    input: Dict[str, Any] = Field(default_factory=dict)


@router.get("/.well-known/agent.json")
async def get_a2a_agent_card():
    """Standard A2A Agent Card advertising TalentIntel's autonomous capabilities."""
    return {
        "name": "TalentIntel Multi-Agent Orchestrator",
        "description": (
            "Stateful LangGraph + PydanticAI talent intelligence agent supporting grounded "
            "candidate evaluation, ethical ATS optimization, HITL review, and hybrid vector search."
        ),
        "version": settings.VERSION,
        "protocol": "A2A/1.0",
        "capabilities": {
            "streaming": True,
            "stateTransitionHistory": True,
            "humanInTheLoop": True,
            "mcpTools": True,
        },
        "endpoints": {
            "tasks": f"{settings.API_V1_STR}/agents/a2a/tasks",
            "stream": f"{settings.API_V1_STR}/agents/stream-evaluate",
            "mcp": f"{settings.API_V1_STR}/agents/mcp-tools",
        },
        "skills": [
            {
                "id": "evaluate_candidate",
                "name": "Multi-Agent Candidate Evaluation",
                "description": "Parallel technical + impact assessment with adversarial skeptic & guardrail.",
            },
            {
                "id": "optimize_ats",
                "name": "Ethical ATS Resume Optimization",
                "description": "Generator-Critic-Verifier loop producing strictly grounded STAR rewrites.",
            },
            {
                "id": "search_talent_pool",
                "name": "Hybrid Vector Talent Search",
                "description": "Reciprocal Rank Fusion (RRF) search over indexed candidates.",
            },
        ],
    }


@router.post(f"{settings.API_V1_STR}/agents/a2a/tasks")
async def execute_a2a_task(
    request: A2ATaskRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Execute an A2A-formatted task request against TalentIntel's agent graphs."""
    tid = request.task_id or str(uuid.uuid4())
    payload = request.input

    if request.skill == "evaluate_candidate":
        resume = ParsedResume(**payload["resume"])
        job = JobDescription(**payload["job"])
        rubric = RubricWeights(**payload["rubric"]) if payload.get("rubric") else RubricWeights()
        res = await run_multi_agent_evaluation(
            resume=resume,
            job=job,
            rubric=rubric,
            api_key=x_api_key,
            model=x_groq_model,
            hitl_enabled=bool(payload.get("hitl_enabled", False)),
            thread_id=tid,
        )
        return {
            "task_id": tid,
            "skill": request.skill,
            "status": "input-required" if res["interrupted"] else "completed",
            "interrupt_payload": res["interrupt_payload"],
            "artifacts": [res["evaluation"].model_dump()] if res["evaluation"] else [],
            "traces": res["traces"],
        }

    if request.skill == "optimize_ats":
        resume = ParsedResume(**payload["resume"])
        job = JobDescription(**payload["job"])
        res = await run_ats_multi_agent(
            resume=resume,
            job=job,
            api_key=x_api_key,
            model=x_groq_model,
        )
        return {
            "task_id": tid,
            "skill": request.skill,
            "status": "completed",
            "artifacts": [res["report"]] if res.get("report") else [],
            "traces": res.get("traces", []),
        }

    if request.skill == "search_talent_pool":
        res = search_talent_pool_hybrid(
            query=str(payload.get("query", "")),
            required_skills=payload.get("required_skills"),
            top_k=int(payload.get("top_k", 5)),
        )
        return {
            "task_id": tid,
            "skill": request.skill,
            "status": "completed",
            "artifacts": [res],
            "traces": [],
        }

    raise HTTPException(status_code=400, detail=f"Unsupported A2A skill: {request.skill}")
