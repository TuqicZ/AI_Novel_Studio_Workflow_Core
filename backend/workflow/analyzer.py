from __future__ import annotations
import re
from collections import Counter
from .chapter_parser import Chapter
class LocalAnalyzer:
    STOP=set('我们你们他们她们自己这个那个什么因为所以但是然后没有一个可以已经正在只是以及如果还有不是就是说道问道看着发现知道起来之后这里那里'.split())
    def summary(self, ch:Chapter, max_chars=900):
        text=re.sub(r'\s+',' ',ch.content).strip()
        if len(text)<=max_chars:return text
        sentences=re.split(r'(?<=[。！？!?])',text); scored=sorted(enumerate(sentences),key=lambda x:(len(re.findall(r'战|死|杀|突破|秘密|发现|决定|危机|宝物|约定',x[1])), -x[0]),reverse=True)
        keep={0,len(sentences)-1}; keep.update(i for i,_ in scored[:4]); return ''.join(sentences[i] for i in sorted(keep))[:max_chars]
    def characters(self, ch:Chapter):
        found=[]
        for pat in [r'([\u4e00-\u9fff]{2,4})(?=(?:说道|问道|喊道|冷笑|点头|看着|出现))',r'([\u4e00-\u9fff]{2,4})(?=[：:])']: found += re.findall(pat,ch.content)
        c=Counter(n for n in found if n not in self.STOP); return [{'name':n,'mentions':cnt} for n,cnt in c.items() if len(n)>=2]
    def events(self,ch:Chapter):
        hits=re.findall(r'[^。！？!?]{0,45}(?:战斗|冲突|突破|相遇|逃亡|发现|死亡|结盟|背叛|获得|进入|离开)[^。！？!?]{0,80}',ch.content); return [{'title':h[:28] or ch.title,'description':h.strip(),'importance':min(1.0,0.35+len(h)/160)} for h in hits[:8]]
    def foreshadows(self,ch:Chapter):
        hits=re.findall(r'[^。！？!?]{0,35}(?:秘密|神秘|古老|传说|未知|令牌|玉佩|戒指|黑影|声音)[^。！？!?]{0,65}',ch.content); return [{'clue':h.strip(),'payoff_hint':'待后续章节验证','status':'open'} for h in hits[:6]]
