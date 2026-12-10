import secrets
import os
import time
import uuid
from collections import defaultdict
from fastapi import Header, FastAPI, Request, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.config import settings
from app.db.session import init_db, get_db, engine
from app.db.repository import DataRepository
from app.core.logger import logger
from app.api.v1.endpoints import parser, jobs, match, ats_optimizer, groq_tools

if engine.dialect.name == "sqlite":
    init_db()

APP_START_TIME = time.time()

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Enterprise-grade AI Talent Intelligence, Multi-Format Resume Evaluation, and ATS Optimization Engine (2026 Edition)",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Lightweight, thread-safe in-memory sliding window rate limiter
_request_records = defaultdict(list)
RATE_LIMIT_WINDOW = 60.0  # seconds

@app.middleware("http")
async def enterprise_security_and_observability(request: Request, call_next):
    # 1. Distributed Tracing: Extract or generate unique Request-ID
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    request.state.request_id = request_id

    if request.method == "POST":
        size = request.headers.get("content-length", "")
        if size.isdecimal() and int(size) > 32 * 1024 * 1024:
            return JSONResponse(status_code=413, content={"detail": "Request exceeds 32 MB."})
        key = os.getenv("REVIEW_ACCESS_KEY", "")
        if (key or os.getenv("RENDER") == "true") and not (
            key and secrets.compare_digest(key.encode(), request.headers.get("X-Review-Key", "").encode())
        ):
            return JSONResponse(status_code=401, content={"detail": "Enter the workspace access key in API settings."})

    # 2. Rate Limiting Defense (IP-based sliding window)
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()
    
    # Exclude static docs and health check from aggressive rate limiting
    if not (request.url.path in ["/health", "/", "/docs", "/openapi.json"]):
        timestamps = _request_records[client_ip]
        # Prune timestamps older than window
        _request_records[client_ip] = [t for t in timestamps if now - t < RATE_LIMIT_WINDOW]
        
        if len(_request_records[client_ip]) >= settings.RATE_LIMIT_PER_MINUTE:
            logger.warning(f"Rate limit exceeded for client IP: {client_ip} on {request.url.path}")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "success": False,
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": f"Rate limit exceeded. Maximum {settings.RATE_LIMIT_PER_MINUTE} requests per minute.",
                        "request_id": request_id
                    }
                },
                headers={"X-Request-ID": request_id, "Retry-After": "60"}
            )
        _request_records[client_ip].append(now)

    # 3. Request Execution & Profiling
    start_time = time.time()
    try:
        response = await call_next(request)
        process_time = time.time() - start_time
        
        # Inject standard telemetry headers
        response.headers["X-Process-Time"] = f"{process_time:.4f}s"
        response.headers["X-Request-ID"] = request_id
        
        # Structured log for API traffic
        if request.url.path.startswith("/api/"):
            logger.info(f"{request.method} {request.url.path} -> {response.status_code} ({process_time:.3f}s) [req:{request_id[:8]}]")
            
        return response
    except Exception as exc:
        process_time = time.time() - start_time
        logger.error(f"Unhandled error on {request.method} {request.url.path}: {exc} [req:{request_id}]", exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "success": False,
                "error": {
                    "code": "INTERNAL_SERVER_ERROR",
                    "message": "An unexpected error occurred while processing your request.",
                    "request_id": request_id
                }
            },
            headers={"X-Request-ID": request_id, "X-Process-Time": f"{process_time:.4f}s"}
        )

# Standardized HTTP error handler
@app.exception_handler(HTTPException)
async def custom_http_exception_handler(request: Request, exc: HTTPException):
    request_id = getattr(request.state, "request_id", str(uuid.uuid4()))
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "error": {
                "code": f"HTTP_{exc.status_code}",
                "message": exc.detail,
                "request_id": request_id
            }
        },
        headers={"X-Request-ID": request_id}
    )

# Register API routers
app.include_router(jobs.router, prefix=settings.API_V1_STR)
app.include_router(parser.router, prefix=settings.API_V1_STR)
app.include_router(match.router, prefix=settings.API_V1_STR)
app.include_router(ats_optimizer.router, prefix=settings.API_V1_STR)
app.include_router(groq_tools.router, prefix=settings.API_V1_STR)

@app.get(f"{settings.API_V1_STR}/evaluations/history", tags=["History & Analytics"])
def get_evaluation_history(db: Session = Depends(get_db), x_history_key: str = Header(default="")):
    """Retrieve historical candidate evaluations stored in database."""
    key = os.getenv("HISTORY_ADMIN_KEY")
    if not key or not secrets.compare_digest(key.encode(), x_history_key.encode()):
        raise HTTPException(403, detail="History requires administrator access.")
    records = DataRepository.get_recent_evaluations(db)
    return [
        {
            "id": r.id,
            "candidate_id": r.candidate_id,
            "candidate_name": r.candidate_name,
            "file_name": r.file_name,
            "overall_score": r.overall_score,
            "match_tier": r.match_tier,
            "skills_score": r.skills_score,
            "experience_score": r.experience_score,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "verdict": r.verdict
        }
        for r in records
    ]

@app.get("/", tags=["Health"])
def root():
    return {
        "status": "online",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "docs": "/docs",
        "timestamp": time.time(),
        "uptime_seconds": round(time.time() - APP_START_TIME, 1)
    }

@app.get("/health", tags=["Health"])
def health_check():
    """Enterprise readiness and health probe for cloud orchestrators (Render / Kubernetes)."""
    db_healthy = False
    try:
        with engine.connect() as conn:
            for table in ("jobs", "candidates", "evaluations"):
                conn.execute(text(f"SELECT id FROM {table} LIMIT 0"))
            if engine.dialect.name == "postgresql":
                conn.execute(text("SELECT version FROM schema_revisions WHERE version=2")).scalar_one()
            db_healthy = True
    except Exception:
        logger.warning("Database readiness probe failed")

    return JSONResponse(status_code=200 if db_healthy else 503, content={
        "status": "healthy" if db_healthy else "degraded",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "database_connected": db_healthy,
        "groq_configured": bool(settings.GROQ_API_KEY),
        "primary_model": settings.DEFAULT_GROQ_MODEL,
        "fallback_model": settings.FALLBACK_GROQ_MODEL,
        "uptime_seconds": round(time.time() - APP_START_TIME, 1)
    })

# CORS configuration supporting Local, Vercel deployments, and custom domains
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Process-Time", "X-Request-ID"]
)

