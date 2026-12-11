from .worker_context import get
import requests
from .config import GITHUB_TOKEN, GITHUB_REPO

API = "https://api.github.com"
HEADERS = {
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

def check_config():
    if not get("GITHUB_TOKEN", GITHUB_TOKEN) or not get('GITHUB_REPO', GITHUB_REPO) or "/" not in get('GITHUB_REPO', GITHUB_REPO):
        raise RuntimeError("Configure GITHUB_TOKEN and GITHUB_REPO in .env")

def request(method, path, **kwargs):
    check_config()
    r = requests.request(method, API + path, headers={**HEADERS, "Authorization": "Bearer " + get("GITHUB_TOKEN", GITHUB_TOKEN)}, timeout=30, **kwargs)
    if not r.ok:
        raise RuntimeError(f"GitHub API {r.status_code}: {r.text[:1000]}")
    return r.json() if r.content else {}

def repo_get(path, **kwargs):
    return request("GET", f"/repos/{get('GITHUB_REPO', GITHUB_REPO)}{path}", **kwargs)

def repo_write(method, path, **kwargs):
    return request(method, f"/repos/{get('GITHUB_REPO', GITHUB_REPO)}{path}", **kwargs)

def create_pr(branch, title, body):
    return repo_write("POST", "/pulls", json={
        "title": title, "head": branch, "base": get("GITHUB_BASE_BRANCH", "main"),
        "body": body, "draft": bool(get("RUNNER_BUILTIN_TOKEN", False))
    })

def get_check_runs(sha):
    return repo_get(f"/commits/{sha}/check-runs", params={"per_page": 100}).get("check_runs", [])

def merge_pr(number, sha):
    return repo_write("PUT", f"/pulls/{number}/merge", json={
        "sha": sha, "merge_method": "squash"
    })

def get_pr(number):
    return repo_get(f"/pulls/{number}")

def latest_commit():
    return repo_get(f"/commits/{__import__('os').getenv('GITHUB_BASE_BRANCH','main')}")

def create_branch_ref(branch, sha):
    return repo_write("POST", "/git/refs", json={"ref": f"refs/heads/{branch}", "sha": sha})

def push_file_update(branch, path, content, message):
    import base64
    current = repo_get(f"/contents/{path}", params={"ref": branch})
    encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
    return repo_write("PUT", f"/contents/{path}", json={
        "message": message, "content": encoded, "sha": current["sha"], "branch": branch
    })
