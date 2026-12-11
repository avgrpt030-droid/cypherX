import unittest,os
from unittest.mock import patch
from app.workers import config,run_job
from app.worker_context import get
class WorkerTest(unittest.TestCase):
 def test_binding(self):
  with patch.dict(os.environ,{'PROJECT_1_REPO':'a/b','PROJECT_1_GITHUB_TOKEN':'test'}):
   self.assertIsNone(config(1,'c/d'));self.assertIsNone(config(2,'a/b'));self.assertFalse(config(1,'a/b')['AUTO_MERGE'])
 def test_context(self):
  with patch('app.agent.process_incident') as p:
   p.side_effect=lambda *a:self.assertEqual(get('GITHUB_REPO','default'),'a/b')
   run_job(1,{}, {'GITHUB_REPO':'a/b'});self.assertEqual(get('GITHUB_REPO','default'),'default');p.assert_called_once()
