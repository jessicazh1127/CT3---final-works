import json,sys,tempfile,threading,unittest,urllib.error,urllib.request
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"code"))
import model_io,prepare_books,server
class CorpusTests(unittest.TestCase):
 def test_cleaning(self):
  source='Header\n*** START OF THE PROJECT GUTENBERG EBOOK SAMPLE ***\nCredits\n\nThe hand moved\nthrough light. [Pg 12]\n\nLast words.\n\nNotes\nIgnore\n*** END OF THE PROJECT GUTENBERG EBOOK SAMPLE ***\nLicense'
  self.assertEqual(prepare_books.extract_body(source,dict(body_start='The hand moved',body_end='Notes')),['The hand moved through light.','Last words.'])
 def test_dream_edition_bounds_and_footnotes(self):
  text='*** START OF THE PROJECT GUTENBERG EBOOK SAMPLE ***\nFront matter\nFirst prose.\n\nFOOTNOTES:\n[Footnote 1: Citation.]\n\nCHAPTER II\n\nFinal prose.\n\nINDEX\nNames\n*** END OF THE PROJECT GUTENBERG EBOOK SAMPLE ***'
  paragraphs=prepare_books.extract_body(text,dict(body_start='First prose.',body_end_regex=r'^INDEX$',remove_chapter_footnotes=True))
  body=' '.join(paragraphs)
  self.assertIn('First prose.',body);self.assertIn('Final prose.',body)
  self.assertNotIn('Citation',body);self.assertNotIn('Names',body)
 def test_reject_webpage(self):
  with self.assertRaises(ValueError):prepare_books.extract_body('<html>Not a book</html>')
 def test_retrieval_whole_word(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'passages.jsonl';p.write_text(json.dumps(dict(text='A hand rests beside the window.',title='Fixture',author='Test',source_url='https://example.com'))+'\n')
   self.assertIn('hand',model_io.retrieve('hand',p)['excerpt'])
   with self.assertRaises(ValueError):model_io.retrieve('and',p)
 def test_letter_source_retrieval(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'passages.jsonl';p.write_text(json.dumps(dict(text='Soft cloth beside the window.',title='Fixture',author='Test',source_url='https://example.com'))+'\n')
   self.assertIn('Soft',model_io.retrieve_letter('S',p)['excerpt'])
   with self.assertRaises(ValueError):model_io.retrieve_letter('AB',p)
 def test_letter_continuation_preserves_word_boundary(self):
  self.assertEqual(model_io.display_sentence('source\nA quiet room.','source\nA','A',26),('A quiet room.',False))
  self.assertEqual(model_io.display_sentence('source\nShe waited.','source\nS','S',26),('She waited.',False))
 def test_source_and_opening_fit(self):
  chars=list('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ .,\n');passage=dict(excerpt='The hand was warm beside a quiet window, and the room was full of light.')
  prompt,source=model_io.prompt_for(passage,'I keep ',chars,64,'hand')
  self.assertLessEqual(len(prompt),64);self.assertIn('hand',source);self.assertTrue(prompt.endswith('\nI keep '))
 def test_late_match(self):
  text='a'*90+' hand '+'b'*90
  prompt,source=model_io.prompt_for(dict(excerpt=text),'I find ',list(set(text+'I find \n')),48,'hand')
  self.assertIn('hand',source);self.assertLessEqual(len(prompt),48)
 def test_first_sentence(self):
  prompt='Source includes a period.\nI keep '
  sentence,excerpt=model_io.display_sentence(prompt+'a space beside me. Then another sentence.',prompt,'I keep ',26)
  self.assertEqual(sentence,'I keep a space beside me.');self.assertFalse(excerpt)
 def test_excerpt(self):
  prompt='source\nI follow '
  sentence,excerpt=model_io.display_sentence(prompt+'one two three four',prompt,'I follow ',2)
  self.assertEqual(sentence,'I follow one two…');self.assertTrue(excerpt)
 def test_long_first_sentence_is_still_bounded(self):
  prompt='source\nI keep '
  result,excerpt=model_io.display_sentence(prompt+'one two three four five.',prompt,'I keep ',3)
  self.assertEqual(result,'I keep one two three…');self.assertTrue(excerpt)
 def test_empty(self):
  with self.assertRaises(ValueError):model_io.display_sentence('I keep ','I keep ','I keep ',26)
class HttpTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.httpd=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);cls.thread=threading.Thread(target=cls.httpd.serve_forever,daemon=True);cls.thread.start();cls.base='http://127.0.0.1:'+str(cls.httpd.server_port)
 @classmethod
 def tearDownClass(cls):cls.httpd.shutdown();cls.httpd.server_close()
 def test_json_endpoints(self):
  for endpoint,key in [('/api/config','materials'),('/api/sources','books'),('/api/status','model_ready')]:
   with urllib.request.urlopen(self.base+endpoint) as r:self.assertEqual(r.status,200);self.assertIn('application/json',r.headers['Content-Type']);self.assertIn(key,json.load(r))
 def test_missing_model_json(self):
  with patch.object(server,'model_directory',return_value=Path('/tmp/no-such-literary-model')):
   req=urllib.request.Request(self.base+'/api/reading',data=b'{"word":"hand","material":"coffee","action":"keep"}',headers={'Content-Type':'application/json'})
   with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
   self.assertEqual(error.exception.code,409);self.assertIn('not ready',json.loads(error.exception.read())['error'])
 def test_static(self):
  for path in ['/','/app.js','/core.mjs','/style.css']:
   with urllib.request.urlopen(self.base+path) as r:self.assertEqual(r.status,200);self.assertTrue(r.read())
 def test_unknown_json(self):
  req=urllib.request.Request(self.base+'/api/unknown',data=b'{}')
  with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
  self.assertEqual(error.exception.code,404);self.assertIn('error',json.loads(error.exception.read()))
if __name__=='__main__':unittest.main()
