from threading import BoundedSemaphore
from pathlib import Path
from typing import List, Optional
from concurrent.futures import ThreadPoolExecutor, as_completed
from fastapi import APIRouter, UploadFile, File, Form, HTTPException, Header, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel
import json

from app.config import settings
from app.models.schemas import (
    ParsedResume, JobDescription, CandidateEvaluation, BatchEvaluationResponse, RubricWeights
)
from app.db.session import get_db
from app.db.repository import DataRepository
from app.core.extractor import DocumentExtractor
from app.core.llm import LLMOrchestrator
from app.core.scorer import EvaluationEngine
from app.core.logger import logger
from app.utils.sample_data import get_sample_resumes_info, get_sample_resumes_dir
from app.api.v1.endpoints.parser import extract_resume_with_llm

router = APIRouter(prefix="/match", tags=["Matching & Evaluation"])

# Shared across batch requests in a single application process.
workers = ThreadPoolExecutor(max_workers=settings.MAX_CONCURRENT_EVALUATIONS)
batch_slots = BoundedSemaphore(2)

def reserve_batch_slot():
    if not batch_slots.acquire(blocking=False):
        raise HTTPException(503, detail="Review capacity is busy. Please retry shortly.")
    try:
        yield
    finally:
        batch_slots.release()

class SingleEvaluationRequest(BaseModel):
    resume: ParsedResume
    job: JobDescription
    rubric: Optional[RubricWeights] = RubricWeights()

class BatchSampleEvaluationRequest(BaseModel):
    job: JobDescription
    sample_filenames: Optional[List[str]] = None
    rubric: Optional[RubricWeights] = RubricWeights()

def persist(db, job, evaluation):
    try:
        record = DataRepository.save_job(db, job)
        DataRepository.save_candidate_evaluation(db, evaluation, job_id=record.id)
    except Exception as exc:
        db.rollback()
        raise HTTPException(503, detail="Evaluation could not be saved. Please retry.") from exc


@router.post("/evaluate", response_model=CandidateEvaluation)
def evaluate_single_candidate(
    request: SingleEvaluationRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
    db: Session = Depends(get_db)
):
    """Evaluate a single parsed resume against the provided Job Description."""
    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
    engine = EvaluationEngine(orchestrator)
    eval_result = engine.evaluate_candidate(request.resume, request.job, request.rubric or RubricWeights())
    
    persist(db, request.job, eval_result)
    return eval_result

@router.post("/batch-evaluate-samples", response_model=BatchEvaluationResponse, dependencies=[Depends(reserve_batch_slot)])
def evaluate_samples_batch(
    request: BatchSampleEvaluationRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
    db: Session = Depends(get_db)
):
    """
    Evaluate multiple bundled sample resumes in batch concurrently against a Job Description.
    """
    resumes_dir = get_sample_resumes_dir()
    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
    engine = EvaluationEngine(orchestrator)
    rubric = request.rubric or RubricWeights()
    
    # Determine target files
    allowed = {sample["filename"] for sample in get_sample_resumes_info()}
    failures = []
    if request.sample_filenames and len(request.sample_filenames) > 10:
        raise HTTPException(413, detail="Select up to 10 samples.")
    if request.sample_filenames is not None:
        target_files = [resumes_dir / fn for fn in request.sample_filenames if fn in allowed]
        failures.extend({"filename": fn, "reason": "Sample unavailable."} for fn in request.sample_filenames if fn not in allowed)
    else:
        target_files = [resumes_dir / name for name in sorted(allowed)]

    evaluations: List[CandidateEvaluation] = []
    

    def process_file(file_path: Path):
        try:
            text = DocumentExtractor.extract_text_from_path(file_path)
            parsed = extract_resume_with_llm(text, file_path.name, orchestrator)
            return engine.evaluate_candidate(parsed, request.job, rubric)
        except Exception as err:
            logger.error(f"Error evaluating sample {file_path.name}: {err}")
            return str(err) if isinstance(err, ValueError) else "Unable to process this document."

    # Bounded concurrent execution
    future_map = {workers.submit(process_file, f): f for f in target_files}
    for future in as_completed(future_map):
        eval_res = future.result()
        if isinstance(eval_res, str):
            failures.append({"filename": str(future_map[future].name), "reason": eval_res})
        else:
            try:
                persist(db, request.job, eval_res)
                evaluations.append(eval_res)
            except HTTPException as exc:
                failures.append({"filename": eval_res.file_name, "reason": exc.detail})

    # Sort descending by overall score
    evaluations.sort(key=lambda x: x.overall_score, reverse=True)
    top_cand = evaluations[0].name if evaluations else "None"
    top_score = evaluations[0].overall_score if evaluations else 0
    summary = f"Evaluated {len(evaluations)} candidates. Top candidate: {top_cand} with score {top_score}%."
    
    if not evaluations:
        status = 503 if any(f["reason"].startswith("Evaluation could not be saved") for f in failures) else 422
        raise HTTPException(status, detail={"message": "No resumes could be reviewed.", "failures": failures})
    return BatchEvaluationResponse(
        failures=failures,
        total_candidates=len(evaluations),
        job_title=request.job.title,
        evaluations=evaluations,
        summary_verdict=summary
    )

