"""Trusted GitHub Actions entry point; no credentials or incident data in CLI args."""
import os
import re
import requests
from . import agent
from .worker_context import settings

BASE = "https://cypherx-main.onrender.com/internal/recovery"
REPO = "avgrpt030-droid/cypherX"

def run():
    job = os.environ.get("REPAIR_JOB_ID", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "") + "-" + os.environ.get("GITHUB_RUN_ATTEMPT", "")
    secret = os.environ.get("REPAIR_CALLBACK_SECRET", "")
    if not re.fullmatch(r"[0-9a-f]{48}", job) or not re.fullmatch(r"[0-9]+-[0-9]+", run_id):
        raise RuntimeError("Invalid runner job identity")
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise RuntimeError("Only the trusted main workflow may run repairs")
    if len(secret) < 32 or not os.environ.get("OPENAI_API_KEY") or not os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("Missing runner secrets")
    if os.environ.get("ENABLE_ISOLATED_REPAIR") != "true":
        raise RuntimeError("Isolated execution is not enabled on this runner")
    agent.verify_isolated_runner()
    session = requests.Session()
    session.headers.update({"X-Repair-Secret": secret})
    def call(action, data):
        response = session.post(f"{BASE}/{job}/{action}", json=data, timeout=30, allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError("Recovery server rejected " + action)
        return response.json()
    with session:
        claim = call("claim", {"run_id": run_id})
        event = claim["event"]
        incident_id = claim["incident_id"]
        final_status = None
        def report(i, status, **fields):
            nonlocal final_status
            if i != incident_id:
                raise RuntimeError("Unexpected incident")
            call("result", {"run_id": run_id, "status": status, **fields})
            final_status = status
        marker = settings.set({"GITHUB_REPO": REPO, "GITHUB_BASE_BRANCH": "main",
                               "GITHUB_TOKEN": os.environ["GITHUB_TOKEN"],
                               "AUTO_MERGE": False, "AUTO_DEPLOY": False})
        try:
            agent.process_incident(incident_id, event, report)
        finally:
            settings.reset(marker)
        if final_status != "awaiting_review":
            raise RuntimeError("Repair not verified; inspect the authenticated dashboard")

if __name__ == "__main__":
    run()
