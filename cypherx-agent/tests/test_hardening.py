import tempfile
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import db, portal
from app.workers import Worker

def test_headers_and_cross_origin():
    with tempfile.TemporaryDirectory() as d, patch.object(db,'DB_PATH',Path(d)/'db'):
        with TestClient(app) as c:
            assert c.get('/health').headers['x-frame-options']=='DENY'
            assert c.get('/api/me').headers['cache-control']=='no-store'
            assert c.post('/api/logout',headers={'origin':'https://evil.example'}).status_code==403

def test_interrupted_worker_requires_review():
    with tempfile.TemporaryDirectory() as d, patch.object(db,'DB_PATH',Path(d)/'db'):
        with TestClient(app):
            with db.db() as c:
                i=c.execute("INSERT INTO incidents(status,project) VALUES('creating_github_pr',1)").lastrowid
            w=Worker()
            with patch.object(w.thread,'start'):
                w.start()
            assert db.one(i)['status']=='interrupted_review'
            w.pool.shutdown()
