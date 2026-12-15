import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from pqms.core import keep_ranges, safe_url, yt_id, parse_hls

class CoreTests(unittest.TestCase):
    def test_urls(self):
        url = 'https://www.youtube.com/watch?v=jRGrNDV2mKc'
        self.assertTrue(safe_url(url))
        self.assertEqual(yt_id(url), 'jRGrNDV2mKc')
        self.assertFalse(safe_url('http://www.youtube.com/watch?v=jRGrNDV2mKc'))
        self.assertFalse(safe_url('https://evil.example/watch?v=jRGrNDV2mKc'))
    def test_sponsor_ranges(self):
        chapters = [{'category':'sponsor','start_time':10,'end_time':20},
                    {'category':'sponsor','start_time':19,'end_time':25},
                    {'category':'other','start_time':40,'end_time':50}]
        self.assertEqual(keep_ranges(60, chapters, {'sponsor'}), [(0.,10.),(25.,60.)])
    def test_no_sponsor(self):
        self.assertEqual(keep_ranges(30, [], {'sponsor'}), [(0.,30.)])

if __name__ == '__main__':
    unittest.main()

class PlaylistTests(unittest.TestCase):
    def test_discontinuity_sequence_after_window_slide(self):
        import tempfile
        from pqms.core import Service
        with tempfile.TemporaryDirectory() as tmp:
            s = Service(Path(tmp), window=8)
            s.running = False
            with s.lock:
                s.live.extend([(0, 2., False), (1, 2., True), (2, 2., False)])
                s.segment_id = 3
            text = s.playlist().decode()
            self.assertIn('#EXT-X-DISCONTINUITY\n', text)
            self.assertIn('#EXT-X-MEDIA-SEQUENCE:0', text)
            self.assertIn('seg_00000002.ts', text)

class SmartCutTests(unittest.TestCase):
    def test_plan_parts(self):
        from pqms.smartcut import plan_parts
        p = plan_parts([(0, 9.2), (11.3, 20)], [0,2,4,6,8,10,12,14,16,18,20])
        self.assertTrue(any(not encoded for _,_,encoded in p))
        self.assertTrue(any(encoded for _,_,encoded in p))
        self.assertAlmostEqual(sum(b-a for a,b,_ in p), 17.9)
