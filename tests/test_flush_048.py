import tempfile
import threading
import time
import unittest
from pathlib import Path
from pqms.core import Service, Item

class FlushTests(unittest.TestCase):
    def test_flush_clears_items_and_cache_but_not_configuration(self):
        with tempfile.TemporaryDirectory() as d:
            svc=Service(d,prepare_only=True,host_controlled=True)
            folder=Path(d)/'item_test';folder.mkdir()
            (folder/'part_000.ts').write_bytes(b'data')
            (svc.live_root/'seg_00000000.ts').write_bytes(b'data')
            with svc.lock:
                svc.items['test']=Item('test','https://www.youtube.com/watch?v=jRGrNDV2mKc')
                svc.order=['test']
                svc.live.append((0,2.0,False))
                svc.started=True
            result=svc.flush()
            self.assertTrue(result['ok'])
            self.assertFalse(folder.exists())
            self.assertFalse((svc.live_root/'seg_00000000.ts').exists())
            self.assertEqual(svc.order,[])
            self.assertEqual(svc.items,{})
            self.assertFalse(svc.started)
            self.assertTrue(svc.host_controlled)

    def test_flush_waits_for_cancelled_download(self):
        with tempfile.TemporaryDirectory() as d:
            svc=Service(d,prepare_only=True,host_controlled=True)
            started=threading.Event();ended=threading.Event()
            def fake_download(item,cancel):
                started.set()
                while not cancel.is_set():time.sleep(.01)
                ended.set()
                raise RuntimeError('cancelled')
            svc._download=fake_download
            svc.add('https://www.youtube.com/watch?v=jRGrNDV2mKc')
            self.assertTrue(started.wait(3))
            result=svc.flush(timeout=3)
            self.assertTrue(ended.is_set())
            self.assertTrue(result['ok'])
            self.assertEqual(svc.active_downloads,0)
            self.assertEqual(svc.items,{})
            self.assertEqual(svc.order,[])

if __name__=='__main__':unittest.main()
