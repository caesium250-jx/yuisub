"""Import a translation draft without changing source text or cue timings."""
from bisect import bisect_left, bisect_right
from pathlib import Path

from .storage import decode, read


def load(path):
    path=Path(path)
    if path.suffix.lower()=='.txt':
        text,encoding=decode(path.read_bytes())
        lines=text.splitlines()
        while lines and not lines[-1].strip():lines.pop()
        return tuple(lines),None,encoding
    data=read(path)
    rows=data['rows']
    return tuple(r.dst or r.src for r in rows),rows,data['info']['enc']


def plan(base,texts,translated=None,method='order'):
    """Return {base row: draft text} and a count of differing SRT time ranges."""
    if not base:raise ValueError('请先打开原字幕')
    if not texts:raise ValueError('译文文件没有可用内容')
    if method=='order':
        pairs={i:texts[i] for i in range(min(len(base),len(texts)))}
        mismatch=sum((a.start,a.end)!=(b.start,b.end) for a,b in zip(base,translated or ()))
        return pairs,mismatch
    if method!='time' or translated is None:raise ValueError('时间码匹配只适用于字幕文件')
    ordered=sorted(enumerate(translated),key=lambda item:item[1].start)
    starts=[r.start for _,r in ordered]
    used=set();pairs={}
    for i,cue in enumerate(base):
        lo=bisect_left(starts,max(0,cue.start-1500))
        hi=bisect_right(starts,cue.end)
        candidates=[]
        for j in range(lo,hi):
            original,r=ordered[j]
            if original in used:continue
            overlap=max(0,min(cue.end,r.end)-max(cue.start,r.start))
            if overlap<min(cue.end-cue.start,r.end-r.start)//2:continue
            candidates.append((overlap,-abs(cue.start-r.start),original))
        if candidates:
            _,_,j=max(candidates)
            used.add(j);pairs[i]=texts[j]
    return pairs,0
