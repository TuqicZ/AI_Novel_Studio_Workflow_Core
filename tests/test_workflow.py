import json,tempfile,unittest
from pathlib import Path
from backend.workflow.chapter_parser import parse_chapters
from backend.workflow.importer import WorkflowImporter
class WorkflowTests(unittest.TestCase):
 def test_parser(self):
  c=parse_chapters('第一章 开始\n萧炎说道：你好。\n第二章 冲突\n黑影出现。'); self.assertEqual(len(c),2); self.assertEqual(c[0].number,1)
 def test_full_run(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d); (root/'config').mkdir(); (root/'database').mkdir(); (root/'story_bible').mkdir(); (root/'episodes').mkdir()
   (root/'config/settings.json').write_text(json.dumps({'encoding_candidates':['utf-8'],'workflow':{'max_summary_chars':200,'episode_chapters':2},'ollama':{'enabled':False}}),encoding='utf-8'); (root/'database/schema.sql').write_text((Path(__file__).parents[1]/'database/schema.sql').read_text(encoding='utf-8'),encoding='utf-8')
   p=root/'book.txt'; p.write_text('第一章 开始\n萧炎说道：神秘玉佩发光。\n第二章 战斗\n萧炎与林动战斗。',encoding='utf-8'); r=WorkflowImporter(root).run(p,episodes=1); self.assertEqual(r['chapters'],2); self.assertTrue(Path(r['story_bible']).exists())
   bible=json.loads(Path(r['story_bible']).read_text(encoding='utf-8')); self.assertEqual(len(bible['chapter_summaries']),2); self.assertEqual(bible['book']['source_encoding'],'utf-8')
   self.assertEqual(len(r['episodes']),1); episode=json.loads(Path(r['episodes'][0]).read_text(encoding='utf-8')); self.assertEqual(len(episode['scenes']),2); self.assertEqual(episode['book_id'],r['book_id']); self.assertEqual(episode['schema_version'],1)
   self.assertTrue(all(Path(output).is_relative_to(root) for output in [r['story_bible'],*r['episodes']]))
if __name__=='__main__': unittest.main()
