"""Move the bilingual block without modifying a cue's timing, text or style."""
from math import ceil

import numpy as np
from PySide6.QtCore import Qt, QRectF, QPointF, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QDoubleSpinBox,
                               QVBoxLayout, QWidget)

from .model import Cue
from .style_ui import DIALOG_STYLE, LayerRenderer, btn, caption, make_layer, row
from .styling import apply_position, position


def ink(image):
    alpha=np.frombuffer(image.constBits(),np.uint8).reshape(image.height(),image.width(),4)[:,:,3]
    y,x=np.nonzero(alpha>5)
    if not x.size:return QRectF()
    return QRectF(int(x.min()),int(y.min()),int(x.max()-x.min()+1),int(y.max()-y.min()+1))


class PositionCanvas(QWidget):
    moved=Signal(int,int)

    def __init__(self,frame):
        super().__init__()
        self.frame=frame
        self.layer=QImage()
        self.bounds=QRectF()
        self.point=[500,500]
        self.drag=None
        self.setMinimumSize(400,225)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)

    def picture(self):
        size=self.layer.size() if not self.layer.isNull() else self.frame.size()
        if size.isEmpty():return QRectF(self.rect())
        area=QRectF()
        area.setSize(size.scaled(self.size(),Qt.KeepAspectRatio).toSizeF())
        area.moveCenter(QRectF(self.rect()).center())
        return area

    def anchor(self):
        area=self.picture()
        return area.topLeft()+QPointF(self.point[0]*area.width()/1000,self.point[1]*area.height()/1000)

    def block(self):
        if self.layer.isNull() or self.bounds.isEmpty():return QRectF()
        area=self.picture()
        sx,sy=area.width()/self.layer.width(),area.height()/self.layer.height()
        return QRectF(area.x()+self.bounds.x()*sx,area.y()+self.bounds.y()*sy,
                      self.bounds.width()*sx,self.bounds.height()*sy).adjusted(-5,-4,5,4)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(),QColor('#090b0e'))
        area=self.picture()
        p.setClipRect(area)
        if self.frame.isNull():p.fillRect(area,QColor('#303b45'))
        else:p.drawImage(area,self.frame)
        if self.drag is not None:
            p.setPen(QPen(QColor(180,240,241,140),1,Qt.DashLine))
            center=area.center()
            p.drawLine(QPointF(center.x(),area.top()),QPointF(center.x(),area.bottom()))
            p.drawLine(QPointF(area.left(),center.y()),QPointF(area.right(),center.y()))
        if not self.layer.isNull():
            p.drawImage(area.translated(self.offset),self.layer)
            if not self.bounds.isEmpty():
                p.setPen(QPen(QColor('#87dadd'),1,Qt.DashLine))
                p.drawRoundedRect(self.block(),4,4)
        p.end()

    @property
    def offset(self):
        return self.anchor()-self.picture().center() if self.custom else QPointF()

    def show_text(self,layer,bounds,point,custom):
        self.layer=layer
        self.point=point
        self.custom=custom
        self.bounds=bounds.translated((point[0]/1000-.5)*layer.width(),
                                      (point[1]/1000-.5)*layer.height()) if custom else bounds
        self.update()

    def move_to(self,pos):
        area=self.picture()
        delta=pos-self.drag-area.topLeft()
        self.moved.emit(round(1000*delta.x()/area.width()),round(1000*delta.y()/area.height()))

    def mousePressEvent(self,event):
        if event.button()!=Qt.LeftButton or not self.picture().contains(event.position()):return
        self.setFocus()
        inside=self.block().contains(event.position())
        self.drag=event.position()-self.anchor() if inside else QPointF()
        self.setCursor(Qt.ClosedHandCursor)
        if not inside:self.move_to(event.position())
        self.update()

    def mouseMoveEvent(self,event):
        if self.drag is not None:self.move_to(event.position())
        else:self.setCursor(Qt.OpenHandCursor if self.block().contains(event.position()) else Qt.CrossCursor)

    def mouseReleaseEvent(self,event):
        if self.drag is None or event.button()!=Qt.LeftButton:return
        self.move_to(event.position())
        self.drag=None
        self.setCursor(Qt.OpenHandCursor)
        self.update()

    def keyPressEvent(self,event):
        arrows={Qt.Key_Left:(-1,0),Qt.Key_Right:(1,0),Qt.Key_Up:(0,-1),Qt.Key_Down:(0,1)}
        if event.key() not in arrows:return super().keyPressEvent(event)
        dx,dy=arrows[event.key()]
        step=10 if event.modifiers() & Qt.ShiftModifier else 1
        self.moved.emit(self.point[0]+dx*step,self.point[1]+dy*step)


