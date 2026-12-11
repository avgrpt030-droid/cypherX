"""Opt-in hosted runner bridge for the operator's controlled checkout demo.

Only an opaque job ID is sent to the public GitHub workflow. Event data remains
on the server, and callbacks require a separate high-entropy secret.
"""
import hmac
import os
import secrets
import time
from typing import Optional
import requests
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field
from .db import db, update
from .runner_identity import verify_identity

router = APIRouter(prefix="/internal/recovery")
REPO = "avgrpt030-droid/cypherX"
WORKFLOW = "repair-runner.yml"
TTL_SECONDS = 45 * 60
TERMINAL = {"awaiting_review", "stopped_error", "awaiting_operator"}
STATUSES = {"cloning_target_repo", "ai_root_cause_and_patch", "testing_in_isolated_docker",
            "creating_github_pr", "waiting_for_github_ci", "github_ci_passed"} | TERMINAL

def init_remote():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS remote_jobs(
            job_id TEXT PRIMARY KEY, incident_id INTEGER NOT NULL UNIQUE,
            state TEXT NOT NULL, expires INTEGER NOT NULL, run_id TEXT)""")

def enabled():
    return os.getenv("REPAIR_BACKEND", "local").lower() == "github_actions"

def configured():
    oidc = os.getenv("REPAIR_AUTH", "shared") == "oidc"
    manual = os.getenv("REPAIR_TRIGGER", "dispatch") == "manual"
    return (enabled()
            and (bool(os.getenv("GITHUB_DISPATCH_TOKEN")) or (oidc and manual))
            and (oidc or len(os.getenv("REPAIR_CALLBACK_SECRET", "")) >= 32)
            and os.getenv("GITHUB_REPO") == REPO
            and bool(os.getenv("RECOVERY_ORG_SLUG")))

def authorize(secret, authorization, run_id):
    if not configured():
        raise HTTPException(401, "Recovery is not configured")
    if os.getenv("REPAIR_AUTH", "shared") == "oidc":
        if not authorization.startswith("Bearer "):
            raise HTTPException(401, "Runner identity required")
        verify_identity(authorization[7:], run_id)
    else:
        expected = os.getenv("REPAIR_CALLBACK_SECRET", "")
        if not hmac.compare_digest(secret, expected):
            raise HTTPException(401, "Unauthorized recovery callback")

def dispatch(incident_id, event):
    # Deliberately limit the hosted demo to the known, non-sensitive synthetic
    # failure. Other incidents remain visible for operator review.
    if not configured():
        update(incident_id, "awaiting_operator", deploy_result="Hosted runner credentials not configured")
        return
    if (event.get("service"), event.get("endpoint"), event.get("error_message")) != (
        "checkout-api", "/checkout", "RuntimeError: Injected checkout failure"):
        update(incident_id, "awaiting_operator", deploy_result="Hosted demo accepts only the controlled checkout failure")
        return
    job = secrets.token_hex(24)
    now = int(time.time())
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        expired = c.execute("SELECT incident_id FROM remote_jobs WHERE state IN ('queued','running') AND expires<=?", (now,)).fetchall()
        c.execute("UPDATE remote_jobs SET state='expired' WHERE state IN ('queued','running') AND expires<=?", (now,))
        for row in expired:
            c.execute("UPDATE incidents SET status='interrupted_review' WHERE id=?", (row["incident_id"],))
            c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,'interrupted_review')", (row["incident_id"],))
        if c.execute("SELECT 1 FROM remote_jobs WHERE state IN ('queued','running')").fetchone():
            c.execute("UPDATE incidents SET status='awaiting_operator',deploy_result='Hosted runner already active' WHERE id=?", (incident_id,))
            c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,'awaiting_operator')", (incident_id,))
            return
        c.execute("INSERT INTO remote_jobs(job_id,incident_id,state,expires) VALUES(?,?,'queued',?)",
                  (job, incident_id, now + TTL_SECONDS))
        c.execute("UPDATE incidents SET status='queued_remote' WHERE id=?", (incident_id,))
        c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,'queued_remote')", (incident_id,))
    if os.getenv("REPAIR_TRIGGER", "dispatch") == "manual":
        return  # Authorized GitHub workflow claims the pending job on demand.
    try:
        response = requests.post(
            f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
            headers={"Authorization": "Bearer " + os.environ["GITHUB_DISPATCH_TOKEN"],
                     "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
            json={"ref": "main", "inputs": {"job_id": job}},
            timeout=15, allow_redirects=False)
        if response.status_code not in (200, 204):
            raise RuntimeError("Workflow dispatch rejected")
    except (requests.RequestException, RuntimeError):
        # Never retry an ambiguous network result automatically: the job might
        # already have started. Only invalidate an unclaimed job.
        with db() as c:
            n = c.execute("UPDATE remote_jobs SET state='failed' WHERE job_id=? AND state='queued'", (job,)).rowcount
            if n:
                c.execute("UPDATE incidents SET status='interrupted_review',deploy_result='Dispatch not confirmed' WHERE id=?", (incident_id,))
                c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,'interrupted_review')", (incident_id,))

class Claim(BaseModel):
    run_id: str = Field(pattern=r"^[0-9]+-[0-9]+$", max_length=80)

@router.post("/{job}/claim")
def claim(job: str, body: Claim, x_repair_secret: str = Header(default=""), authorization: str = Header(default="")):
    authorize(x_repair_secret, authorization, body.run_id)
    next_job = job == "next" and os.getenv("REPAIR_AUTH") == "oidc" and os.getenv("REPAIR_TRIGGER") == "manual"
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("""SELECT j.job_id,j.incident_id FROM remote_jobs j JOIN incidents i ON i.id=j.incident_id
            JOIN organizations o ON o.id=i.org
            WHERE (j.job_id=? OR ?=1) AND j.state='queued' AND j.expires>? AND i.project IS NULL
            AND o.slug=? ORDER BY i.id LIMIT 1""", (job, int(next_job), int(time.time()), os.environ["RECOVERY_ORG_SLUG"])).fetchone()
        if not row:
            raise HTTPException(409, "Job unavailable or already claimed")
        job = row["job_id"]
        c.execute("UPDATE remote_jobs SET state='running',run_id=? WHERE job_id=?", (body.run_id, job))
        c.execute("UPDATE incidents SET status='remote_running' WHERE id=?", (row["incident_id"],))
        c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,'remote_running')", (row["incident_id"],))
    # Fixed synthetic incident evidence; no customer data or stack trace leaves Render.
    return {"job_id": job, "incident_id": row["incident_id"], "event": {
        "service": "checkout-api", "endpoint": "/checkout",
        "error_message": "RuntimeError: Injected checkout failure", "severity": "critical"}}

class Result(BaseModel):
    run_id: str = Field(pattern=r"^[0-9]+-[0-9]+$", max_length=80)
    status: str = Field(max_length=64)
    root_cause: Optional[str] = Field(default=None, max_length=4000)
    confidence: Optional[int] = Field(default=None, ge=0, le=100)
    pr_url: Optional[str] = Field(default=None, max_length=500)
    deploy_result: Optional[str] = Field(default=None, max_length=2000)
    patch: Optional[str] = Field(default=None, max_length=64000)
    test_output: Optional[str] = Field(default=None, max_length=4000)

@router.post("/{job}/result")
def result(job: str, body: Result, x_repair_secret: str = Header(default=""), authorization: str = Header(default="")):
    authorize(x_repair_secret, authorization, body.run_id)
    if body.status not in STATUSES:
        raise HTTPException(400, "Unsupported runner status")
    if body.pr_url and not body.pr_url.startswith("https://github.com/" + REPO + "/pull/"):
        raise HTTPException(400, "Unexpected pull request URL")
    fields = body.model_dump(exclude={"run_id", "status"}, exclude_none=True)
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("""SELECT j.incident_id FROM remote_jobs j JOIN incidents i ON i.id=j.incident_id
            JOIN organizations o ON o.id=i.org
            WHERE j.job_id=? AND j.run_id=? AND j.state='running' AND j.expires>?
            AND i.project IS NULL AND o.slug=?""", (job, body.run_id, int(time.time()),
                                                    os.environ["RECOVERY_ORG_SLUG"])).fetchone()
        if not row:
            raise HTTPException(409, "Job unavailable or expired")
        assignments = ["status=?"] + [f"{key}=?" for key in fields]
        c.execute(f"UPDATE incidents SET {','.join(assignments)} WHERE id=?",
                  [body.status, *fields.values(), row["incident_id"]])
        c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,?)", (row["incident_id"], body.status))
        if body.status in TERMINAL:
            c.execute("UPDATE remote_jobs SET state='finished' WHERE job_id=?", (job,))
    return {"ok": True}
