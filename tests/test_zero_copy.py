import sys, unittest, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.encoding import ffconcat_text,zero_copy_command
from pqms.incremental import encode_incrementally
import inspect
class ZeroCopyTests(unittest.TestCase):
    def test_concat(self):
        text=ffconcat_text(Path('/tmp/source.mkv'),[(0,3),(6,10)])
        self.assertEqual(text.count('file '),2)
        self.assertIn('inpoint 6.000000',text)
        self.assertIn('outpoint 10.000000',text)
    def test_command(self):
        cmd=zero_copy_command(Path('source.mkv'),Path('hls/index.m3u8'),25,Path('cuts.ffconcat'))
        self.assertIn('scale_vaapi=w=1920:h=1080:format=nv12',cmd)
        self.assertNotIn('hwdownload',str(cmd))
        self.assertEqual(cmd[cmd.index('-g')+1],'50')
    def test_wiring(self):
        self.assertIn('zero_copy',inspect.signature(encode_incrementally).parameters)
