"""Trusted GitHub Actions entry point; no credentials or incident data in CLI args."""
import os
import re
import requests
from urllib.parse import urlencode
from . import agent
from .worker_context import settings

BASE = "https://cypherx-main.onrender.com/internal/recovery"
REPO = "avgrpt030-droid/cypherX"

def run():
    job = os.environ.get("REPAIR_JOB_ID", "") or "next"
    run_id = os.environ.get("GITHUB_RUN_ID", "") + "-" + os.environ.get("GITHUB_RUN_ATTEMPT", "")
    if (job != "next" and not re.fullmatch(r"[0-9a-f]{48}", job)) or not re.fullmatch(r"[0-9]+-[0-9]+", run_id):
        raise RuntimeError("Invalid runner job identity")
    if os.environ.get("GITHUB_REPOSITORY") != REPO or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise RuntimeError("Only the trusted main workflow may run repairs")
    if not os.environ.get("ACTIONS_ID_TOKEN_REQUEST_TOKEN") or not os.environ.get("OPENAI_API_KEY") or not os.environ.get("GITHUB_TOKEN"):
        raise RuntimeError("Missing runner secrets")
    if os.environ.get("ENABLE_ISOLATED_REPAIR") != "true":
        raise RuntimeError("Isolated execution is not enabled on this runner")
    agent.verify_isolated_runner()
    session = requests.Session()
    def identity():
        url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
        url += ("&" if "?" in url else "?") + urlencode({"audience": BASE})
        response = requests.get(url, headers={"Authorization": "Bearer " + os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"]}, timeout=15, allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError("GitHub identity issuance failed")
        return response.json()["value"]
    def call(action, data):
        response = session.post(f"{BASE}/{job}/{action}", json=data, headers={"Authorization": "Bearer " + identity()}, timeout=60, allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError("Recovery server rejected " + action)
        return response.json()
    with session:
        claim = call("claim", {"run_id": run_id})
        job = claim["job_id"]
        if not re.fullmatch(r"[0-9a-f]{48}", job):
            raise RuntimeError("Invalid claimed job")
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
                               "AUTO_MERGE": False, "AUTO_DEPLOY": False, "RUNNER_BUILTIN_TOKEN": True})
        try:
            agent.process_incident(incident_id, event, report)
        finally:
            settings.reset(marker)
        if final_status != "awaiting_review":
            raise RuntimeError("Repair not verified; inspect the authenticated dashboard")

if __name__ == "__main__":
    run()
