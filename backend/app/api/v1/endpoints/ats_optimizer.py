import re
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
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
