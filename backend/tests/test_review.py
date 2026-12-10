"""Regression checks for evidence, identity and upload outcomes. Run from the project root."""

import json
import sys
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import settings
from app.main import app
from app.core.embeddings import SemanticSimilarityEngine
from app.utils.sample_data import get_sample_resumes_dir


def test_review():
    client = TestClient(app)
    job = {"title": "Library assistant", "required_skills": ["Java", "Go", "SQL"]}
    with patch.object(settings, "GROQ_API_KEY", ""):
        sample = client.get("/api/v1/parser/samples").json()[0]["filename"]
        parsed = client.post("/api/v1/parser/parse-sample/" + sample).json()
        uploaded = client.post(
            "/api/v1/parser/parse-file",
            files={"file": (sample, (get_sample_resumes_dir() / sample).read_bytes())},
        ).json()
        assert {k: v for k, v in parsed.items() if k != "id"} == {
            k: v for k, v in uploaded.items() if k != "id"
        }
        assert (
            parsed["email"] is None
            and parsed["total_experience_years"] is None
            and parsed["skills"] == []
        )
        assert not parsed["experiences"] and not parsed["education"]
        report = client.post(
            "/api/v1/ats/optimize", json={"job": job, "resume": parsed}
        ).json()
        assert (
            report["keyword_match_percentage"] == 0 and not report["star_improvements"]
        )
        assert "formatting_score" not in report and "ats_score" not in report
        report = client.post(
            "/api/v1/ats/optimize", json={"job": {"title": "Reader"}, "resume": parsed}
        ).json()
        assert report["keyword_match_percentage"] is None
        jd = client.post(
            "/api/v1/jobs/parse",
            json={"raw_text": "Librarian\nCatalogue donated books."},
        ).json()
        assert not jd["required_skills"] and jd["responsibilities"] == [
            "Catalogue donated books."
        ]
        assert (
            SemanticSimilarityEngine.extract_keywords_coverage(
                "JavaScript and Django", ["Java", "Go"]
            )[0]
            == []
        )
        inputs = [
            ("files", ("same.txt", b"")),
            ("files", ("same.txt", b"Maintained SQL reports.")),
        ]
        batch = client.post(
            "/api/v1/match/batch-evaluate-files",
            files=inputs,
            data={"job_json": json.dumps(job)},
        )
        assert batch.status_code == 200
        result = batch.json()
        assert result["evaluations"][0]["input_index"] == 1
        assert result["evaluations"][0]["evidence"] == {
            "SQL": "Maintained SQL reports."
        }
        assert result["failures"][0]["index"] == "0"
        failed = client.post(
            "/api/v1/match/batch-evaluate-files",
            files=inputs[:1],
            data={"job_json": json.dumps(job)},
        )
        assert (
            failed.status_code == 422 and failed.json()["error"]["message"]["failures"]
        )
        assert client.get("/api/v1/evaluations/history").status_code == 403


if __name__ == "__main__":
    test_review()
    print("Evidence and batch regression checks passed.")
