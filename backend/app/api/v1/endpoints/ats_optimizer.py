import re
from typing import Optional
from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from app.config import settings
from app.core.llm import LLMOrchestrator
from app.models.schemas import (
    ParsedResume,
    JobDescription,
    ATSOptimizationReport,
    STARImprovement,
)
from app.core.embeddings import SemanticSimilarityEngine

router = APIRouter(prefix="/ats", tags=["Resume review"])


class OptimizeRequest(BaseModel):
    resume: ParsedResume
    job: JobDescription


@router.post("/optimize", response_model=ATSOptimizationReport)
def optimize_for_ats(request: OptimizeRequest):
    raw = request.resume.raw_text or ""
    found, missing = SemanticSimilarityEngine.extract_keywords_coverage(
        raw, request.job.required_skills
    )
    count = len(found) + len(missing)
    suggestions = []
    for line in raw.splitlines():
        original = line.strip()
        # Restrict mechanical edits to a removable lead-in. Preserve the claimed scope.
        revised = re.sub(
            r"^([•*\-]\s*)?(?:I was responsible for |Responsible for )",
            "",
            original,
            flags=re.I,
        )
        if revised != original and revised.strip():
            suggestions.append(
                STARImprovement(
                    original_bullet=original,
                    improved_bullet=revised[:1].upper() + revised[1:],
                    metrics_added="",
                    rationale="Remove the introductory phrase and keep the responsibility in your own words.",
                )
            )
    return ATSOptimizationReport(
        candidate_name=request.resume.name or request.resume.file_name or "Resume",
        keyword_match_percentage=round(100 * len(found) / count, 1) if count else None,
        found_keywords=found,
        critical_missing_keywords=missing,
        star_improvements=suggestions,
        actionable_fixes=(
            [
                "Review each unmatched term and add details only where you have relevant experience."
            ]
            if missing
            else []
        ),
        overall_feedback=(
            f"{len(found)} of {count} required terms found in the document."
            if count
            else "No required terms supplied."
        ),
    )


@router.post("/stream")
def stream_ats_optimization(request: OptimizeRequest):
    report = optimize_for_ats(request)

    def sections():
        yield report.overall_feedback + "\n"
        for term in report.critical_missing_keywords:
            yield f"Not located: {term}\n"
        for item in report.star_improvements:
            yield f"Original: {item.original_bullet}\nSuggested edit: {item.improved_bullet}\n"

    return StreamingResponse(sections(), media_type="text/plain")


@router.post("/ai-optimize")
def ai_optimize_for_ats(
    request: OptimizeRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Use Groq to generate a tailored summary and STAR bullet rewrites grounded in the resume."""
    base_report = optimize_for_ats(request)
    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
    used_fallback = {"value": False}

    def fallback(_text):
        used_fallback["value"] = True
        return {
            "tailored_summary": "",
            "star_improvements": [item.model_dump() for item in base_report.star_improvements],
            "actionable_fixes": base_report.actionable_fixes,
        }

    system_prompt = (
        "You are an ethical ATS resume editor. Never invent skills, employers, metrics, or experiences "
        "not present in the candidate's resume. Return strict JSON with keys: "
        "'tailored_summary' (2-3 concise sentences grounded in the resume for the target role), "
        "'star_improvements' (list of up to 4 objects with 'original_bullet' matching an exact line "
        "from the resume, 'improved_bullet', 'metrics_added' as string, and 'rationale'), and "
        "'actionable_fixes' (list of up to 3 concise positioning tips)."
    )
    user_prompt = (
        f"Target Role: {request.job.title}\n"
        f"Required Skills: {', '.join(request.job.required_skills)}\n"
        f"Missing Skills: {', '.join(base_report.critical_missing_keywords)}\n"
        f"Resume Text:\n{(request.resume.raw_text or '')[:6000]}"
    )

    ai_result = orchestrator.call_structured_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        mock_fallback_handler=fallback,
    )

    raw_improvements = ai_result.get("star_improvements") if isinstance(ai_result, dict) else []
    star_improvements = []
    if isinstance(raw_improvements, list):
        for item in raw_improvements:
            if isinstance(item, dict) and item.get("original_bullet") and item.get("improved_bullet"):
                star_improvements.append(
                    STARImprovement(
                        original_bullet=str(item["original_bullet"]).strip(),
                        improved_bullet=str(item["improved_bullet"]).strip(),
                        metrics_added=str(item.get("metrics_added") or "").strip(),
                        rationale=str(item.get("rationale") or "Stronger action-oriented phrasing.").strip(),
                    ).model_dump()
                )

    actionable = ai_result.get("actionable_fixes") if isinstance(ai_result, dict) else None
    if not isinstance(actionable, list):
        actionable = base_report.actionable_fixes

    return {
        **base_report.model_dump(),
        "tailored_summary": str(ai_result.get("tailored_summary") or "").strip() if isinstance(ai_result, dict) else "",
        "star_improvements": star_improvements or [item.model_dump() for item in base_report.star_improvements],
        "actionable_fixes": [str(x).strip() for x in actionable if str(x).strip()],
        "model": orchestrator.model or settings.DEFAULT_GROQ_MODEL,
        "source": "fallback" if used_fallback["value"] else "groq",
    }


class CoverLetterRequest(BaseModel):
    resume: ParsedResume
    job: JobDescription
    tone: str = "concise"


@router.post("/cover-letter")
def generate_cover_letter(
    request: CoverLetterRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Draft a tailored, grounded cover letter for the target role using Groq."""
    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
    used_fallback = {"value": False}
    candidate_name = request.resume.name or "Candidate"
    tone = request.tone if request.tone in {"concise", "enthusiastic", "executive"} else "concise"

    def fallback(_text):
        used_fallback["value"] = True
        found, _ = SemanticSimilarityEngine.extract_keywords_coverage(
            request.resume.raw_text or "", request.job.required_skills
        )
        matched = ", ".join(found[:5]) if found else "relevant technical experience"
        return {
            "cover_letter": (
                f"Dear Hiring Team,\n\n"
                f"I am excited to apply for the {request.job.title} role. My background includes {matched}, "
                f"which aligns directly with your core requirements.\n\n"
                f"Thank you for considering my application.\n\nBest regards,\n{candidate_name}"
            )
        }

    system_prompt = (
        f"You are a career coach drafting a {tone} cover letter. Base every claim strictly on the "
        "candidate's resume—never invent metrics, companies, or skills. Return JSON with key "
        "'cover_letter' containing a clean 3-paragraph letter."
    )
    user_prompt = (
        f"Candidate Name: {candidate_name}\n"
        f"Target Role: {request.job.title}\n"
        f"Company: {request.job.company or 'Hiring Team'}\n"
        f"Required Skills: {', '.join(request.job.required_skills)}\n"
        f"Resume Text:\n{(request.resume.raw_text or '')[:6000]}"
    )

    result = orchestrator.call_structured_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        mock_fallback_handler=fallback,
    )
    letter = str(result.get("cover_letter") or "").strip() if isinstance(result, dict) else ""
    return {
        "candidate_name": candidate_name,
        "job_title": request.job.title,
        "tone": tone,
        "model": orchestrator.model or settings.DEFAULT_GROQ_MODEL,
        "source": "fallback" if used_fallback["value"] else "groq",
        "cover_letter": letter,
    }
