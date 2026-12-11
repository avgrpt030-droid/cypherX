import unittest,tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from app.main import app
from app import db,portal
class PortalTest(unittest.TestCase):
 def test_isolation(self):
  with tempfile.TemporaryDirectory() as d:
   db.DB_PATH=Path(d)/'test.sqlite'; portal._attempts.clear()
   with TestClient(app) as a, TestClient(app) as b:
    for c,slug in [(a,'alpha'),(b,'beta')]:
     x=dict(slug=slug,email='test@example.com',password='long-password-123',name=slug)
     self.assertEqual(c.post('/api/register',json=x).status_code,200)
     self.assertEqual(c.post('/api/login',json=x).status_code,200)
    p=a.post('/api/projects',json={'name':'Checkout','repo':'owner/repo'}).json(); self.assertIn('webhook_key',p)
    self.assertEqual(b.get('/api/projects').json(),[])
    url='/webhook/projects/'+str(p['id']); event={'endpoint':'/checkout','error_message':'test error'}
    self.assertEqual(a.post(url,json=event).status_code,401)
    h={'X-CypherX-Secret':p['webhook_key']}; i=a.post(url,json=event,headers=h).json()['incident_id']
    self.assertTrue(a.post(url,json=event,headers=h).json()['duplicate'])
    self.assertEqual(len(a.get('/api/incidents').json()),1);self.assertEqual(b.get('/api/incidents').json(),[])
    self.assertEqual(b.get(f'/api/timeline/{i}').status_code,404)
    self.assertIn('test error',a.get('/api/report').text);self.assertNotIn('test error',b.get('/api/report').text)
    self.assertEqual(a.post('/api/password',json={'old_password':'long-password-123','new_password':'new-password-123'}).status_code,200)
    self.assertEqual(a.get('/api/me').status_code,401)
