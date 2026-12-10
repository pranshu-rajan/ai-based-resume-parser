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
    db: Session = Depends(get_db)
):
    """Evaluate a single parsed resume against the provided Job Description."""
    orchestrator = LLMOrchestrator(api_key=x_api_key)
    engine = EvaluationEngine(orchestrator)
    eval_result = engine.evaluate_candidate(request.resume, request.job, request.rubric or RubricWeights())
    
    persist(db, request.job, eval_result)
    return eval_result

@router.post("/batch-evaluate-samples", response_model=BatchEvaluationResponse)
def evaluate_samples_batch(
    request: BatchSampleEvaluationRequest,
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
    db: Session = Depends(get_db)
):
    """
    Evaluate multiple bundled sample resumes in batch concurrently against a Job Description.
    """
    resumes_dir = get_sample_resumes_dir()
    orchestrator = LLMOrchestrator(api_key=x_api_key)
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
    max_workers = min(len(target_files) or 1, settings.MAX_CONCURRENT_EVALUATIONS)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(process_file, f): f for f in target_files}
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

@router.post("/batch-evaluate-files", response_model=BatchEvaluationResponse)
def evaluate_uploaded_files_batch(
    files: List[UploadFile] = File(...),
    job_json: str = Form(...),
    rubric_json: Optional[str] = Form(None),
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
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

    orchestrator = LLMOrchestrator(api_key=x_api_key)
    engine = EvaluationEngine(orchestrator)
    evaluations: List[CandidateEvaluation] = []


    # Read uploaded bytes into memory (within limit)
    failures = []
    file_payloads = []
    if len(files) > 10 or sum(file.size or 0 for file in files) > 30 * 1024 * 1024:
        raise HTTPException(413, detail="Upload up to 10 files and 30 MB per batch.")
    for input_index, file in enumerate(files):
        try:
            content_bytes = file.file.read(DocumentExtractor.MAX_FILE_BYTES + 1)
            file_payloads.append((input_index, file.filename, content_bytes))
        except Exception as e:
            failures.append({"filename": file.filename, "reason": "Unable to read file.", "index": str(input_index)})
            logger.warning(f"Failed to read file {file.filename}: {e}")

    def process_upload(filename: str, content_bytes: bytes):
        try:
            text = DocumentExtractor.extract_text_from_bytes(content_bytes, filename)
            parsed = extract_resume_with_llm(text, filename, orchestrator)
            return engine.evaluate_candidate(parsed, job, rubric)
        except Exception as err:
            logger.error(f"Error processing uploaded resume {filename}: {err}")
            return str(err) if isinstance(err, ValueError) else "Unable to process this document."

    max_workers = min(len(file_payloads) or 1, settings.MAX_CONCURRENT_EVALUATIONS)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(process_upload, fn, b): (index, fn) for index, fn, b in file_payloads}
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
