"""Bounded durable queue; project credentials are operator-managed environment secrets."""
import os, json, threading, time, logging
from concurrent.futures import ThreadPoolExecutor
from .db import db, update
from .worker_context import settings

def config(pid, repo):
    # Operator explicitly binds a token to the registered repository.
    prefix=f'PROJECT_{pid}_'
    token=os.getenv(prefix+'GITHUB_TOKEN','')
    if not token or os.getenv(prefix+'REPO') != repo: return None
    return dict(GITHUB_TOKEN=token,GITHUB_REPO=repo,GITHUB_BASE_BRANCH='main',AUTO_MERGE=False,AUTO_DEPLOY=False)

def run_job(i,event,cfg):
    marker=settings.set(cfg)
    try:
        from .agent import process_incident
        process_incident(i,event,update)
    except Exception as e:
        update(i,'stopped_error',deploy_result=type(e).__name__)
    finally: settings.reset(marker)

class Worker:
    def __init__(self):
        self.stop=threading.Event(); self.pool=ThreadPoolExecutor(max_workers=2); self.active={}; self.thread=threading.Thread(target=self.loop,daemon=True)
    def start(self):
        # Single worker instance only. Interrupted repairs require human review,
        # rather than blindly repeating a possibly completed external action.
        with db() as c:
            rows=c.execute("SELECT id FROM incidents WHERE project IS NOT NULL AND status IN ('queued_repair','cloning_target_repo','ai_root_cause_and_patch','testing_in_isolated_docker','creating_github_pr','waiting_for_github_ci','github_ci_passed','merged_deploying')").fetchall()
            for r in rows:
                c.execute("UPDATE incidents SET status='interrupted_review' WHERE id=?",(r['id'],))
                c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,'interrupted_review')",(r['id'],))
        self.thread.start()
    def close(self): self.stop.set(); self.thread.join(); self.pool.shutdown(wait=True)
    def tick(self):
        self.active={k:v for k,v in self.active.items() if not v.done()}
        if len(self.active)>=2:return
        with db() as c:
            rows=c.execute("SELECT i.id,i.detail,p.id pid,p.repo FROM incidents i JOIN projects p ON p.id=i.project AND p.org=i.org WHERE i.status='awaiting_operator' ORDER BY i.id").fetchall()
        for r in rows:
            if len(self.active)>=2:break
            if r['repo'] in self.active:continue
            cfg=config(r['pid'],r['repo'])
            if not cfg:continue
            with db() as c:
                n=c.execute("UPDATE incidents SET status='queued_repair' WHERE id=? AND status='awaiting_operator'",(r['id'],)).rowcount
                if n:c.execute("INSERT INTO timeline(incident_id,status) VALUES(?,'queued_repair')",(r['id'],))
            if n:self.active[r['repo']]=self.pool.submit(run_job,r['id'],json.loads(r['detail']),cfg)
    def loop(self):
        while not self.stop.is_set():
            try:self.tick()
            except Exception: logging.getLogger(__name__).exception("Worker polling failed")
            self.stop.wait(3)
