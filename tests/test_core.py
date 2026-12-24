import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.core import video_id,diagnose
from pqms.encoding import fps_of,retained_ranges,has_cuts,encode_command,video_filter
class Tests(unittest.TestCase):
 def test_url(self):
  self.assertEqual(video_id('https://www.youtube.com/watch?v=jRGrNDV2mKc'),'jRGrNDV2mKc')
  with self.assertRaises(ValueError):video_id('http://evil.com/watch?v=jRGrNDV2mKc')
 def test_fps(self):
  self.assertAlmostEqual(fps_of({'avg_frame_rate':'24000/1001'}),23.976,places=2)
 def test_ranges(self):
  c=[{'category':'sponsor','start_time':2,'end_time':5},{'category':'sponsor','start_time':4,'end_time':7}]
  self.assertEqual(retained_ranges(10,c,{'sponsor'}),[(0,2.),(7.,10)])
  self.assertFalse(has_cuts([(0,10)],10))
 def test_gop(self):
  cmd=encode_command(Path('input.mp4'),Path('out/index.m3u8'),[],10,24,'h264_qsv')
  self.assertEqual(cmd[cmd.index('-g')+1],'48')
  self.assertIn('expr:gte(t,n_forced*2)',cmd)
 def test_diagnostics(self):
  d=diagnose([(Path('part_000.ts'),2),(Path('part_001.ts'),6.5)])
  self.assertEqual(d['over_4s'],1)
if __name__=='__main__':unittest.main()

class HlsValidationTests(unittest.TestCase):
 def test_reject_long_segment(self):
  import tempfile
  from pqms.encoding import validate_hls
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'index.m3u8'
   p.write_text('#EXTM3U\n#EXTINF:246.88,\npart_00000.ts\n')
   with self.assertRaisesRegex(ValueError,'too long'):validate_hls(p)
   p.write_text('#EXTM3U\n#EXTINF:2.0,\npart_00000.ts\n#EXTINF:1.8,\npart_00001.ts\n')
   self.assertEqual(validate_hls(p)['over_4s'],0)
