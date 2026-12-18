import sys,unittest,tempfile,inspect
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.core import Service,intersect_window
from pqms.cli import parse_window
from pqms.incremental import encode_incrementally
class PrepareTests(unittest.TestCase):
    def test_no_playback_thread(self):
        with tempfile.TemporaryDirectory() as d:
            s=Service(d,prepare_only=True)
            self.assertTrue(s.prepare_only)
            self.assertFalse(s.started)
            s.running=False
    def test_window(self):
        self.assertEqual(intersect_window([(0,381),(400,500)],(360,450),1000),[(360,381),(400,450)])
        self.assertEqual(parse_window('360:450'),(360,450))
    def test_incremental_signature(self):
        self.assertIn('zero_copy',inspect.signature(encode_incrementally).parameters)
