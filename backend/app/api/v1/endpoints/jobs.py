from fastapi import APIRouter, HTTPException, Header
from typing import Optional, List
from pydantic import BaseModel
from app.models.schemas import JobDescription
from app.core.llm import LLMOrchestrator
from app.utils.sample_data import SAMPLE_JOBS

router = APIRouter(prefix="/jobs", tags=["Jobs"])


class ParseJDRequest(BaseModel):
    raw_text: str
    title: Optional[str] = None


@router.get("/templates", response_model=List[JobDescription])
def get_job_templates():
    """Retrieve pre-configured industry standard job templates."""
    return SAMPLE_JOBS


@router.post("/parse", response_model=JobDescription)
def parse_job_description(
    request: ParseJDRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """
    Extract structured criteria from any pasted job description using LLM.
    """
    if not request.raw_text.strip():
        raise HTTPException(
            status_code=400, detail="Job description text cannot be empty."
        )

    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)

    system_prompt = (
        "Extract verbatim job requirements as a JSON object with title, company, role, "
        "required_skills, preferred_skills, education_requirements and responsibilities. "
        "Use null or [] for missing fields."
    )

    def fallback(_text):
        fields = {"required_skills": [], "preferred_skills": [], "responsibilities": []}
        for line in request.raw_text.splitlines()[1:]:
            label, separator, value = line.partition(":")
            if separator and label.strip().lower() in {
                "required",
                "required skills",
                "preferred",
                "preferred skills",
                "skills",
            }:
                key = (
                    "preferred_skills"
                    if "preferred" in label.lower()
                    else "required_skills"
                )
                fields[key].extend(s.strip() for s in value.split(",") if s.strip())
            elif line.strip():
                fields["responsibilities"].append(line.strip())
        return fields

    raw = request.raw_text.strip()
    data = orchestrator.call_structured_json(
        system_prompt=system_prompt, user_prompt=raw, mock_fallback_handler=fallback
    )

    def grounded(value):
        return isinstance(value, str) and value.strip() and value in raw

    values = {
        k: [v for v in (data.get(k) or []) if grounded(v)]
        for k in (
            "required_skills",
            "preferred_skills",
            "education_requirements",
            "responsibilities",
        )
    }
    for key in ("company", "role"):
        values[key] = data.get(key) if grounded(data.get(key)) else None
    return JobDescription(
        title=request.title
        or (
            data.get("title")
            if grounded(data.get("title"))
            else raw.splitlines()[0][:100]
        ),
        raw_text=raw,
        **values
    )
