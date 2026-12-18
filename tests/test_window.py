import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from pqms.core import intersect_window,cut_boundaries
from pqms.cli import parse_test_window
class WindowTests(unittest.TestCase):
    def test_ltt(self):
        excluded=[(381.41,399.26),(401.72,409.58),(412.72,417.07),(434.07,440.14)]
        ranges=[];start=0
        for a,b in excluded:
            ranges.append((start,a));start=b
        ranges.append((start,971))
        result=intersect_window(ranges,(360,450),971)
        self.assertEqual(len(result),5)
        self.assertAlmostEqual(sum(b-a for a,b in result),53.87,places=2)
        self.assertAlmostEqual(cut_boundaries(result)[-1]['output_end'],53.87,places=2)
    def test_micro(self):
        r=intersect_window([(0,281.43),(281.64,1000)],(271.43,291.64),1000)
        self.assertAlmostEqual(sum(b-a for a,b in r),20.0)
    def test_no_sponsor(self):
        self.assertEqual(intersect_window([], (10,20),100),[(10,20)])
    def test_invalid(self):
        for value in ('x:y','20:10','-1:5','nan:20'):
            with self.assertRaises(Exception):parse_test_window(value)
        with self.assertRaises(ValueError):intersect_window([(0,100)],(50,101),100)
