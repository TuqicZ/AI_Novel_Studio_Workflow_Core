from __future__ import annotations
import json, logging
from pathlib import Path
from ..workflow.chapter_parser import parse_chapters, decode_file
from database.db import connect, init_db, now
from .analyzer import LocalAnalyzer
from ..agents.qwen import QwenAgent
class WorkflowImporter:
    def __init__(self, root=None, settings=None):
        self.root=Path(root or Path(__file__).resolve().parents[2]); self.settings=settings or json.loads((self.root/'config/settings.json').read_text(encoding='utf-8')); self.log=logging.getLogger('workflow'); self.qwen=QwenAgent(self.settings,self.log); init_db(self.root/'database'/'studio.db')
    def run(self,input_path,book_name=None,author='',episodes=1,progress=None):
        def report(p,msg):
            if progress: progress(max(0,min(100,int(p))),msg)
        report(2,'正在读取并解码文件…')
        path=Path(input_path); text,enc=decode_file(path,self.settings.get('encoding_candidates',[]))
        report(6,'正在解析章节结构…')
        chapters=parse_chapters(text); name=book_name or path.stem; db=self.root/'database'/'studio.db'; analyzer=LocalAnalyzer()
        total=len(chapters); report(8,f'解析完成，共 {total} 章，开始分析…')
        with connect(db) as con:
            t=now(); cur=con.execute('INSERT INTO books(name,author,source_path,chapter_count,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?)',(name,author,str(path),len(chapters),'processing',t,t)); bid=cur.lastrowid
            con.commit()
            seen=set(); seq=1
            for idx,ch in enumerate(chapters):
                n=ch.number
                if n in seen or n<1:
                    while seq in seen: seq+=1
                    n=seq
                seen.add(n); ch.number=n
                base=10+int(82*idx/total) if total else 90
                report(base,f'正在分析第 {idx+1}/{total} 章：{ch.title or "无标题"}')
                s=analyzer.summary(ch,self.settings['workflow'].get('max_summary_chars',900))
                if self.settings.get('ollama',{}).get('enabled',True) and len(ch.content)>80:
                    report(base,f'正在调用 AI 概括第 {idx+1}/{total} 章…')
                    ai=self.qwen.complete_json('请概括以下小说章节，保留人物、冲突、关键线索：'+ch.content, '{"summary":"字符串"}')
                    if isinstance(ai,dict) and ai.get('summary'): s=str(ai['summary'])[:self.settings['workflow'].get('max_summary_chars',900)]
                con.execute('INSERT INTO chapters(book_id,chapter_no,title,content,summary,importance,created_at) VALUES(?,?,?,?,?,?,?)',(bid,n,ch.title,ch.content,s,min(1.0,len(ch.content)/2000),t))
                for person in analyzer.characters(ch):
                    old=con.execute('SELECT id,mentions FROM characters WHERE book_id=? AND name=?',(bid,person['name'])).fetchone()
                    if old: con.execute('UPDATE characters SET mentions=?,last_chapter=?,updated_at=? WHERE id=?',(old['mentions']+person['mentions'],ch.number,t,old['id']))
                    else: con.execute('INSERT INTO characters(book_id,name,description,first_chapter,last_chapter,mentions,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',(bid,person['name'],'待AI补充',ch.number,ch.number,person['mentions'],t,t))
                for e in analyzer.events(ch): con.execute('INSERT INTO events(book_id,chapter_no,title,description,importance,created_at) VALUES(?,?,?,?,?,?)',(bid,ch.number,e['title'],e['description'],e['importance'],t))
                for f in analyzer.foreshadows(ch): con.execute('INSERT INTO foreshadows(book_id,chapter_no,clue,payoff_hint,status,created_at) VALUES(?,?,?,?,?,?)',(bid,ch.number,f['clue'],f['payoff_hint'],f['status'],t))
                if (idx+1) % 10 == 0: con.commit()
            con.execute('UPDATE books SET status=?,updated_at=? WHERE id=?',('indexed',now(),bid))
        report(94,'正在生成 Story Bible…')
        bible=self.build_bible(bid,name,author,enc)
        report(97,'正在生成分集 JSON…')
        eps=self.build_episodes(bid,episodes)
        report(100,'全部完成')
        return {'book_id':bid,'book_name':name,'encoding':enc,'chapters':len(chapters),'characters':self._count('characters',bid),'events':self._count('events',bid),'foreshadows':self._count('foreshadows',bid),'story_bible':str(bible),'episodes':eps}
    def _count(self,table,bid):
        with connect(self.root/'database/studio.db') as c:return c.execute(f'SELECT COUNT(*) FROM {table} WHERE book_id=?',(bid,)).fetchone()[0]
    def build_bible(self,bid,name,author,enc):
        with connect(self.root/'database/studio.db') as c:
            chapters=[dict(r) for r in c.execute('SELECT chapter_no,title,summary FROM chapters WHERE book_id=? ORDER BY chapter_no',(bid,))]; chars=[dict(r) for r in c.execute('SELECT name,description,first_chapter,last_chapter,mentions FROM characters WHERE book_id=? ORDER BY mentions DESC',(bid,))]; events=[dict(r) for r in c.execute('SELECT chapter_no,title,description,importance FROM events WHERE book_id=? ORDER BY chapter_no',(bid,))]; fs=[dict(r) for r in c.execute('SELECT chapter_no,clue,payoff_hint,status FROM foreshadows WHERE book_id=?',(bid,))]
            bible={'book':{'id':bid,'name':name,'author':author,'source_encoding':enc},'characters':chars,'timeline':events,'foreshadows':fs,'chapter_summaries':chapters,'generated_by':'local-rule-engine','version':1}; c.execute('INSERT INTO story_bibles(book_id,content,version,created_at) VALUES(?,?,?,?)',(bid,json.dumps(bible,ensure_ascii=False,indent=2),1,now()))
        out=self.root/'story_bible'/f'book_{bid}.json'; out.parent.mkdir(exist_ok=True); out.write_text(json.dumps(bible,ensure_ascii=False,indent=2),encoding='utf-8'); return out
    def build_episodes(self,bid,count):
        outdir=self.root/'episodes'; outdir.mkdir(exist_ok=True); result=[]
        with connect(self.root/'database/studio.db') as c: chs=[dict(r) for r in c.execute('SELECT chapter_no,title,summary FROM chapters WHERE book_id=? ORDER BY chapter_no',(bid,))]; chars=[r['name'] for r in c.execute('SELECT name FROM characters WHERE book_id=? ORDER BY mentions DESC',(bid,))]
        size=self.settings['workflow'].get('episode_chapters',3)
        for i in range(count):
            subset=chs[i*size:(i+1)*size]
            if not subset: break
            ep={'schema_version':1,'episode':i+1,'book_id':bid,'title':subset[0]['title'],'duration_seconds':180,'characters':chars[:12],'scenes':[{'scene':j+1,'chapter_no':x['chapter_no'],'location':'待导演Agent确定','action':x['summary'],'dialogue':[],'video_provider':'comfyui'} for j,x in enumerate(subset)]}
            p=outdir/f'book_{bid}_EP{i+1:03d}.json'; p.write_text(json.dumps(ep,ensure_ascii=False,indent=2),encoding='utf-8'); result.append(str(p))
        return result
