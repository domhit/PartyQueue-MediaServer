import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.core import Service,Item
class ReplayStatusTests(unittest.TestCase):
 def test_replay_requeues_played_item(self):
  with tempfile.TemporaryDirectory() as d:
   s=Service(d,prepare_only=True)
   url='https://www.youtube.com/watch?v=jRGrNDV2mKc'
   s.items['jRGrNDV2mKc']=Item('jRGrNDV2mKc',url,state='PLAYED')
   s.add(url)
   self.assertEqual(s.items['jRGrNDV2mKc'].state,'PENDING')
   self.assertIn('jRGrNDV2mKc',s.order)
   s.running=False
 def test_status_prunes_old_terminal_only(self):
  with tempfile.TemporaryDirectory() as d:
   s=Service(d,prepare_only=True)
   for i in range(55):s.items[str(i)]=Item(str(i),'https://example.invalid',state='PLAYED')
   s.items['bad']=Item('bad','',state='UNAVAILABLE')
   s.items['ready']=Item('ready','',state='READY_FULL')
   items=s.status()['items']
   self.assertEqual(sum(x['state']=='PLAYED' for x in items.values()),40)
   self.assertIn('bad',items);self.assertIn('ready',items)
   s.running=False
