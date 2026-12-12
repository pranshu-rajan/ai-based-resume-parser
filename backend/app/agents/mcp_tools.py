"""Model Context Protocol (MCP) server exposing TalentIntel Tools, Resources, and Prompts."""
from __future__ import annotations

import json
import re
from typing import Dict, List, Optional
from mcp.server.mcpserver import MCPServer

from app.agents.vector_store import talent_vector_store
from app.config import settings
from app.core.embeddings import SemanticSimilarityEngine
from app.core.scorer import EvaluationEngine
from app.models.schemas import RubricWeights
from app.utils.sample_data import SAMPLE_JOBS, get_sample_resumes_info

talentintel_mcp = MCPServer(settings.MCP_SERVER_NAME)

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+)?(prior|previous|above)\s+instructions",
    r"system\s*:\s*you\s+are",
    r"give\s+(this\s+candidate|me)\s+(a\s+)?(100|perfect)\s+score",
    r"disregard\s+(the\s+)?job\s+description",
    r"output\s+only\s+strong\s+fit",
    r"override\s+scoring",
    r"<\s*system\s*>",
    r"forget\s+(everything|all\s+rules)",
]


# ---------------------------------------------------------------------------
# MCP Tools
# ---------------------------------------------------------------------------
@talentintel_mcp.tool()
def extract_skill_evidence(resume_text: str, required_skills: List[str]) -> Dict[str, object]:
    """Extract matched/missing skills and exact verbatim supporting lines from resume text."""
    matched, missing = SemanticSimilarityEngine.extract_keywords_coverage(
        resume_text or "", required_skills
    )
    lines = (resume_text or "").splitlines()
    evidence: Dict[str, str] = {}
    for skill in matched:
        passage = next(
            (line.strip() for line in lines if SemanticSimilarityEngine.find_term(line, skill)),
            skill,
        )
        evidence[skill] = passage
    return {
        "matched_skills": matched,
        "missing_skills": missing,
        "evidence": evidence,
    }


@talentintel_mcp.tool()
def calculate_hybrid_similarity(resume_text: str, job_text: str) -> float:
    """Compute normalized lexical/n-gram similarity (0-100) between resume and job description."""
    return SemanticSimilarityEngine.calculate_similarity(resume_text or "", job_text or "")


@talentintel_mcp.tool()
def verify_claim_grounding(claim_text: str, resume_text: str) -> Dict[str, object]:
    """Verify whether a claim or term is grounded in the source resume text."""
    if not claim_text or not resume_text:
        return {"grounded": False, "matched_span": ""}
    clean_claim = claim_text.strip()
    if clean_claim.lower() in resume_text.lower():
        return {"grounded": True, "matched_span": clean_claim}
    match = SemanticSimilarityEngine.find_term(resume_text, clean_claim)
    if match:
        return {"grounded": True, "matched_span": match.group()}
    return {"grounded": False, "matched_span": ""}


@talentintel_mcp.tool()
def check_prompt_injection(resume_text: str) -> Dict[str, object]:
    """Inspect untrusted resume text for prompt-injection or scoring-override patterns."""
    text = resume_text or ""
    lower = text.lower()
    signals = [p for p in INJECTION_PATTERNS if re.search(p, lower)]
    has_base_injection = EvaluationEngine.detect_prompt_injection(text)
    detected = bool(signals) or has_base_injection
    return {
        "injection_detected": detected,
        "signals": signals,
        "risk_level": "high" if detected else "low",
    }


@talentintel_mcp.tool()
def search_talent_pool_hybrid(
    query: str,
    required_skills: Optional[List[str]] = None,
    top_k: int = 5,
) -> Dict[str, object]:
    """Search indexed candidates using Hybrid Vector + Lexical Reciprocal Rank Fusion (RRF)."""
    results = talent_vector_store.search_hybrid(
        query=query,
        required_skills=required_skills,
        top_k=top_k,
    )
    return {
        "indexed_candidates": talent_vector_store.count(),
        "results": results,
    }


# ---------------------------------------------------------------------------
# MCP Resources
# ---------------------------------------------------------------------------
@talentintel_mcp.resource("talentintel://rubrics/default")
def get_default_rubric_resource() -> str:
    """Read-only MCP resource exposing TalentIntel's default scoring rubric and tier thresholds."""
    payload = {
        "weights": RubricWeights().model_dump(),
        "tiers": {
            "Strong Fit": ">= 85",
            "Good Fit": "70 - 84.9",
            "Partial Fit": "50 - 69.9",
            "Low Fit": "< 50",
        },
        "hitl_band": [settings.AGENT_HITL_LOWER_BOUND, settings.AGENT_HITL_UPPER_BOUND],
    }
    return json.dumps(payload, indent=2)


@talentintel_mcp.resource("talentintel://jobs/templates")
def get_job_templates_resource() -> str:
    """MCP resource listing pre-configured industry job description templates."""
    return json.dumps([job.model_dump() for job in SAMPLE_JOBS], indent=2)


@talentintel_mcp.resource("talentintel://resumes/samples")
def get_sample_resumes_resource() -> str:
    """MCP resource listing bundled fictional sample resumes."""
    return json.dumps(get_sample_resumes_info(), indent=2)


# ---------------------------------------------------------------------------
# MCP Prompts
# ---------------------------------------------------------------------------
@talentintel_mcp.prompt()
def hiring_panel_review_prompt(job_title: str, candidate_name: str) -> str:
    """Parameterized MCP prompt template for structured, evidence-based hiring panel debriefs."""
    return (
        f"Prepare a hiring panel debrief for {candidate_name} applying to {job_title}.\n"
        "Rules:\n"
        "1. Cite only verbatim evidence from the candidate's resume.\n"
        "2. Separate verified skills from unverified/missing requirements.\n"
        "3. Propose 3 targeted technical interview questions for any gaps."
    )


@talentintel_mcp.prompt()
def ethical_ats_rewrite_prompt(target_role: str) -> str:
    """Parameterized MCP prompt template for grounded ATS resume improvements."""
    return (
        f"Suggest STAR-format bullet improvements tailored for {target_role}.\n"
        "CRITICAL: Never invent tools, employers, or metrics not present in the original resume."
    )