@router.post("/batch-evaluate-files", response_model=BatchEvaluationResponse, dependencies=[Depends(reserve_batch_slot)])
def evaluate_uploaded_files_batch(
    files: List[UploadFile] = File(...),
    job_json: str = Form(...),
    rubric_json: Optional[str] = Form(None),
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
    db: Session = Depends(get_db)
):
    """
    Evaluate a batch of user-uploaded files concurrently against the specified Job Description.
    """
    try:
        job_dict = json.loads(job_json)
        job = JobDescription(**job_dict)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid job_json: {str(e)}")

    rubric = RubricWeights()
    if rubric_json:
        try:
            rubric = RubricWeights(**json.loads(rubric_json))
        except ValueError as err:
            raise HTTPException(422, detail="Invalid rubric.") from err

    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
    engine = EvaluationEngine(orchestrator)
    evaluations: List[CandidateEvaluation] = []


    # Read uploaded bytes into memory (within limit)
    failures = []
    if len(files) > 10 or sum(file.size or 0 for file in files) > 30 * 1024 * 1024:
        raise HTTPException(413, detail="Upload up to 10 files and 30 MB per batch.")
    def process_upload(file: UploadFile):
        filename = file.filename
        try:
            content_bytes = file.file.read(DocumentExtractor.MAX_FILE_BYTES + 1)
            text = DocumentExtractor.extract_text_from_bytes(content_bytes, filename)
            parsed = extract_resume_with_llm(text, filename, orchestrator)
            return engine.evaluate_candidate(parsed, job, rubric)
        except Exception as err:
            logger.error(f"Error processing uploaded resume {filename}: {err}")
            return str(err) if isinstance(err, ValueError) else "Unable to process this document."

    future_map = {workers.submit(process_upload, file): (index, file.filename) for index, file in enumerate(files)}
    for future in as_completed(future_map):
        eval_res = future.result()
        if isinstance(eval_res, str):
            failures.append({"filename": future_map[future][1], "reason": eval_res, "index": str(future_map[future][0])})
        else:
            eval_res.input_index = future_map[future][0]
            try:
                persist(db, job, eval_res)
                evaluations.append(eval_res)
            except HTTPException as exc:
                failures.append({"filename": eval_res.file_name, "reason": exc.detail, "index": str(eval_res.input_index)})

    evaluations.sort(key=lambda x: x.overall_score, reverse=True)
    top_cand = evaluations[0].name if evaluations else "None"
    summary = f"Batch completed. Ranked {len(evaluations)} resumes. Leader: {top_cand}."

    if not evaluations:
        status = 503 if any(f["reason"].startswith("Evaluation could not be saved") for f in failures) else 422
        raise HTTPException(status, detail={"message": "No resumes could be reviewed.", "failures": failures})
    return BatchEvaluationResponse(
        failures=failures,
        total_candidates=len(evaluations),
        job_title=job.title,
        evaluations=evaluations,
        summary_verdict=summary
    )


class InterviewQuestionsRequest(BaseModel):
    resume: ParsedResume
    job: JobDescription
    missing_skills: Optional[List[str]] = None


