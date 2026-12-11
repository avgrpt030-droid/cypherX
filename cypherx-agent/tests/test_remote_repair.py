import os
import tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import db, remote_repair

EVENT = {"service": "checkout-api", "endpoint": "/checkout",
         "error_message": "RuntimeError: Injected checkout failure",
         "stack_trace": "Sensitive trace must not be dispatched"}
SECRET = "test-only-callback-secret-at-least-32-characters"
ENV = {"REPAIR_BACKEND": "github_actions", "GITHUB_REPO": remote_repair.REPO,
       "GITHUB_DISPATCH_TOKEN": "test-only", "REPAIR_CALLBACK_SECRET": SECRET,
       "RECOVERY_ORG_SLUG": "demo-test", "ENABLE_PROJECT_WORKERS": "false"}

def test_hosted_runner_auth_and_single_claim():
    with tempfile.TemporaryDirectory() as d, patch.object(db, "DB_PATH", Path(d) / "test.db"), patch.dict(os.environ, ENV), TestClient(app) as client:
        with db.db() as c:
            org = c.execute("INSERT INTO organizations(name,slug) VALUES('Demo','demo-test')").lastrowid
        i = db.create(EVENT)
        with db.db() as c:
            c.execute("UPDATE incidents SET org=? WHERE id=?", (org, i))
        with patch.object(remote_repair.requests, "post") as send:
            send.return_value.status_code = 204
            remote_repair.dispatch(i, EVENT)
            inputs = send.call_args.kwargs["json"]["inputs"]
            assert set(inputs) == {"job_id"}
            job = inputs["job_id"]
            assert EVENT["stack_trace"] not in str(send.call_args.kwargs["json"])
        assert db.one(i)["status"] == "queued_remote"
        endpoint = f"/internal/recovery/{job}"
        payload = {"run_id": "123-1"}
        assert client.post(endpoint + "/claim", json=payload).status_code == 401
        headers = {"X-Repair-Secret": SECRET}
        response = client.post(endpoint + "/claim", json=payload, headers=headers)
        assert response.status_code == 200
        assert "stack_trace" not in response.json()["event"]
        assert client.post(endpoint + "/claim", json=payload, headers=headers).status_code == 409
        assert client.post(endpoint + "/result", json={**payload, "status": "recovered"}, headers=headers).status_code == 400
        assert client.post(endpoint + "/result", json={**payload, "status": "awaiting_review", "confidence": 90}, headers=headers).status_code == 200
        assert db.one(i)["status"] == "awaiting_review"
        assert client.post(endpoint + "/result", json={**payload, "status": "stopped_error"}, headers=headers).status_code == 409

def test_missing_configuration_never_dispatches():
    with tempfile.TemporaryDirectory() as d, patch.object(db, "DB_PATH", Path(d) / "test.db"), patch.dict(os.environ, {"REPAIR_BACKEND": "local"}), TestClient(app):
        i = db.create(EVENT)
        with patch.object(remote_repair.requests, "post") as send:
            remote_repair.dispatch(i, EVENT)
            send.assert_not_called()
        assert db.one(i)["status"] == "awaiting_operator"

def test_manual_queue_without_static_credentials():
    env = {**ENV, "REPAIR_AUTH": "oidc", "REPAIR_TRIGGER": "manual",
           "REPAIR_CALLBACK_SECRET": "", "GITHUB_DISPATCH_TOKEN": ""}
    with tempfile.TemporaryDirectory() as d, patch.object(db, "DB_PATH", Path(d) / "test.db"), patch.dict(os.environ, env), TestClient(app) as client:
        with db.db() as c:
            org = c.execute("INSERT INTO organizations(name,slug) VALUES('Demo','demo-test')").lastrowid
        i = db.create(EVENT)
        with db.db() as c:
            c.execute("UPDATE incidents SET org=? WHERE id=?", (org, i))
        with patch.object(remote_repair.requests, "post") as send:
            remote_repair.dispatch(i, EVENT)
            send.assert_not_called()
        assert db.one(i)["status"] == "queued_remote"
        assert client.post("/internal/recovery/next/claim", json={"run_id":"123-1"}).status_code == 401
        with patch.object(remote_repair, "verify_identity") as verify:
            response = client.post("/internal/recovery/next/claim", json={"run_id":"123-1"},
                                   headers={"Authorization":"Bearer test-identity"})
            assert response.status_code == 200
            verify.assert_called_once_with("test-identity", "123-1")
            assert response.json()["incident_id"] == i
            assert client.post("/internal/recovery/next/claim", json={"run_id":"123-1"},
                               headers={"Authorization":"Bearer test-identity"}).status_code == 409
