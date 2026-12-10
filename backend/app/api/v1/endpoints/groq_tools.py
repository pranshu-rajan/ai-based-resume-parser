from typing import Optional
from fastapi import APIRouter, Header
from app.config import settings
from app.core.llm import LLMOrchestrator

router = APIRouter(prefix="/groq", tags=["Groq Models & Verification"])

RECOMMENDED_GROQ_MODELS = [
    {
        "id": "openai/gpt-oss-120b",
        "label": "GPT-OSS 120B (Primary)",
        "tier": "reasoning",
    },
    {
        "id": "llama-3.3-70b-versatile",
        "label": "Llama 3.3 70B Versatile",
        "tier": "balanced",
    },
    {
        "id": "llama-3.1-8b-instant",
        "label": "Llama 3.1 8B Instant",
        "tier": "fast",
    },
    {
        "id": "qwen/qwen3-32b",
        "label": "Qwen 3 32B",
        "tier": "balanced",
    },
]


@router.get("/models")
def list_groq_models():
    """Return recommended Groq models and server defaults."""
    return {
        "default_model": settings.DEFAULT_GROQ_MODEL,
        "fallback_model": settings.FALLBACK_GROQ_MODEL,
        "models": RECOMMENDED_GROQ_MODELS,
    }


@router.post("/verify")
def verify_groq_api_key(
    x_api_key: Optional[str] = Header(None, alias="X-Groq-API-Key"),
):
    """Verify a Groq API key (user-supplied or server-configured) and return available models."""
    orchestrator = LLMOrchestrator(api_key=x_api_key)
    return orchestrator.verify_key()
