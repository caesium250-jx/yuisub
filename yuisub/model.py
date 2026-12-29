from dataclasses import dataclass, field, replace
from bisect import bisect_left, bisect_right
from uuid import uuid4
import re
from PySide6.QtCore import QAbstractTableModel, Qt, QModelIndex, Signal
from PySide6.QtGui import QColor
from .styling import plain

REVIEW_MARKS=('未校对','已校对','有疑问')

def clock(ms,sep='.'):
    h,r=divmod(max(0,int(ms)),3600000)
    m,r=divmod(r,60000)
    return f'{h:02}:{m:02}:{r//1000:02}{sep}{r%1000:03}'

def milliseconds(s):
    m=re.fullmatch(r'(?:(?:(\d+):)?(\d+):)?(\d+)(?:[.,](\d{1,6}))?',s.strip())
    if not m:raise ValueError('请输入 时:分:秒.毫秒 或秒数')
    h,mi,se,d=m.groups('0')
    if int(mi)>59 or (':' in s and int(se)>59):raise ValueError('分、秒超出范围')
    return (int(h)*3600+int(mi)*60+int(se))*1000+int(d[:3].ljust(3,'0'))

@dataclass(frozen=True, slots=True)
class Cue:
    start:int
    end:int
    src:str=''
    dst:str=''
    style:str='Default'
    actor:str=''
    note:str=REVIEW_MARKS[0]
    track:int=1
    timing:bool=False
    locked:bool=False
    raw:str=''
    ass:str=''
    uid:str=field(default_factory=lambda:uuid4().hex)
    def __post_init__(self):
        if not (0<=self.start<self.end and 1<=self.track<=999):raise ValueError('时间区间或轨道号无效')
    @property
    def review_mark(self):
        # Keep old project notes intact while displaying a consistent review state.
        return self.note if self.note in REVIEW_MARKS else REVIEW_MARKS[0]
    def changed(self,**kw):
        if self.locked and 'locked' not in kw:return self
        if self.timing and {'start','end'} & kw.keys():return self
        return replace(self,**kw)
    def text(self,mode=2):
        return '\n'.join(filter(None,([self.src],[self.dst],[self.src,self.dst],[self.dst,self.src],[])[mode]))

class Index:
    def __init__(self,rows):
        self.order=sorted(range(len(rows)),key=lambda i:rows[i].start)
        self.starts=[];self.ends=[];self.bounds=[]
        high=0
        for i in self.order:
            r=rows[i];high=max(high,r.end)
            self.starts.append(r.start);self.ends.append(high)
            self.bounds.extend((r.start,r.end))
        self.bounds.sort()
    def between(self,rows,a,b):
        return [i for i in self.order[bisect_right(self.ends,a):bisect_left(self.starts,b)] if rows[i].end>a]

    def limit_timing(self,old,proposed):
        """Only let the cue expand into unoccupied time, including during a large drag."""
        start,end=proposed.start,proposed.end
        moving=end-start==old.end-old.start
        if start<old.start:
            # Prefix maxima include long clips hidden behind shorter ones in old projects.
            k=bisect_left(self.starts,old.start)
            if k:
                start=max(start,min(old.start,self.ends[k-1]))
                if moving:end=start+(old.end-old.start)
        if end>old.end:
            # First cue reaching beyond the current end. A legacy overlap may shrink.
            k=bisect_right(self.ends,old.end)
            if k<len(self.starts):
                end=min(end,max(old.end,self.starts[k]))
                if moving:start=end-(old.end-old.start)
        if (start,end)==(proposed.start,proposed.end):return proposed
        return proposed.changed(start=start,end=end)

    def overlaps(self):
        return [self.order[k] for k in range(1,len(self.order)) if self.starts[k]<self.ends[k-1]]

class Table(QAbstractTableModel):
    markdown_enabled=True
    edited=Signal(int,object)
    headers=['序号','开始时间','结束时间','持续时间','原文','译文','标注']
    keys=['','start','end','','src','dst','note']
    marks=REVIEW_MARKS
    def __init__(self):
        super().__init__();self.rows=();self.playing=set();self.mode=0;self.indexer=Index([])
    def refresh(self,rows,single=None):
        if single is None:
            self.beginResetModel();self.rows=rows;self.indexer=Index(rows);self.playing=set();self.endResetModel()
        else:
            old=self.rows[single];self.rows=rows;r=rows[single]
            if (old.start,old.end)!=(r.start,r.end):self.indexer=Index(rows)
            self.notify(single)
    def notify(self,i):
        self.dataChanged.emit(self.index(i,0),self.index(i,6))
    def active(self,t):
        new=set(self.indexer.between(self.rows,t,t+1))
        if new!=self.playing:
            diff=new^self.playing;self.playing=new
            for i in diff:self.notify(i)
            return True
        return False
    def rowCount(self,p=QModelIndex()):return 0 if p.isValid() else len(self.rows)
    def columnCount(self,p=QModelIndex()):return len(self.headers)
    def headerData(self,i,o,role):
        if role==0 and o==Qt.Horizontal:return self.headers[i]
    def data(self,ix,role=0):
        i,c=ix.row(),ix.column()
        if not ix.isValid() or i>=len(self.rows):return
        r=self.rows[i]
        if role in (0,2,3):
            if c==0:return ('锁 ' if r.locked else '轴 ' if r.timing else '')+str(i+1)
            if c<4:return clock([0,r.start,r.end,r.end-r.start][c])
            if c==6:return r.review_mark
            v=str(getattr(r,self.keys[c]))
            return plain(v,self.markdown_enabled).replace('\n','  ↵  ') if role==0 else v
        if role==Qt.BackgroundRole:
            if r.note=='已校对':return QColor('#275347' if i in self.playing else '#1d3933')
            if r.note=='有疑问':return QColor('#644926' if i in self.playing else '#46341f')
            if i in self.playing:return QColor('#333b40')
        if role==Qt.ForegroundRole:
            if c==6 and r.note=='已校对':return QColor('#91e8c0')
            if c==6 and r.note=='有疑问':return QColor('#ffcd83')
            if i in self.playing:return QColor('#ecf0f2')
            if c in (0,3,6):return QColor('#b1b7bb')
            if c==5:return QColor('#e0e5e8')
        if role==7 and c not in [4,5]:return int(Qt.AlignCenter)
    def flags(self,ix):
        f=super().flags(ix)
        if ix.isValid():
            r=self.rows[ix.row()];c=ix.column()
            if 1<=c<=5 and not r.locked and not (r.timing and c<=3) and not (self.mode==3 and c>=4 or self.mode==2 and c==4 or self.mode==1 and c==5):
                f|=Qt.ItemIsEditable
        return f
    def setData(self,ix,v,role=2):
        if role!=2 or not self.flags(ix)&Qt.ItemIsEditable:return False
        i,c=ix.row(),ix.column();r=self.rows[i]
        try:
            if c==3:r=r.changed(end=r.start+milliseconds(v))
            else:r=r.changed(**{self.keys[c]:milliseconds(v) if c<4 else v})
        except ValueError:return False
        self.edited.emit(i,r);return True
