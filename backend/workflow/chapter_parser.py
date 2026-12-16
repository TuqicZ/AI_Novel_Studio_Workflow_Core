from __future__ import annotations
import re
from dataclasses import dataclass
@dataclass
class Chapter:
    number:int; title:str; content:str
HEADING=re.compile(r"^\s*(?:第\s*[0-9零一二三四五六七八九十百千万两]+\s*[章节回部卷篇集]|Chapter\s+\d+|[0-9]+[、.．])[^\n]*",re.I|re.M)
def parse_chapters(text:str)->list[Chapter]:
    """Split recognized headings, falling back to paragraph blocks when none match.

    Text before the first recognized heading is not emitted as a chapter.
    Arabic digits in titles determine numbers; other titles use encounter order.
    """
    text=text.replace('\r\n','\n').replace('\r','\n').strip()
    matches=list(HEADING.finditer(text))
    if not matches:
        blocks=[b.strip() for b in re.split(r'\n\s*\n+',text) if b.strip()]
        return [Chapter(i+1,f'第{i+1}章',b) for i,b in enumerate(blocks)] or [Chapter(1,'正文',text)]
    out=[]
    for i,m in enumerate(matches):
        title=m.group(0).strip(); start=m.end(); end=matches[i+1].start() if i+1<len(matches) else len(text)
        body=text[start:end].strip(); num_match=re.search(r'(\d+)',title)
        number=int(num_match.group(1)) if num_match else i+1
        out.append(Chapter(number,title,body))
    return out
def decode_file(path, candidates=('utf-8-sig','utf-8','gb18030','big5')):
    """Try encodings in order, then use lossy UTF-8 and report that fallback explicitly."""
    with open(path,'rb') as f:
        raw=f.read()
    for enc in candidates:
        try:return raw.decode(enc),enc
        except UnicodeDecodeError:continue
    return raw.decode('utf-8','replace'),'utf-8-replace'