@router.post("/interview-questions")
def generate_interview_questions(
    request: InterviewQuestionsRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Generate role-specific interview questions using Groq based on resume and job requirements."""
    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
    missing = request.missing_skills or []
    used_fallback = {"value": False}

    def fallback(_text):
        used_fallback["value"] = True
        questions = []
        for skill in (missing or request.job.required_skills)[:3]:
            questions.append(
                {
                    "focus_area": skill,
                    "question": f"Walk through a concrete project where you applied {skill} or a closely related technology, and explain the key trade-offs you made.",
                    "what_to_look_for": f"Hands-on depth with {skill}, clear ownership, and measurable outcomes.",
                }
            )
        questions.append(
            {
                "focus_area": request.job.title,
                "question": f"Which responsibility in the {request.job.title} role aligns most closely with your past work, and where would you expect to ramp up?",
                "what_to_look_for": "Self-awareness, realistic ramp-up plan, and relevant examples from their resume.",
            }
        )
        return {"questions": questions}

    system_prompt = (
        "You are a technical interviewer. Generate 5 targeted interview questions for a candidate "
        "based strictly on their resume and the target job description. Return JSON with key "
        "'questions' as a list of objects, each having 'focus_area', 'question', and 'what_to_look_for'."
    )
    user_prompt = (
        f"Job Title: {request.job.title}\n"
        f"Required Skills: {', '.join(request.job.required_skills)}\n"
        f"Unmatched Skills: {', '.join(missing) or 'None'}\n"
        f"Candidate Name: {request.resume.name or request.resume.file_name or 'Candidate'}\n"
        f"Resume Text:\n{(request.resume.raw_text or '')[:6000]}"
    )

    result = orchestrator.call_structured_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        mock_fallback_handler=fallback,
    )
    questions = result.get("questions") if isinstance(result, dict) else []
    if not isinstance(questions, list):
        questions = []
    return {
        "candidate_name": request.resume.name or request.resume.file_name or "Candidate",
        "job_title": request.job.title,
        "model": orchestrator.model or settings.DEFAULT_GROQ_MODEL,
        "source": "fallback" if used_fallback["value"] else "groq",
        "questions": questions,
    }


class CompareCandidatesRequest(BaseModel):
    candidate_a: ParsedResume
    candidate_b: ParsedResume
    job: JobDescription


@router.post("/compare-ai")
def compare_candidates_with_groq(
    request: CompareCandidatesRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    x_groq_model: Optional[str] = Header(None, alias="X-Groq-Model"),
):
    """Synthesize a side-by-side hiring panel comparison of two candidates using Groq."""
    orchestrator = LLMOrchestrator(api_key=x_api_key, model=x_groq_model)
    used_fallback = {"value": False}
    name_a = request.candidate_a.name or request.candidate_a.file_name or "Candidate A"
    name_b = request.candidate_b.name or request.candidate_b.file_name or "Candidate B"

    def fallback(_text):
        used_fallback["value"] = True
        return {
            "winner_recommendation": f"Compare {name_a} and {name_b} directly against the required skills for {request.job.title}.",
            "tradeoffs": [
                f"{name_a} vs {name_b}: review verified skill evidence and project scope side by side.",
            ],
            "hiring_panel_notes": "Use targeted technical questions to validate depth on any unmatched required skills.",
        }

    system_prompt = (
        "You are a principal hiring panel advisor. Compare two candidates strictly based on their resumes "
        "against the target job description. Never invent facts. Return JSON with keys: "
        "'winner_recommendation' (concise 2-sentence verdict), "
        "'tradeoffs' (list of 2-3 short comparison points), and "
        "'hiring_panel_notes' (1-2 sentences on what to probe next)."
    )
    user_prompt = (
        f"Job Title: {request.job.title}\n"
        f"Required Skills: {', '.join(request.job.required_skills)}\n\n"
        f"--- {name_a} ---\n{(request.candidate_a.raw_text or '')[:3500]}\n\n"
        f"--- {name_b} ---\n{(request.candidate_b.raw_text or '')[:3500]}"
    )

    result = orchestrator.call_structured_json(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        mock_fallback_handler=fallback,
    )
    tradeoffs = result.get("tradeoffs") if isinstance(result, dict) else []
    if not isinstance(tradeoffs, list):
        tradeoffs = []
    return {
        "candidate_a": name_a,
        "candidate_b": name_b,
        "job_title": request.job.title,
        "model": orchestrator.model or settings.DEFAULT_GROQ_MODEL,
        "source": "fallback" if used_fallback["value"] else "groq",
        "winner_recommendation": str(result.get("winner_recommendation") or "").strip() if isinstance(result, dict) else "",
        "tradeoffs": [str(t).strip() for t in tradeoffs if str(t).strip()],
        "hiring_panel_notes": str(result.get("hiring_panel_notes") or "").strip() if isinstance(result, dict) else "",
    }
