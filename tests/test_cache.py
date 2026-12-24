import sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.cache import tree_bytes,usage,eviction_candidates,evict_to_budget

class CacheTests(unittest.TestCase):
 def test_accounting(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'data.bin').write_bytes(b'x'*100)
   self.assertEqual(tree_bytes(root),100)
   self.assertEqual(usage(root,200)['remaining_budget_bytes'],100)
 def test_eviction_protects_playing_and_nearest(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);items={}
   for ident in ('A','B','C'):
    folder=root/ident;folder.mkdir();(folder/'file.ts').write_bytes(b'x'*100)
    items[ident]=SimpleNamespace(ident=ident,state='READY_FULL',folder=folder,segments=[1],bytes=100,prepared_seconds=2,complete=True)
   items['A'].state='PLAYING'
   removed=evict_to_budget(root,210,items,['B','C'],current='A')
   self.assertEqual(removed,['C'])
   self.assertTrue((root/'A').exists())
   self.assertTrue((root/'B').exists())
   self.assertEqual(items['C'].state,'EVICTED')
 def test_eviction_cannot_touch_partial(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);p=root/'x';p.mkdir();(p/'file').write_bytes(b'x'*100)
   item=SimpleNamespace(ident='x',state='READY_PARTIAL',folder=p,segments=[],bytes=100,prepared_seconds=2,complete=False)
   self.assertEqual(evict_to_budget(root,10,{'x':item},['x']),[])
   self.assertTrue(p.exists())
if __name__=='__main__':unittest.main()
