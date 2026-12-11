import hashlib, secrets, time, hmac, os, re
from fastapi import APIRouter, HTTPException, Request, Response, Depends
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from pathlib import Path
router=APIRouter()
from .db import db
def init_portal():
    with db() as c:
        c.executescript('''CREATE TABLE IF NOT EXISTS organizations(id INTEGER PRIMARY KEY, name TEXT NOT NULL, slug TEXT UNIQUE NOT NULL);
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, org INTEGER NOT NULL, email TEXT NOT NULL, password TEXT NOT NULL, role TEXT NOT NULL, UNIQUE(org,email));
        CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, uid INTEGER NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS audit(org INTEGER, event TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);''')
        if 'org' not in [r[1] for r in c.execute('PRAGMA table_info(incidents)')]: c.execute('ALTER TABLE incidents ADD COLUMN org INTEGER')
        c.execute('CREATE INDEX IF NOT EXISTS incident_org ON incidents(org,id)')
def digest(p,s): return hashlib.scrypt(p.encode(),salt=bytes.fromhex(s),n=16384,r=8,p=1).hex()
def password(p):
    s=secrets.token_hex(16); return s+':'+digest(p,s)
def verify(p,v):
    s,d=v.split(':'); return hmac.compare_digest(digest(p,s),d)
def tokenhash(t): return hashlib.sha256(t.encode()).hexdigest()
class Login(BaseModel):
    slug:str=Field(min_length=2,max_length=60)
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=12,max_length=128)
class Register(Login):
    name:str=Field(min_length=2,max_length=100)
class Member(BaseModel):
    email:str=Field(min_length=3,max_length=254)
    password:str=Field(min_length=12,max_length=128)
def current(request:Request):
    with db() as c:
        r=c.execute('SELECT u.id,u.org,u.email,u.role,o.name,o.slug FROM sessions s JOIN users u ON u.id=s.uid JOIN organizations o ON o.id=u.org WHERE s.token=? AND s.expires>?',(tokenhash(request.cookies.get('cx_session','')),int(time.time()))).fetchone()
    if not r: raise HTTPException(401,'Sign in required')
    return dict(r)
def origin(request:Request):
    if request.headers.get('sec-fetch-site') not in (None,'same-origin','none'): raise HTTPException(403,'Cross-site request denied')
    if request.headers.get('origin') and request.headers['origin'] != os.getenv('PORTAL_ORIGIN',str(request.base_url).rstrip('/')): raise HTTPException(403,'Origin denied')
@router.get('/')
def home(): return FileResponse(Path(__file__).parent/'static/index.html')
@router.post('/api/register',dependencies=[Depends(origin)])
def register(x:Register,request:Request):
    throttle(request, "register", 5)
    slug=x.slug.lower().strip(); email=x.email.lower().strip()
    if not re.fullmatch('[a-z0-9-]{2,60}',slug) or '@' not in email: raise HTTPException(400,'Invalid organization slug or email')
    import sqlite3
    try:
        with db() as c:
            org=c.execute('INSERT INTO organizations(name,slug) VALUES(?,?)',(x.name,slug)).lastrowid
            c.execute('INSERT INTO users(org,email,password,role) VALUES(?,?,?,?)',(org,email,password(x.password),'admin'))
    except sqlite3.IntegrityError: raise HTTPException(409,'Organization already exists')
    return {'created':True}
@router.post('/api/login',dependencies=[Depends(origin)])
def login(x:Login,response:Response,request:Request):
    throttle(request, "login", 10)
    with db() as c:
        r=c.execute('SELECT u.* FROM users u JOIN organizations o ON o.id=u.org WHERE o.slug=? AND u.email=?',(x.slug.lower().strip(),x.email.lower().strip())).fetchone()
        if not r or not verify(x.password,r['password']): raise HTTPException(401,'Invalid credentials')
        t=secrets.token_urlsafe(32); c.execute('DELETE FROM sessions WHERE expires<=?',(int(time.time()),)); c.execute('INSERT INTO sessions VALUES(?,?,?)',(tokenhash(t),r['id'],int(time.time())+28800)); c.execute('INSERT INTO audit(org,event) VALUES(?,?)',(r['org'],'User signed in'))
    response.set_cookie('cx_session',t,httponly=True,samesite='strict',secure=os.getenv('PORTAL_SECURE_COOKIE','false').lower()=='true',max_age=28800)
    return {'ok':True}
@router.post('/api/logout',dependencies=[Depends(origin)])
def logout(request:Request,response:Response):
    with db() as c: c.execute('DELETE FROM sessions WHERE token=?',(tokenhash(request.cookies.get('cx_session','')),))
    response.delete_cookie('cx_session'); return {'ok':True}
@router.get('/api/me')
def me(u=Depends(current)): return u
@router.get('/api/incidents')
def incidents(u=Depends(current)):
    with db() as c: return [dict(r) for r in c.execute('SELECT * FROM incidents WHERE org=? ORDER BY id DESC LIMIT 200',(u['org'],))]
@router.get('/api/team')
def team(u=Depends(current)):
    if u['role']!='admin': raise HTTPException(403,'Admin required')
    with db() as c: return [dict(r) for r in c.execute('SELECT email,role FROM users WHERE org=?',(u['org'],))]
@router.post('/api/team',dependencies=[Depends(origin)])
def add(x:Member,u=Depends(current)):
    if u['role']!='admin': raise HTTPException(403,'Admin required')
    import sqlite3
    try:
        with db() as c: c.execute('INSERT INTO users(org,email,password,role) VALUES(?,?,?,?)',(u['org'],x.email.lower().strip(),password(x.password),'viewer'))
    except sqlite3.IntegrityError: raise HTTPException(409,'Member already exists')
    return {'ok':True}

from collections import defaultdict, deque
from threading import Lock
_attempts=defaultdict(deque)
_guard=Lock()
def throttle(request, action, limit):
    now=time.monotonic(); key=(request.client.host if request.client else 'unknown',action)
    with _guard:
        for k in list(_attempts):
            if not _attempts[k] or now-_attempts[k][-1]>60: del _attempts[k]
        q=_attempts[key]
        while q and now-q[0]>=60: q.popleft()
        if len(q)>=limit: raise HTTPException(429,'Too many attempts; retry in one minute')
        q.append(now)
class ChangePassword(BaseModel):
    old_password:str=Field(max_length=128)
    new_password:str=Field(min_length=12,max_length=128)
@router.post('/api/password',dependencies=[Depends(origin)])
def change_password(x:ChangePassword,u=Depends(current)):
    with db() as c:
        r=c.execute('SELECT password FROM users WHERE id=?',(u['id'],)).fetchone()
        if not verify(x.old_password,r['password']): raise HTTPException(403,'Incorrect password')
        c.execute('UPDATE users SET password=? WHERE id=?',(password(x.new_password),u['id']))
        c.execute('DELETE FROM sessions WHERE uid=?',(u['id'],))
    return {'ok':True}
