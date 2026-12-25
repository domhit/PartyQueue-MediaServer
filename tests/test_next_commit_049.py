import tempfile,unittest
from pqms.core import Service,Item
class NextCommitTests(unittest.TestCase):
 def test_commit_cancel_skip_flush(self):
  with tempfile.TemporaryDirectory() as d:
   s=Service(d,prepare_only=True,host_controlled=True)
   a=Item('A','url',state='PLAYING');b=Item('B','url',state='READY_FULL',complete=True,segments=[('dummy',2)])
   with s.lock:s.items.update(A=a,B=b);s.current='A'
   self.assertEqual(s.commit_next('A','B')['next'],'B')
   self.assertEqual(s.status()['committed_next'],'B')
   s.cancel_next();self.assertIsNone(s.status()['committed_next'])
   s.commit_next('A','B');s.skip('A');self.assertIsNone(s.status()['committed_next'])
   with s.lock:s.current=None
   self.assertTrue(s.flush()['ok'])
   self.assertIsNone(s.status()['committed_next'])
 def test_unready_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   s=Service(d,prepare_only=True,host_controlled=True)
   with s.lock:s.items['B']=Item('B','url',state='READY_PARTIAL');s.current='A'
   with self.assertRaises(ValueError):s.commit_next('A','B')
