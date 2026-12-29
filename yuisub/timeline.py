from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .model import Index, clock
from .styling import plain


class Timeline(QWidget):
    seek = Signal(int)
    select = Signal(int)
    change = Signal(int, object)
    create = Signal(int, int)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.setMouseTracking(True)
        self.rows = ()
        self.markdown_enabled = True
        self.indexer = Index(())
        self.lanes = ()
        self.wave = None
        self.duration = 60000
        self.position = 0
        self.selected = -1
        self.start = 0
        self.mspp = 40.0
        self.mark = None
        self.drag = None
        self.hover = None
        self._cache_key = None
        self._pixels = None

    def set_media(self, duration, wave=None):
        self._set_hover(None)
        self.duration = max(1000, duration)
        self.wave = wave
        self.start = 0
        self.mspp = max(2.0, self.duration / max(1, self.width()))
        self._cache_key = None
        self.update()

    def set_rows(self, rows):
        if not self.drag:
            self._set_hover(None)
        self.rows = rows
        self.indexer = Index(rows)
        self.lanes=(0,)*len(rows)
        self.update()

    def set_position(self, ms, follow=False):
        self.position = ms
        if follow and not self.start + self.mspp * self.width() * .1 <= ms <= self.start + self.mspp * self.width() * .9:
            previous=self.start
            self.start = max(0, int(ms - self.mspp * self.width() * .2))
            if previous!=self.start and not self.drag:self._set_hover(None)
            self._cache_key = None
        self.update()

    def x_time(self, x):
        return max(0, min(self.duration, round(self.start + x * self.mspp)))

    def time_x(self, ms):
        return (ms - self.start) / self.mspp

    def _hit(self, x, y):
        if not self.height()-41 <= y <= self.height()-7:
            return None
        t = self.x_time(x)
        margin=int(7*self.mspp)+1
        hits=[]
        for i in self.indexer.between(self.rows,max(0,t-margin),t+margin):
            r=self.rows[i]
            left,right=self.time_x(r.start),self.time_x(r.end)
            inside=left<=x<=right
            distance=min(abs(x-left),abs(x-right))
            if not inside and distance>=7:continue
            # Reserve the middle for moving even on short cues.
            if inside and distance>=min(7,(right-left)*.28):
                kind='move'
            else:
                kind='start' if abs(x-left)<=abs(x-right) else 'end'
            hits.append((not inside,0 if inside else distance,i!=self.selected,-i,kind))
        if not hits:return None
        *_,negative_index,kind=min(hits)
        return -negative_index,kind

    def _set_hover(self,hit):
        if self.hover==hit:return
        self.hover=hit
        if hit is None:
            self.unsetCursor()
        else:
            i,kind=hit
            row=self.rows[i]
            if row.locked or row.timing:self.setCursor(Qt.ForbiddenCursor)
            elif kind=='move':self.setCursor(Qt.SizeAllCursor)
            else:self.setCursor(Qt.SizeHorCursor)
        self.update()

    def leaveEvent(self,event):
        if not self.drag:self._set_hover(None)
        super().leaveEvent(event)

    def _paint_hover(self,p,w,y):
        if not self.hover:return
        i,kind=self.hover
        if i>=len(self.rows):return
        row=self.rows[i]
        left,right=round(self.time_x(row.start)),round(self.time_x(row.end))
        if right<0 or left>w:return
        locked=row.locked or row.timing
        accent=QColor('#bec8ce' if locked else '#93e4f4')
        if locked or kind=='move':
            anchor=(max(0,left)+min(w,right))//2
            hint='时间已锁定' if locked else '↔  整句移动'
            p.setPen(QPen(accent,2))
            p.drawRoundedRect(QRectF(left,y,max(2,right-left),34),6,6)
        else:
            start=kind=='start'
            anchor=left if start else right
            hint=('←  调整起点  '+clock(row.start)) if start else ('调整终点  '+clock(row.end)+'  →')
            p.setPen(Qt.NoPen)
            p.setBrush(accent)
            p.drawRoundedRect(QRectF(anchor-3,y-2,6,38),3,3)
        width=p.fontMetrics().horizontalAdvance(hint)+20
        height=p.fontMetrics().height()+8
        badge=QRectF(max(3,min(w-width-3,anchor-width//2)),y-height-9,width,height)
        p.setBrush(QColor('#11262e'))
        p.setPen(accent)
        p.drawRoundedRect(badge,5,5)
        p.drawText(badge,Qt.AlignCenter,hint)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor('#1b2023'))
        w, h = self.width(), self.height()
        band_top=h-48
        wave_top=39
        wave_bottom=band_top-6
        p.fillRect(0,band_top,w,h-band_top,QColor('#252d31'))
        p.setPen(QColor('#aebdc3'))
        p.drawText(8, 17, f'{clock(self.start)}   ·   滚轮缩放 / Shift+滚轮平移')
        interval = next((n for n in (10,20,50,100,200,500,1000,2000,5000,10000,30000,60000,120000,300000,600000,1800000) if n/self.mspp >= 125),3600000)
        t = self.start // interval * interval
        while t < self.start + w*self.mspp:
            x = round(self.time_x(t))
            p.setPen(QColor('#374349'))
            p.drawLine(x, 25, x, h-1)
            p.setPen(QColor('#a7b8c0'))
            p.drawText(x+3, 34, clock(t))
            t += interval
        p.setPen(QColor('#526169'))
        p.drawLine(0,band_top,w,band_top)
        mid=(wave_top+wave_bottom)//2
        amplitude=max(8,(wave_bottom-wave_top)//2-5)
        p.setPen(QColor('#3c4b51'))
        p.drawLine(0,mid,w,mid)
        if self.wave:
            key = (id(self.wave),self.start,round(self.mspp,5),w)
            if key != self._cache_key:
                self._pixels = self.wave.pixels(self.start,self.mspp,w)
                self._cache_key = key
            p.setPen(QPen(QColor('#91bfcb'),1))
            for x,(lo,hi) in enumerate(self._pixels):
                p.drawLine(x,mid-round(hi/32768*amplitude),x,mid-round(lo/32768*amplitude))
        else:
            p.setPen(QColor('#84989f'))
            p.drawText(12,mid,'打开媒体后生成波形')
        if self.mark:
            a,b=sorted(self.mark)
            p.fillRect(round(self.time_x(a)),wave_top,round((b-a)/self.mspp),wave_bottom-wave_top,QColor(130,185,201,45))
        visible=self.indexer.between(self.rows,max(0,int(self.start)),int(self.start+w*self.mspp)+1)
        if self.selected in visible:
            visible.remove(self.selected);visible.append(self.selected)
        for i in visible:
            r=self.rows[i]
            x1,x2=self.time_x(r.start),self.time_x(r.end)
            if x2 < 0 or x1 > w:continue
            y=h-41
            color=QColor('#39728a' if i==self.selected else '#465b65')
            p.setBrush(color)
            p.setPen(QPen(QColor('#b7e1ec' if i==self.selected else '#8299a3'),2 if i==self.selected else 1))
            p.drawRoundedRect(QRectF(round(x1),y,max(2,round(x2-x1)),34),6,6)
            p.setBrush(Qt.NoBrush)
            if x2-x1>30:
                p.setClipRect(round(x1)+6,y+3,max(0,round(x2-x1)-12),28)
                p.setPen(QColor('#f5fbfd'))
                text=plain(r.dst or r.src,self.markdown_enabled)
                p.drawText(QRectF(round(x1)+8,y+2,max(0,round(x2-x1)-16),30),Qt.AlignVCenter|Qt.AlignLeft,text.replace('\n',' / '))
                p.setClipping(False)
        x=round(self.time_x(self.position))
        p.setPen(QPen(QColor('#e49b79'),2))
        p.drawLine(x,23,x,h)
        self._paint_hover(p,w,h-41)

    def wheelEvent(self,e):
        delta=e.angleDelta().y()
        if e.modifiers() & Qt.ShiftModifier:
            self.start=max(0,min(self.duration,int(self.start-delta/120*self.mspp*100)))
        else:
            anchor=self.x_time(e.position().x())
            self.mspp=max(.5,min(max(2,self.duration/max(1,self.width())),self.mspp*(.8 if delta>0 else 1.25)))
            self.start=max(0,int(anchor-e.position().x()*self.mspp))
        self._cache_key=None
        if not self.drag:self._set_hover(self._hit(e.position().x(),e.position().y()))
        self.update()

    def mousePressEvent(self,e):
        if e.button()!=Qt.LeftButton:return
        x,y=e.position().x(),e.position().y()
        hit=self._hit(x,y)
        self._set_hover(hit)
        if hit:
            i,kind=hit
            self.selected=i;self.select.emit(i)
            self.drag=(i,kind,self.x_time(x),self.rows[i])
        else:
            t=self.x_time(x)
            self.mark=(t,t)
            self.seek.emit(t)
        self.update()

    def mouseMoveEvent(self,e):
        if not e.buttons() & Qt.LeftButton:
            self._set_hover(self._hit(e.position().x(),e.position().y()))
            return
        t=self.x_time(e.position().x())
        if self.drag:
            i,kind,origin,r=self.drag
            delta=t-origin
            try:
                if kind=='start':new=r.changed(start=max(0,min(r.end-1,r.start+delta)))
                elif kind=='end':new=r.changed(end=max(r.start+1,r.end+delta))
                else:
                    delta=max(-r.start,delta)
                    new=r.changed(start=r.start+delta,end=r.end+delta)
                if new!=self.rows[i]:self.change.emit(i,new)
            except ValueError:pass
        elif self.mark:
            self.mark=(self.mark[0],t)
            self.update()

    def mouseReleaseEvent(self,e):
        self.drag=None
        self._set_hover(self._hit(e.position().x(),e.position().y()))

    def mouseDoubleClickEvent(self,e):
        hit=self._hit(e.position().x(),e.position().y())
        if hit:self.select.emit(hit[0]);return
        if self.mark and abs(self.mark[1]-self.mark[0])>=50:
            self.create.emit(*sorted(self.mark))