class PositionDialog(QDialog):
    def __init__(self,parent,video,info,sample,uids):
        super().__init__(parent)
        self.setWindowTitle('调整字幕位置')
        self.setStyleSheet(DIALOG_STYLE)
        self.resize(800,600)
        self.info=info
        self.uids=uids
        self.sample=sample or Cue(0,1000)
        if not (self.sample.src.strip() or self.sample.dst.strip()):
            self.sample=self.sample.changed(src='ほら、海が見えたよ！',dst='快看，是海！')
        self.edited=False
        self.point=None
        self.scope=QComboBox()
        if uids:self.scope.addItem('仅当前一句' if len(uids)==1 else f'仅选中的 {len(uids)} 句','selected')
        self.scope.addItem('全局默认 · 保留单句位置','base')
        if info.get('positions',{}).get('overrides'):
            self.scope.addItem('全部字幕 · 覆盖单句位置','all')
        self.canvas=PositionCanvas(video.sample_frame())
        self.x,self.y=QDoubleSpinBox(),QDoubleSpinBox()
        for control in (self.x,self.y):
            control.setRange(0,100)
            control.setDecimals(1)
            control.setSingleStep(.1)
            control.setSuffix(' %')
            control.setButtonSymbols(QDoubleSpinBox.PlusMinus)
            control.setKeyboardTracking(False)
            control.valueChanged.connect(self.input_changed)
        self.reset=btn('恢复位置',self.restore)
        self.apply=btn('应用位置',self.accept,True)
        self.hint=caption('正在载入字幕…')
        body=QVBoxLayout(self)
        body.setContentsMargins(18,15,18,16)
        body.setSpacing(12)
        body.addLayout(row(caption('字幕位置','section'),None,'应用范围',self.scope))
        body.addWidget(self.canvas,1)
        body.addLayout(row('水平 X',self.x,'垂直 Y',self.y,None,self.reset))
        body.addWidget(self.hint)
        note=caption('双语一起移动 · 从画面左上角起算')
        note.setWordWrap(False)
        body.addLayout(row(note,None,
                           btn('取消',self.reject),self.apply))
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.canvas.moved.connect(self.set_point)
        self.canvas.setFocus()
        self.renderers=[]
        self.layers={}
        self.enable_controls(False)
        size=video.picture_size()
        ratio=size.width()/size.height() if not size.isEmpty() else 16/9
        for key,point in [('auto',None),('center',[500,500])]:
            renderer=LayerRenderer(self)
            self.renderers.append(renderer)
            renderer.ready.connect(lambda image,k=key:self.loaded(k,image))
            renderer.failed.connect(self.failed)
            try:renderer.request(make_layer([self.sample],apply_position(info,point,replace_all=True),ratio),0)
            except ValueError as exc:self.failed(str(exc))

    def enable_controls(self,enabled):
        for widget in (self.canvas,self.scope,self.x,self.y,self.reset,self.apply):widget.setEnabled(enabled)

    def failed(self,message):
        self.hint.setText('无法渲染字幕，'+message[:120])

    def loaded(self,key,image):
        self.layers[key]=(image,ink(image))
        if len(self.layers)<2:return
        centered,box=self.layers['center']
        if box.isEmpty():
            self.failed('请检查文字及不透明度。')
            return
        self.limits=[]
        for lo,hi,extent in [(box.left(),box.right(),centered.width()),(box.top(),box.bottom(),centered.height())]:
            self.limits.append((min(500,ceil(500-(lo-1)*1000/extent)),
                                max(500,1000-ceil((hi+1)*1000/extent-500))))
        self.enable_controls(True)
        self.scope_changed()
        self.canvas.setFocus()

    def scope_changed(self):
        selected=self.scope.currentData()=='selected'
        self.reset.setText('跟随全局' if selected else '恢复样式位置')
        self.hint.setText('拖动字幕或单击画面定位，方向键微调，按住 Shift 加速。'+
                          ('' if selected and len(self.uids)==1 else '请另行检查较长的句子是否越界。'))
        if not self.edited:
            self.point=position(self.info,self.sample.uid) if selected else position(self.info)
        self.refresh()

    def restore(self):
        self.point=None
        self.edited=True
        self.refresh()

    def refresh(self):
        point=self.point
        if point is None and self.scope.currentData()=='selected':point=position(self.info)
        custom=point is not None
        image,box=self.layers['center' if custom else 'auto']
        if not custom:
            point=[round(box.center().x()*1000/image.width()),round(box.center().y()*1000/image.height())]
        for control,v in zip((self.x,self.y),point):
            control.blockSignals(True)
            control.setValue(v/10)
            control.blockSignals(False)
        self.canvas.show_text(image,box,point,custom)

    def input_changed(self):
        self.set_point(round(self.x.value()*10),round(self.y.value()*10))

    def set_point(self,x,y):
        self.point=[min(hi,max(lo,n)) for n,(lo,hi) in zip((x,y),self.limits)]
        self.edited=True
        self.refresh()

    def accept(self):
        scope=self.scope.currentData()
        self.result_info=self.info
        if self.edited or scope=='all':
            self.result_info=apply_position(self.info,self.point,self.uids if scope=='selected' else None,scope=='all')
        super().accept()

