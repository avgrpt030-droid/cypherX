from contextlib import asynccontextmanager
import hmac
import threading
from fastapi import Depends
lock = threading.Lock()
from fastapi import FastAPI, Header, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from typing import Optional
from .config import WEBHOOK_SECRET
from .db import init_db, create, update, all_incidents, one
from .projects import router as projects_router, init_projects
from . import remote_repair

from .portal import router, init_portal
from fastapi.staticfiles import StaticFiles
from pathlib import Path

@asynccontextmanager
async def lifespan(application):
    startup()
    start_worker()
    try:
        yield
    finally:
        stop_worker()

app = FastAPI(title="CypherX Autonomous Recovery Agent", version="7.0.0", lifespan=lifespan)

app.include_router(router)
app.include_router(projects_router)
app.include_router(remote_repair.router)
app.mount("/assets", StaticFiles(directory=Path(__file__).parent / "static"), name="assets")

class ErrorEvent(BaseModel):
    service: str = Field(default="unknown", max_length=200)
    endpoint: str = Field(max_length=500)
    error_message: str = Field(max_length=4000)
    stack_trace: str = Field(default="", max_length=12000)
    timestamp: Optional[str] = Field(default=None, max_length=100)
    severity: str = Field(default="high", max_length=40)

def startup():
    init_db()
    init_portal()
    init_projects()
    remote_repair.init_remote()

@app.get("/health")
def health():
    return {"status": "ok", "service": "cypherx-agent"}

@app.post("/webhook/error")
def receive_error(event: ErrorEvent, background: BackgroundTasks,
                  x_cypherx_secret: str = Header(default="")):
    if not WEBHOOK_SECRET or not hmac.compare_digest(x_cypherx_secret, WEBHOOK_SECRET):
        raise HTTPException(status_code=401, detail="Invalid CypherX webhook secret")
    payload = event.model_dump()
    import os
    from .db import db
    with db() as c:
        if not c.execute("SELECT id FROM organizations WHERE slug=?", (os.getenv("RECOVERY_ORG_SLUG", ""),)).fetchone():
            raise HTTPException(503, "Configure recovery organization first")
    if not lock.acquire(blocking=False):
        raise HTTPException(409, "Recovery already running")
    try:
        incident_id = create(payload)
        # Only the operator-configured organization owns this single recovery worker.
        import os
        from .db import db
        with db() as c:
            c.execute("UPDATE incidents SET org=(SELECT id FROM organizations WHERE slug=?) WHERE id=?", (os.getenv("RECOVERY_ORG_SLUG", ""), incident_id))
    except Exception:
        lock.release()
        raise
    def run():
        try:
            if remote_repair.enabled():
                remote_repair.dispatch(incident_id, payload)
            elif os.getenv("LOCAL_DEMO_RECOVERY", "false").lower() == "true":
                from .local_recovery import recover
                recover(incident_id, payload, update)
            else:
                from .agent import process_incident
                process_incident(incident_id, payload, update)
        except Exception as exc:
            update(incident_id, "stopped_error", deploy_result=type(exc).__name__)
        finally:
            lock.release()
    background.add_task(run)
    return {"accepted": True, "incident_id": incident_id, "status": "received"}

def authorize(x_cypherx_secret: str = Header(default="")):
    if not WEBHOOK_SECRET or not hmac.compare_digest(x_cypherx_secret, WEBHOOK_SECRET):
        raise HTTPException(401, "Unauthorized")

@app.get("/incidents", dependencies=[Depends(authorize)])
def incidents():
    return all_incidents()

@app.get("/incidents/{incident_id}", dependencies=[Depends(authorize)])
def incident(incident_id: int):
    result = one(incident_id)
    if not result:
        raise HTTPException(status_code=404, detail="Incident not found")
    return result

def start_worker():
    import os
    if os.getenv('ENABLE_PROJECT_WORKERS')=='true':
        from .workers import Worker
        app.state.worker=Worker(); app.state.worker.start()
def stop_worker():
    if hasattr(app.state,'worker'): app.state.worker.close(); del app.state.worker

@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response
