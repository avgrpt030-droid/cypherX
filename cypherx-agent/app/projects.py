import hashlib, secrets, re, csv, io
from fastapi import APIRouter, Depends, HTTPException, Header, BackgroundTasks
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from .portal import current, origin
from .db import db, update
router=APIRouter()
def init_projects():
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, org INTEGER NOT NULL, name TEXT NOT NULL, repo TEXT NOT NULL, key_hash TEXT UNIQUE NOT NULL, UNIQUE(org,name));''')
        if 'project' not in [r[1] for r in c.execute('PRAGMA table_info(incidents)')]: c.execute('ALTER TABLE incidents ADD COLUMN project INTEGER')
def admin(u=Depends(current)):
    if u['role']!='admin': raise HTTPException(403,'Admin required')
    return u
class Project(BaseModel):
    name:str=Field(min_length=2,max_length=80)
    repo:str=Field(pattern=r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$',max_length=200)
class Event(BaseModel):
    endpoint:str=Field(max_length=500)
    error_message:str=Field(max_length=4000)
    stack_trace:str=Field(default='',max_length=12000)
@router.get('/api/projects')
def projects(u=Depends(current)):
    with db() as c: return [dict(r) for r in c.execute('SELECT id,name,repo FROM projects WHERE org=?',(u['org'],))]
@router.post('/api/projects',dependencies=[Depends(origin)])
def add(x:Project,u=Depends(admin)):
    import sqlite3
    key=secrets.token_urlsafe(32)
    try:
        with db() as c: i=c.execute('INSERT INTO projects(org,name,repo,key_hash) VALUES(?,?,?,?)',(u['org'],x.name,x.repo,hashlib.sha256(key.encode()).hexdigest())).lastrowid
    except sqlite3.IntegrityError: raise HTTPException(409,'Project already exists')
    return {'id':i,'webhook_key':key}
@router.post('/webhook/projects/{pid}')
def ingest(pid:int,x:Event,x_cypherx_secret:str=Header(default='')):
    with db() as c:
        p=c.execute('SELECT * FROM projects WHERE id=? AND key_hash=?',(pid,hashlib.sha256(x_cypherx_secret.encode()).hexdigest())).fetchone()
        if not p: raise HTTPException(401,'Invalid project credentials')
        c.execute('BEGIN IMMEDIATE')
        existing=c.execute("SELECT id FROM incidents WHERE project=? AND endpoint=? AND error_message=? AND status='awaiting_operator'",(pid,x.endpoint,x.error_message)).fetchone()
        if existing:return {'incident_id':existing['id'],'duplicate':True}
        i=c.execute('INSERT INTO incidents(org,project,status,endpoint,error_message,detail) VALUES(?,?,?,?,?,?)',(p['org'],pid,'awaiting_operator',x.endpoint,x.error_message,x.model_dump_json())).lastrowid
        c.execute('INSERT INTO timeline(incident_id,status) VALUES(?,?)',(i,'awaiting_operator'))
    return {'incident_id':i,'status':'awaiting_operator'}
@router.get('/api/timeline/{i}')
def timeline(i:int,u=Depends(current)):
    with db() as c:
        if not c.execute('SELECT id FROM incidents WHERE id=? AND org=?',(i,u['org'])).fetchone():raise HTTPException(404,'Incident not found')
        return [dict(r) for r in c.execute('SELECT status,at FROM timeline WHERE incident_id=? ORDER BY rowid',(i,))]
@router.get('/api/report')
def report(u=Depends(current)):
    out=io.StringIO(); w=csv.writer(out); w.writerow(['id','created_at','status','endpoint','error'])
    with db() as c:
        for r in c.execute('SELECT id,created_at,status,endpoint,error_message FROM incidents WHERE org=?',(u['org'],)):
            w.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')) else v for v in r])
    return StreamingResponse(iter([out.getvalue()]),media_type='text/csv',headers={'Content-Disposition':'attachment; filename=cypherx-incidents.csv'})

@router.get('/api/analytics')
def analytics(u=Depends(current)):
    with db() as c:
        counts={r[0]:r[1] for r in c.execute('SELECT status,count(*) FROM incidents WHERE org=? GROUP BY status',(u['org'],))}
        mttr=c.execute("SELECT avg((julianday(t.at)-julianday(i.created_at))*86400) FROM incidents i JOIN timeline t ON t.incident_id=i.id AND t.status='recovered' WHERE i.org=? AND i.status='recovered'",(u['org'],)).fetchone()[0]
    return {'counts':counts,'total':sum(counts.values()),'mean_recovery_seconds':mttr}
