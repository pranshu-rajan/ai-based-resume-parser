import json
import os
from typing import Annotated, Any
from pydantic import field_validator
from pydantic_settings import BaseSettings, NoDecode
from pathlib import Path
from dotenv import load_dotenv, find_dotenv

# Search for .env file in root directory and backend directory
root_dir = Path(__file__).resolve().parent.parent.parent
backend_dir = Path(__file__).resolve().parent.parent
if (root_dir / ".env").exists():
    load_dotenv(dotenv_path=root_dir / ".env", override=False)
if (backend_dir / ".env").exists():
    load_dotenv(dotenv_path=backend_dir / ".env", override=False)
load_dotenv(find_dotenv(usecwd=True), override=False)

class Settings(BaseSettings):
    PROJECT_NAME: str = "Next-Gen AI Talent Intelligence Platform"
    VERSION: str = "2.1.0"
    API_V1_STR: str = "/api/v1"
    
    # LLM Settings (Groq GPT-OSS 120B with Streaming)
    GROQ_API_KEY: str = os.getenv("GROQ_API_KEY", "")
    DEFAULT_GROQ_MODEL: str = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    FALLBACK_GROQ_MODEL: str = "llama-3.3-70b-versatile"
    
    # Host & CORS
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    CORS_ORIGINS: Annotated[list[str], NoDecode] = [
        "http://localhost:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8080",
    ]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [
                origin.strip().strip("\"'")
                for origin in raw.split(",")
                if origin.strip().strip("\"'")
            ]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip() for item in value if str(item).strip()]
        return value
    
    # Upload limits & Performance
    MAX_UPLOAD_SIZE_MB: int = 15
    ALLOWED_EXTENSIONS: set[str] = {".pdf", ".docx", ".txt"}
    RATE_LIMIT_PER_MINUTE: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    MAX_CONCURRENT_EVALUATIONS: int = int(os.getenv("MAX_CONCURRENT_EVALUATIONS", "4"))

    # Multi-Agent Orchestration (LangGraph + PydanticAI)
    AGENT_MAX_ITERATIONS: int = int(os.getenv("AGENT_MAX_ITERATIONS", "1"))
    AGENT_HITL_ENABLED: bool = os.getenv("AGENT_HITL_ENABLED", "false").lower() == "true"
    AGENT_HITL_LOWER_BOUND: float = float(os.getenv("AGENT_HITL_LOWER_BOUND", "55.0"))
    AGENT_HITL_UPPER_BOUND: float = float(os.getenv("AGENT_HITL_UPPER_BOUND", "75.0"))
    AGENT_CHECKPOINTER_BACKEND: str = os.getenv("AGENT_CHECKPOINTER_BACKEND", "memory")

    # Model Context Protocol (MCP)
    MCP_SERVER_NAME: str = os.getenv("MCP_SERVER_NAME", "TalentIntel-MCP")
    MCP_TRANSPORT: str = os.getenv("MCP_TRANSPORT", "stdio")
    MCP_ENABLE_EXTERNAL_VERIFICATION: bool = os.getenv("MCP_ENABLE_EXTERNAL_VERIFICATION", "false").lower() == "true"

    # Hybrid Vector Search
    VECTOR_SEARCH_ENABLED: bool = os.getenv("VECTOR_SEARCH_ENABLED", "true").lower() == "true"
    VECTOR_EMBEDDING_DIM: int = int(os.getenv("VECTOR_EMBEDDING_DIM", "256"))

settings = Settings()
