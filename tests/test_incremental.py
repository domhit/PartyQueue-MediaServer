import sys,unittest,tempfile,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.incremental import completed_segments,encode_incrementally

class IncrementalTests(unittest.TestCase):
 def test_completed_playlist(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'part_00000.ts').write_bytes(b'data')
   (p/'index.m3u8').write_text('#EXTM3U\n#EXTINF:2.0,\npart_00000.ts\n#EXTINF:2.0,\npart_00001.ts\n')
   self.assertEqual(len(completed_segments(p/'index.m3u8')),1)
 def test_real_ffmpeg_partial(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);src=p/'source.mp4'
   subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',
                   '-f','lavfi','-i','testsrc2=size=320x180:rate=24:duration=12',
                   '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=12',
                   '-c:v','libx264','-preset','ultrafast','-c:a','aac','-shortest',str(src)],check=True)
   progress=[]
   result=encode_incrementally(src,p/'hls/index.m3u8',12,[],'software',p/'work',
                               lambda segs,done:progress.append((len(segs),done)),min_ready=2,poll_interval=.05)
   self.assertEqual(result['segment_validation']['over_4s'],0)
   self.assertTrue(progress[-1][1])
   self.assertGreater(progress[-1][0],1)
if __name__=='__main__':unittest.main()
