import uuid
import re
from pathlib import Path
from typing import Optional, List
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Header
from app.models.schemas import ParsedResume, ExperienceItem, EducationItem
from app.core.embeddings import SemanticSimilarityEngine
from app.config import settings
from app.core.extractor import DocumentExtractor
from app.core.llm import LLMOrchestrator
from app.core.logger import logger
from app.utils.sample_data import get_sample_resumes_info, get_sample_resumes_dir

COMMON_SKILLS = [
    "Python",
    "Java",
    "JavaScript",
    "C++",
    "C#",
    ".NET",
    "CI/CD",
    "Go",
    "TypeScript",
    "React",
    "Node.js",
    "FastAPI",
    "Django",
    "SQL",
    "PostgreSQL",
    "MongoDB",
    "Docker",
    "Kubernetes",
    "AWS",
    "Git",
    "Machine Learning",
    "Data Structures",
    "Algorithms",
    "HTML",
    "CSS",
    "Linux",
    "PyTorch",
    "Pandas",
]

router = APIRouter(prefix="/parser", tags=["Resume Parser"])


def extract_resume_with_llm(
    text: str, filename: str, orchestrator: LLMOrchestrator
) -> ParsedResume:
    """Extract structured data from resume text using LLM with heuristic fallback."""
    if not text.strip():
        raise ValueError("No readable text was found. Upload a text-based document.")
    system_prompt = (
        "Extract resume fields using only verbatim source passages. "
        "Use null or empty lists for missing fields. Keys: name, email, phone, "
        "location, linkedin, github, portfolio, summary, skills, projects, "
        "certifications, experiences (company, role, duration, description), "
        "education (institution, degree, field_of_study, graduation_year, gpa)."
    )

    extraction_method = "provider"

    def fallback(_prompt):
        nonlocal extraction_method
        extraction_method = "local"
        email = re.search(r"[\w.+-]+@[\w.-]+\.\w+", text)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        first = lines[0]
        skills, _ = SemanticSimilarityEngine.extract_keywords_coverage(
            text, COMMON_SKILLS
        )
        return {
            "name": (
                first
                if re.fullmatch(r"[A-Z][\w'-]+(?: [A-Z][\w'-]+){1,3}", first)
                else None
            ),
            "email": email.group() if email else None,
            "skills": skills,
        }

    data = orchestrator.call_structured_json(
        system_prompt=system_prompt, user_prompt=text, mock_fallback_handler=fallback
    )
    if not isinstance(data, dict):
        data = fallback(text)

    def quoted(value):
        return (
            value.strip()
            if isinstance(value, str) and value.strip() and value.strip() in text
            else None
        )

    def quoted_skill(value):
        if isinstance(value, str) and value.strip():
            match = SemanticSimilarityEngine.find_term(text, value.strip())
            if match:
                return match.group()
        return None

    fields = {
        key: quoted(data.get(key))
        for key in (
            "name",
            "email",
            "phone",
            "location",
            "linkedin",
            "github",
            "portfolio",
            "summary",
        )
    }
    for key in ("skills", "projects", "certifications"):
        extract = quoted_skill if key == "skills" else quoted
        fields[key] = [
            value for item in (data.get(key) or []) if (value := extract(item))
        ]
    for key, model in (("experiences", ExperienceItem), ("education", EducationItem)):
        fields[key] = []
        for item in data.get(key) or []:
            if isinstance(item, dict):
                facts = {k: v for k in model.model_fields if (v := quoted(item.get(k)))}
                if facts:
                    fields[key].append(model(**facts))
    tenure = re.search(
        r"\b(\d+(?:\.\d+)?)\s+years? (?:of )?(?:professional |work )?experience\b",
        text,
        re.I,
    )
    return ParsedResume(
        extraction_method=extraction_method,
        id=str(uuid.uuid4()),
        file_name=filename,
        raw_text=text,
        total_experience_years=float(tenure[1]) if tenure else None,
        **fields,
    )


@router.get("/samples")
def list_sample_resumes():
    """List bundled sample resumes from the resumes directory."""
    return get_sample_resumes_info()


@router.post("/parse-file", response_model=ParsedResume)
async def parse_uploaded_file(
    file: UploadFile = File(...),
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Upload and parse any PDF, DOCX, or TXT resume."""
    try:
        content_bytes = await file.read(settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024 + 1)
        text = DocumentExtractor.extract_text_from_bytes(content_bytes, file.filename)
        if not text.strip():
            raise HTTPException(
                status_code=400,
                detail="Could not extract text from document. Ensure file is not scanned/empty.",
            )

        orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
        parsed = extract_resume_with_llm(text, file.filename, orchestrator)
        return parsed
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e


@router.post("/parse-sample/{filename}", response_model=ParsedResume)
def parse_sample_by_name(
    filename: str,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Load and parse one of the pre-bundled sample resumes on disk."""
    resumes_dir = get_sample_resumes_dir()
    target_path = resumes_dir / filename
    if filename not in {sample["filename"] for sample in get_sample_resumes_info()}:
        raise HTTPException(
            status_code=404, detail=f"Sample resume '{filename}' not found."
        )

    try:
        text = DocumentExtractor.extract_text_from_path(target_path)
        orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
        parsed = extract_resume_with_llm(text, filename, orchestrator)
        return parsed
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error reading sample resume: {str(e)}"
        )
