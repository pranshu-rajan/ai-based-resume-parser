from unittest.mock import patch
import sys
from pathlib import Path
from fastapi.testclient import TestClient

# Add backend to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.main import app

def run_api_integration_tests():
    print("=" * 60)
    print("RUNNING FASTAPI ENDPOINT INTEGRATION TEST SUITE")
    print("=" * 60)

    client = TestClient(app)

    # 1. Health Probe
    res = client.get("/health")
    assert res.status_code == 200, f"Expected 200 from /health, got {res.status_code}"
    health_data = res.json()
    assert health_data.get("status") in ["healthy", "degraded"], "Health status missing"
    assert "primary_model" in health_data, "Model info missing"
    print(f"[PASS 1/6] /health Probe: {health_data['status']}, Model: {health_data['primary_model']}")

    # 2. Root Endpoint & Telemetry Headers
    res_root = client.get("/")
    assert res_root.status_code == 200
    assert "X-Request-ID" in res_root.headers, "X-Request-ID header should be present"
    assert "X-Process-Time" in res_root.headers, "X-Process-Time header should be present"
    print(f"[PASS 2/6] Root Endpoint & Telemetry: Request-ID={res_root.headers['X-Request-ID'][:8]}..., Time={res_root.headers['X-Process-Time']}")

    # 3. Job Templates
    res_jobs = client.get("/api/v1/jobs/templates")
    assert res_jobs.status_code == 200
    jobs_list = res_jobs.json()
    assert len(jobs_list) >= 3, f"Expected at least 3 job templates, got {len(jobs_list)}"
    print(f"[PASS 3/6] Job Templates: Fetched {len(jobs_list)} standard profiles")

    # 4. Sample Resumes Ingestion
    res_samples = client.get("/api/v1/parser/samples")
    assert res_samples.status_code == 200
    samples_list = res_samples.json()
    assert len(samples_list) >= 4, f"Expected 4 bundled sample resumes, got {len(samples_list)}"
    print(f"[PASS 4/6] Bundled Resumes: Located {len(samples_list)} sample files in cloud/local path")

    # 5. Batch Sample Evaluation (Concurrent execution)
    sample_job = jobs_list[0]
    res_eval = client.post(
        "/api/v1/match/batch-evaluate-samples",
        json={"job": sample_job, "sample_filenames": [samples_list[0]["filename"]]}
    )
    assert res_eval.status_code == 200
    eval_data = res_eval.json()
    assert eval_data["total_candidates"] == 1
    assert len(eval_data["evaluations"]) == 1
    print(f"[PASS 5/6] Concurrent Batch Sample Eval: Candidate={eval_data['evaluations'][0]['name']}, Score={eval_data['evaluations'][0]['overall_score']}%")

    # 6. Evaluation History Persistence
    res_history = client.get("/api/v1/evaluations/history")
    assert res_history.status_code == 403
    with patch.dict("os.environ", {"HISTORY_ADMIN_KEY": "test-only"}):
        res_history = client.get("/api/v1/evaluations/history", headers={"X-History-Key": "test-only"})
    assert res_history.status_code == 200
    history_list = res_history.json()
    assert len(history_list) >= 1
    print(f"[PASS 6/6] Database Audit History: Retrieved {len(history_list)} persisted evaluations")

    print("=" * 60)
    print("ALL 6 FASTAPI INTEGRATION TESTS PASSED SUCCESSFULLY!")
    print("=" * 60)

if __name__ == "__main__":
    run_api_integration_tests()
