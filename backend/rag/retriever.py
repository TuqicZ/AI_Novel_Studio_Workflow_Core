from __future__ import annotations
import re
from database.db import connect
class LexicalRetriever:
    def __init__(self,db_path): self.db=db_path
    def search(self,book_id,query,limit=8):
        terms=re.findall(r'[\u4e00-\u9fff]{2,}|[A-Za-z0-9_]+',query.lower())
        with connect(self.db) as c: rows=[dict(r) for r in c.execute('SELECT chapter_no,title,summary,content FROM chapters WHERE book_id=?',(book_id,))]
        scored=[]
        for r in rows:
            hay=(r['title']+' '+r['summary']+' '+r['content']).lower(); score=sum(hay.count(t) for t in terms)
            if score: scored.append((score,r))
        return [dict(score=s,chapter_no=r['chapter_no'],title=r['title'],summary=r['summary']) for s,r in sorted(scored,key=lambda x:x[0],reverse=True)[:limit]]
