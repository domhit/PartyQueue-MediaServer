import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.encoding import encode_command, video_filter
class HardwareDecodeTests(unittest.TestCase):
    def test_no_cuts(self):
        cmd=encode_command(Path('in.mkv'),Path('out/index.m3u8'),[],10,25,'h264_vaapi','vaapi')
        self.assertIn('-hwaccel_output_format',cmd)
        graph=cmd[cmd.index('-filter_complex')+1]
        self.assertIn('hwdownload,format=nv12',graph)
        self.assertIn('hwupload',graph)
    def test_cuts(self):
        graph=video_filter([(0,2),(4,8)],10,25,'vaapi')
        self.assertIn('split=2[vsrc0][vsrc1]',graph)
        self.assertIn('[vsrc1]trim=',graph)
    def test_reject_mixed_encoder(self):
        with self.assertRaises(ValueError):
            encode_command(Path('in'),Path('out/index.m3u8'),[],10,25,'libx264','vaapi')

    def test_incremental_accepts_decode_mode(self):
        import inspect
        from pqms.incremental import encode_incrementally
        self.assertIn('decode_mode',inspect.signature(encode_incrementally).parameters)
