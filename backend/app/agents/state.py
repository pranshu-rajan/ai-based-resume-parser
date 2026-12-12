from __future__ import annotations

import operator
from typing import Annotated, Any, Dict, List, Literal, Optional, TypedDict
from pydantic import BaseModel, Field

from app.models.schemas import (
    CandidateEvaluation,
    JobDescription,
    ParsedResume,
    RubricWeights,
)


class GuardrailReport(BaseModel):
    """Security & prompt-injection inspection result."""

    is_safe: bool = True
    injection_detected: bool = False
    injection_signals: List[str] = Field(default_factory=list)
    risk_level: Literal["low", "medium", "high"] = "low"
    sanitized_resume_text: str = ""


class GroundedClaim(BaseModel):
    """A claim or skill paired with its exact verbatim evidence in the resume."""

    claim: str
    source_span: str
    verified: bool = True


class TechnicalAssessment(BaseModel):
    """Output of the Technical Assessor specialist agent."""

    skills_score: float = Field(ge=0.0, le=100.0)
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    evidence_claims: List[GroundedClaim] = Field(default_factory=list)
    rationale: str = ""


class ImpactAssessment(BaseModel):
    """Output of the Experience & Impact specialist agent."""

    experience_score: float = Field(ge=0.0, le=100.0)
    education_score: float = Field(ge=0.0, le=100.0)
    impact_score: float = Field(ge=0.0, le=100.0)
    trajectory_score: float = Field(ge=0.0, le=100.0)
    experience_match: bool = True
    experience_summary: str = ""
    strengths: List[str] = Field(default_factory=list)
    rationale: str = ""


class SkepticCritique(BaseModel):
    """Output of the Adversarial Skeptic / Critic agent."""

    red_flags: List[str] = Field(default_factory=list)
    inflated_claims: List[str] = Field(default_factory=list)
    score_discrepancies: List[str] = Field(default_factory=list)
    recommended_interview_questions: List[str] = Field(default_factory=list)
    requires_recheck: bool = False
    recheck_focus: str = ""


class AgentTraceEvent(BaseModel):
    """Structured telemetry event emitted per LangGraph node."""

    node: str
    status: Literal["completed", "warning", "interrupted", "looped"] = "completed"
    duration_ms: float = 0.0
    detail: str = ""


class HITLDecision(BaseModel):
    """Human-in-the-loop reviewer decision to resume an interrupted graph."""

    approved: bool = True
    reviewer_note: str = ""
    override_tier: Optional[str] = None


class EvaluationGraphState(TypedDict, total=False):
    """Shared state across the LangGraph multi-agent evaluation workflow."""

    # Inputs
    thread_id: str
    resume: ParsedResume
    job: JobDescription
    rubric: RubricWeights
    api_key: Optional[str]
    model: Optional[str]
    hitl_enabled: bool
    max_iterations: int

    # Intermediate artifacts
    iteration: int
    guardrail: GuardrailReport
    semantic_similarity: float
    evidence_map: Dict[str, str]
    technical: TechnicalAssessment
    impact: ImpactAssessment
    skeptic: SkepticCritique
    hitl_required: bool
    hitl_reason: str
    hitl_decision: Optional[HITLDecision]

    # Append-only execution trace across parallel fan-out branches
    traces: Annotated[List[Dict[str, Any]], operator.add]

    # Final output
    final_evaluation: CandidateEvaluation
