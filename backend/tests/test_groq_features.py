from unittest.mock import patch
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app


client = TestClient(app)


def test_list_groq_models():
    res = client.get("/api/v1/groq/models")
    assert res.status_code == 200
    data = res.json()
    assert data["default_model"] == settings.DEFAULT_GROQ_MODEL
    assert len(data["models"]) >= 3


def test_verify_groq_key_without_key():
    with patch.object(settings, "GROQ_API_KEY", ""):
        res = client.post("/api/v1/groq/verify")
    assert res.status_code == 200
    data = res.json()
    assert data["valid"] is False


def test_interview_questions_fallback():
    with patch.object(settings, "GROQ_API_KEY", ""):
        res = client.post(
            "/api/v1/match/interview-questions",
            headers={"X-Groq-Model": "llama-3.3-70b-versatile"},
            json={
                "resume": {"file_name": "alex.txt", "raw_text": "Built REST APIs with Python."},
                "job": {"title": "Backend Engineer", "required_skills": ["Python", "SQL"]},
                "missing_skills": ["SQL"],
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["source"] == "fallback"
    assert data["model"] == "llama-3.3-70b-versatile"
    assert len(data["questions"]) >= 1


def test_ats_ai_optimize_fallback():
    with patch.object(settings, "GROQ_API_KEY", ""):
        res = client.post(
            "/api/v1/ats/ai-optimize",
            headers={"X-Groq-Model": "llama-3.1-8b-instant"},
            json={
                "resume": {
                    "file_name": "alex.txt",
                    "raw_text": "- I was responsible for building FastAPI endpoints.",
                },
                "job": {"title": "Backend Engineer", "required_skills": ["FastAPI", "SQL"]},
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["source"] == "fallback"
    assert data["model"] == "llama-3.1-8b-instant"
    assert data["found_keywords"] == ["FastAPI"]
    assert data["critical_missing_keywords"] == ["SQL"]
    assert len(data["star_improvements"]) == 1


def test_compare_ai_fallback_no_review_key_required(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    with patch.object(settings, "GROQ_API_KEY", ""):
        res = client.post(
            "/api/v1/match/compare-ai",
            json={
                "candidate_a": {"file_name": "a.txt", "name": "Alice", "raw_text": "Python FastAPI"},
                "candidate_b": {"file_name": "b.txt", "name": "Bob", "raw_text": "Java Spring"},
                "job": {"title": "Backend Engineer", "required_skills": ["Python", "FastAPI"]},
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["source"] == "fallback"
    assert data["candidate_a"] == "Alice"
    assert data["candidate_b"] == "Bob"
    assert data["winner_recommendation"]


def test_cover_letter_fallback():
    with patch.object(settings, "GROQ_API_KEY", ""):
        res = client.post(
            "/api/v1/ats/cover-letter",
            json={
                "resume": {"file_name": "alex.txt", "name": "Alex", "raw_text": "Built FastAPI services."},
                "job": {"title": "Backend Engineer", "required_skills": ["FastAPI", "SQL"]},
                "tone": "executive",
            },
        )
    assert res.status_code == 200
    data = res.json()
    assert data["source"] == "fallback"
    assert data["tone"] == "executive"
    assert "FastAPI" in data["cover_letter"]
