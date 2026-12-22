import tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from pqms.cookies import CookieManager,needs_auth,valid_format

COOKIE=b'# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t1893456000\tSID\tvalue\n'
class CookieTests(unittest.TestCase):
 def test_classification(self):
  self.assertTrue(needs_auth('ERROR: Sign in to confirm your age'))
  self.assertFalse(needs_auth('ERROR: HTTP 429'))
  self.assertFalse(needs_auth('ERROR: Requested format is not available'))
 def test_validation(self):
  self.assertTrue(valid_format(COOKIE))
  self.assertFalse(valid_format(b'hello'))
  self.assertFalse(valid_format(b'\x00'))
 def test_upload_preserves_old_on_failed_auth(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'cookies.txt';path.write_bytes(COOKIE)
   def fail(*a,**k):return SimpleNamespace(returncode=1,stderr='Sign in to confirm your age',stdout='')
   mgr=CookieManager(path,runner=fail,start=False)
   with self.assertRaises(ValueError):mgr.upload(COOKIE)
   self.assertEqual(path.read_bytes(),COOKIE)
 def test_successful_check(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'cookies.txt';path.write_bytes(COOKIE)
   def success(*a,**k):return SimpleNamespace(returncode=0,stderr='WARNING: age-restricted video',stdout='formats')
   mgr=CookieManager(path,runner=success,start=False)
   self.assertEqual(mgr.check()['state'],'VALID')
if __name__=='__main__':unittest.main()
