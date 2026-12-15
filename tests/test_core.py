import sys
from pathlib import Path
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.core import video_id,keep_ranges,parse_segments
from pqms.smartcut import plan_parts
from pqms.diagnostics import inspect_hls

class CoreTests(unittest.TestCase):
    def test_video_id(self):
        self.assertEqual(video_id('https://www.youtube.com/watch?v=jRGrNDV2mKc'),'jRGrNDV2mKc')
        with self.assertRaises(ValueError):video_id('http://example.com/watch?v=jRGrNDV2mKc')
    def test_null_chapters(self):
        self.assertEqual(keep_ranges(20,None,{'sponsor'}),[(0.,20.)])
    def test_merged_ranges(self):
        c=[{'category':'sponsor','start_time':2,'end_time':5},{'category':'sponsor','start_time':4,'end_time':7}]
        self.assertEqual(keep_ranges(10,c,{'sponsor'}),[(0.,2.),(7.,10.)])
    def test_smartcut_plan(self):
        p=plan_parts([(0,9.2),(11.3,20)],[0,2,4,6,8,10,12,14,16,18,20])
        self.assertTrue(any(e for _,_,e in p));self.assertTrue(any(not e for _,_,e in p))
    def test_diagnostics(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            (folder/'part_00000.ts').write_bytes(b'test')
            (folder/'part_00001.ts').write_bytes(b'test')
            pl=folder/'index.m3u8'
            pl.write_text('#EXTM3U\n#EXTINF:2.0,\npart_00000.ts\n#EXTINF:6.5,\npart_00001.ts\n')
            class Fake:
                returncode=0
                stdout='{"packets":[]}'
                stderr=''
            with patch('pqms.diagnostics.subprocess.run',return_value=Fake()):
                data=inspect_hls(pl,label='test')
            self.assertEqual(data['segments'],2)
            self.assertEqual(data['over_4s'],1)
            self.assertEqual(data['max_seconds'],6.5)

if __name__=='__main__':unittest.main()
