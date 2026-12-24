import unittest
from pqms.cookies import needs_auth
class BotAuthTests(unittest.TestCase):
 def test_spellings(self):
  for phrase in ('Sign in to confirm you are not a bot','Sign in to confirm you\'re not a bot','Sign in to confirm you’re not a bot'):
   with self.subTest(phrase=phrase):self.assertTrue(needs_auth('ERROR: [youtube] '+phrase))
 def test_unrelated(self):
  for phrase in ('HTTP 429','Requested format is not available','Video unavailable'):
   self.assertFalse(needs_auth(phrase))
