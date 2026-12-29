"""Compact style editor and asynchronously rendered, transparent libass layers."""
import json
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QTimer, Signal, QRect
from PySide6.QtGui import QImage, QColor, QPainter
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog,
    QFormLayout, QHBoxLayout, QInputDialog, QLabel, QMessageBox,
    QPushButton, QSpinBox, QTabWidget, QVBoxLayout, QWidget)
from shiboken6 import isValid

from .burn import overlay
from .fonts import FAMILIES, subtitle_families
from .folders import import_folder, remember_import
from .jobs import run
from .model import Cue
from .styling import LIMITS, PRESETS, apply_style, markdown, position, profile, styled_ass, validate
from .storage import atomic, native_ass, render
from .welcome import ReaderDialog

SYNTAX=r"""### 给一句话加上重点

在「编辑」中开启「启用 Markdown」。在原文或译文中输入 `今天去**京都**。`，双击字幕行，切到「输出预览」查看加粗效果。也可以选中文字，右键选择「字幕标记」。

### 行内格式

- `**加粗**`　Ctrl+B　　 `*斜体*`　Ctrl+Shift+I　　 `***粗斜体***`
- `++下划线++`　Ctrl+U　　 `[u]下划线[/u]`　　 `~~删除线~~`
- `[color=#FFD54F]重点[/color]`　使用六位十六进制颜色。
- `[size=76]放大[/size]`　字号为 10 至 240，以画面高度 1080 为基准。
- `[font=Noto Sans CJK SC]字幕[/font]`　使用字体的家族名称。

### 换行和整句位置

- `第一行[br]第二行`　在指定位置换行。
- `[top]标题`　顶部居中。还可用 `[middle]` 居中、`[bottom]` 或 `[center]` 底部居中、`[left]` 左下、`[right]` 右下。
- 位置标记作用于整句。已手动定位时，优先使用指定的坐标。

### 批量处理与保存

多选后按 Ctrl+Shift+M，选择原文、译文或双语，可添加或移除行内格式。整份工程共用 Markdown 开关。想原样显示星号时可以输入 `\*文字\*`。

按 Ctrl+Alt+S 保存工程以保留标记。导出 ASS 或烧录视频可保留显示效果。SRT 只保留可见文字。"""


class SyntaxDialog(ReaderDialog):
    def __init__(self,parent=None):
        super().__init__('字幕标记语法',SYNTAX,parent)

DIALOG_STYLE="""
QDialog { background:#16191d; }
QLabel#muted { color:#a1b3bd; }
QLabel#section { color:#87dadd; font-weight:600; }
QPushButton#primary { background:#87dadd; color:#12252d; border:0; font-weight:bold; padding:6px 18px; }
QPushButton#primary:hover { background:#acf0ed; }
QPushButton#primary:disabled { background:#405156; color:#a0adaf; }
QPushButton:checked { background:#274b53; color:#adf3ef; border:1px solid #5a9da4; }
QTabBar::tab { padding:8px 22px; background:#22282e; color:#abc1ca; }
QTabBar::tab:selected { background:#30434a; color:#95f2ec; }
QTabWidget::pane { border:1px solid #333e45; border-radius:6px; }
QProgressBar { border:0; background:#293139; border-radius:4px; }
QProgressBar::chunk { background:#7ed9da; border-radius:4px; }
"""


def btn(text,fn,primary=False):
    b=QPushButton(text)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    if primary:b.setObjectName('primary')
    b.clicked.connect(fn)
    return b


def row(*widgets):
    layout=QHBoxLayout()
    layout.setSpacing(7)
    for widget in widgets:
        if widget is None:layout.addStretch()
        elif isinstance(widget,str):layout.addWidget(QLabel(widget))
        else:layout.addWidget(widget)
    return layout


def caption(text,style='muted'):
    widget=QLabel(text)
    widget.setObjectName(style)
    widget.setWordWrap(True)
    return widget


def number(key,value):
    box=QSpinBox()
    box.setRange(*LIMITS.get(key,(0,100)))
    if key.endswith('opacity'):box.setSuffix(' %')
    box.setValue(value)
    box.setButtonSymbols(QSpinBox.PlusMinus)
    return box


class Color(QPushButton):
    def __init__(self,value):
        super().__init__()
        self.setObjectName('swatch')
        self.setAutoDefault(False)
        self.clicked.connect(self.choose)
        self.set_value(value)

    def set_value(self,value):
        self.value=value
        self.setText(value.upper())
        ink='#10171e' if QColor(value).lightness()>135 else '#ffffff'
        self.setStyleSheet(f'QPushButton#swatch {{background:{value};color:{ink};border:1px solid #65737f;}}')

    def choose(self):
        c=QColorDialog.getColor(QColor(self.value),self.window(),'选择颜色')
        if c.isValid():self.set_value(c.name())


def make_layer(rows,info,ratio,*,mode=2,native=None,height=540,aspect='source'):
    height=max(2,round(min(height,1920/ratio)/2)*2)
    width=max(2,round(ratio*height/2)*2)
    sample=[replace(r,start=0,end=1000) for r in rows]
    if native is None:native=native_ass(sample,info)
    if native:
        return render(sample,info,'.ass',mode).decode('utf-8'),width,height,True
    return styled_ass(sample,info,mode),width,height,False,aspect


class LayerRenderer(QObject):
    """At most one subprocess per view. Drop stale frames, cache recent subtitles."""
    ready=Signal(QImage)
    failed=Signal(str)

    def __init__(self,parent):
        super().__init__(parent)
        self.cache=OrderedDict()
        self.wanted=None
        self.ahead=None
        self.busy=False
        self.timer=QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.start)

    def request(self,key,delay=50):
        if key==self.wanted:return
        self.wanted=key
        self.timer.stop()
        if key is None:return
        if key in self.cache:
            self.cache.move_to_end(key)
            self.ready.emit(self.cache[key])
        else:self.timer.start(delay)

    def prefetch(self,key):
        self.ahead=key
        if not self.timer.isActive():self.start()

    def start(self):
        key=self.wanted if self.wanted and self.wanted not in self.cache else self.ahead
        if not key or self.busy or key in self.cache:return
        if key==self.ahead:self.ahead=None
        self.busy=True
        def done(data):
            if not isValid(self):return
            self.busy=False
            if isinstance(data,bytes) and len(data)==key[1]*key[2]*4:
                image=QImage(data,key[1],key[2],QImage.Format_RGBA8888_Premultiplied).copy()
                self.cache[key]=image
                if len(self.cache)>6:self.cache.popitem(last=False)
                if key==self.wanted:self.ready.emit(image)
            elif key==self.wanted:self.failed.emit(str(data)[:200])
            if not self.timer.isActive() and (key!=self.wanted or (self.ahead and key in self.cache)):
                self.start()
        run(lambda:overlay(*key),done,done)


class Sample(QWidget):
    def __init__(self,image):
        super().__init__()
        self.frame=image
        self.layer=QImage()
        self.zoom=False
        self.crop=QRect()
        self.setMinimumHeight(160)
        self.setToolTip('单击切换整帧和字幕近景')
        self.setCursor(Qt.PointingHandCursor)

    def show_layer(self,image):
        self.layer=image
        self.crop=QRect()
        if not image.isNull():
            import numpy as np
            alpha=np.frombuffer(image.constBits(),np.uint8).reshape(image.height(),image.width(),4)[:,:,3]
            ys,xs=np.nonzero(alpha>5)
            if xs.size:
                width=min(image.width(),max(360,int(xs.max()-xs.min())+64))
                height=min(image.height(),max(185,int(ys.max()-ys.min())+54))
                left=max(0,min(image.width()-width,int(xs.min()+xs.max()-width)//2))
                top=max(0,min(image.height()-height,int(ys.min()+ys.max()-height)//2))
                self.crop=QRect(left,top,width,height)
        self.update()

    def mousePressEvent(self,event):
        self.zoom=not self.zoom
        self.update()

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(),QColor('#0b1017'))
        picture=self.frame if not self.frame.isNull() else self.layer
        if not picture.isNull():
            rect=QRect()
            crop=self.crop if self.zoom and self.crop.isValid() else self.layer.rect()
            area=crop.size() if crop.isValid() else picture.size()
            rect.setSize(area.scaled(self.size(),Qt.KeepAspectRatio))
            rect.moveCenter(self.rect().center())
            if not self.frame.isNull():
                src=self.frame.rect()
                if crop.isValid():
                    sx,sy=self.frame.width()/self.layer.width(),self.frame.height()/self.layer.height()
                    src=QRect(round(crop.x()*sx),round(crop.y()*sy),round(crop.width()*sx),round(crop.height()*sy))
                p.drawImage(rect,self.frame,src)
            else:p.fillRect(rect,QColor('#344657'))
            if not self.layer.isNull():p.drawImage(rect,self.layer,crop)
        p.end()


class StyleDialog(QDialog):
    def __init__(self,parent,selection):
        super().__init__(parent)
        self.setWindowTitle('字幕样式')
        self.setStyleSheet(DIALOG_STYLE)
        self.settings=parent.settings
        self.info=parent._render_info()
        self.position_changed=False
        self.uids=[r.uid for r in selection if not r.locked]
        self.sample=parent.rows[parent.selected] if parent.selected>=0 else None
        if self.uids and (not self.sample or self.sample.uid not in self.uids):
            self.sample=next(r for r in selection if r.uid==self.uids[0])
        if not self.sample or not (self.sample.src or self.sample.dst):
            self.sample=replace(self.sample or Cue(0,1000),src='ほら、海が見えたよ！',dst='快看，是海！')
        self.loading=True
        self.fields={}
        self.presets=dict(PRESETS)
        try:
            saved=json.loads(self.settings.value('style_presets','{}'))
            self.presets.update({k:validate(v) for k,v in saved.items() if k not in PRESETS})
        except (ValueError,TypeError,AttributeError):pass
        self.resize(880,510)
        body=QVBoxLayout(self)
        body.setContentsMargins(20,18,20,16)
        body.setSpacing(15)
        self.scope=QComboBox()
        self.scope.addItem('全部字幕 · 重置单句样式')
        if self.uids:
            self.scope.addItem(f'仅选中的 {len(self.uids)} 句')
            self.scope.addItem('选中句恢复全局样式')
            if len(self.uids)>1 or self.sample.uid in self.info.get('presentation',{}).get('overrides',{}):
                self.scope.setCurrentIndex(1)
        self.md=QCheckBox('Markdown')
        self.md.setChecked(markdown(self.info))
        self.md.setToolTip('整个工程使用此选项。可在编辑框中用 Ctrl+B 标记加粗。')
        body.addLayout(row(caption('字幕样式','section'),None,self.md,'   应用范围',self.scope))
        middle=QHBoxLayout()
        middle.setSpacing(20)
        left=QVBoxLayout()
        left.setSpacing(10)
        self.preview=Sample(parent.video.sample_frame())
        self.display_size=parent.video.picture_size()
        self.aspect=parent.output_aspect if parent.video.canvas else 'source'
        self.renderer=LayerRenderer(self)
        self.renderer.ready.connect(self.preview.show_layer)
        self.renderer.failed.connect(lambda _:self.note.setText('预览失败，请确认内置 FFmpeg 可用。'))
        left.addWidget(self.preview,1)
        self.note=caption('单击画面放大字幕  ·  字号与间距按 1080 高度缩放')
        left.addWidget(self.note)
        self.choices=QComboBox()
        self.choices.addItems(['当前样式',*self.presets])
        self.choices.setMinimumWidth(140)
        left.addLayout(row('预设',self.choices,btn('存为预设',self.save_preset)))
        left.addLayout(row(btn('导入预设',self.load_file),btn('导出预设',self.save_file),None,
                           btn('语法说明',lambda:SyntaxDialog(self).exec())))
        middle.addLayout(left,6)
        tabs=self.tabs=QTabWidget()
        self.font_list=subtitle_families()
        for key,title in [('src','原文'),('dst','译文'),('layout','排版')]:
            page=QWidget()
            form=QFormLayout(page)
            form.setContentsMargins(15,17,15,15)
            form.setVerticalSpacing(12)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            tabs.addTab(page,title)
            if key=='layout':
                align=QComboBox()
                align.addItems(['左下','底部居中','右下','左侧居中','画面中央','右侧居中','左上','顶部居中','右上'])
                self.fields['align']=align
                self.move_btn=btn('调整字幕位置…',self.edit_position)
                form.addRow('对齐',row(align,self.move_btn))
                self.position_note=caption('')
                form.addRow(self.position_note)
                form.addRow('上下边距',self.spin('margin'))
                form.addRow('双语行距',self.spin('gap'))
                self.fields['box']=QCheckBox('使用半透明底框')
                form.addRow(self.fields['box'])
                form.addRow('底框颜色',row(self.color('background'),self.spin('box_opacity')))
                form.addRow(caption('底框使用 ASS 的背景框模式，会取代投影。边距由顶部或底部起算，居中时忽略。'))
                continue
            family=QComboBox()
            family.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            family.setMinimumContentsLength(14)
            for name,label in self.font_list.items():
                family.addItem(label,name)
                family.setItemData(family.count()-1,('包内字体 · ' if name in FAMILIES else '本机字体 · ')+name,Qt.ToolTipRole)
            family.setToolTip('前四项为内置字体，其他选项从本机读取。原文和译文各自设置。')
            family.setMinimumWidth(160)
            family.setMaximumWidth(245)
            self.fields[key+'.font']=family
            form.addRow('字体',family)
            flags=[]
            for field,word in [('bold','加粗'),('italic','斜体'),('underline','下划线'),('strike','删除线')]:
                b=QPushButton(word)
                b.setCheckable(True)
                b.setAutoDefault(False)
                self.fields[key+'.'+field]=b
                flags.append(b)
            form.addRow(row(*flags))
            pre=key+'.'
            form.addRow('字号',row(self.spin(pre+'size'),'字距',self.spin(pre+'spacing')))
            form.addRow('文字',row(self.color(pre+'color'),self.spin(pre+'opacity')))
            form.addRow('描边',row(self.color(pre+'edge'),self.spin(pre+'edge_opacity')))
            form.addRow('粗细',self.spin(pre+'outline'))
            form.addRow('阴影',row(self.color(pre+'shadow'),self.spin(pre+'shadow_opacity')))
            form.addRow('偏移',row('X',self.spin(pre+'dx'),'Y',self.spin(pre+'dy')))
        middle.addWidget(tabs,5)
        body.addLayout(middle,1)
        body.addLayout(row(QLabel('保存 .yuisub 工程可保留全部样式与标记。'),None,
                           btn('取消',self.reject),btn('应用样式',self.accept,True)))
        for c in [*self.fields.values(),self.md]:
            signal=c.currentTextChanged if isinstance(c,QComboBox) else c.valueChanged if isinstance(c,QSpinBox) else c.clicked
            signal.connect(self.refresh)
        self.modified=False
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.choices.activated.connect(self.preset)
        self.scope_changed()

    def spin(self,key):
        self.fields[key]=number(key.split('.')[-1],0)
        return self.fields[key]

    def color(self,key):
        self.fields[key]=Color('#FFFFFF')
        return self.fields[key]

    def scope_changed(self):
        reset=self.scope.currentIndex()==2
        self.tabs.setEnabled(not reset)
        self.choices.setEnabled(not reset)
        if not self.modified or reset:
            self.choices.setCurrentIndex(0)
            self.preset(0)

    def preset(self,i):
        source=self.presets[self.choices.itemText(i)] if i else profile(
            self.info,self.sample.uid if self.scope.currentIndex()==1 else '')
        self.load(source)
        self.modified=bool(i)

    def load(self,data):
        self.loading=True
        for key,control in self.fields.items():
            value=data
            for k in key.split('.'):value=value[k]
            if key.endswith('.font'):
                if control.count()>len(self.font_list):control.removeItem(len(self.font_list))
                if value not in self.font_list:control.addItem('工程字体 · '+value,value)
                control.setCurrentIndex(control.findData(value))
            elif isinstance(control,QComboBox):control.setCurrentIndex(value-1)
            elif isinstance(control,QSpinBox):control.setValue(value)
            elif isinstance(control,Color):control.set_value(value)
            else:control.setChecked(value)
        self.loading=False
        self.refresh()

    def values(self):
        data={'src':{},'dst':{}}
        for key,control in self.fields.items():
            if key.endswith('.font'):value=control.currentData()
            elif isinstance(control,QComboBox):value=control.currentIndex()+1
            elif isinstance(control,QSpinBox):value=control.value()
            elif isinstance(control,Color):value=control.value
            else:value=control.isChecked()
            if '.' in key:
                channel,prop=key.split('.')
                data[channel][prop]=value
            else:data[key]=value
        return validate(data)

    def refresh(self):
        if self.loading:return
        self.modified=True
        point=position(self.info,self.sample.uid)
        self.position_note.setText('拖动定位会优先于对齐和边距。' if point is None else
            f'已定位至 X {point[0]/10:g}% · Y {point[1]/10:g}%，优先于对齐和边距。')
        try:
            info=apply_style(dict(self.info,markdown=self.md.isChecked()),self.values())
            size=self.display_size or self.preview.frame.size()
            ratio=size.width()/size.height() if not size.isEmpty() else 16/9
            self.renderer.request(make_layer([self.sample],info,ratio,aspect=self.aspect),110)
        except ValueError as exc:self.note.setText(str(exc))

    def edit_position(self):
        from .position_ui import PositionDialog
        info=self.info
        if self.modified:
            info=apply_style(dict(info,markdown=self.md.isChecked()),self.values())
        dialog=PositionDialog(self,self.parent().video,info,self.sample,self.uids)
        if dialog.exec()==QDialog.Accepted and dialog.result_info!=info:
            self.info=dict(self.info)
            self.info.pop('positions',None)
            if 'positions' in dialog.result_info:self.info['positions']=dialog.result_info['positions']
            self.position_changed=True
            modified=self.modified
            self.refresh()
            self.modified=modified
        dialog.deleteLater()

    def accept(self):
        scope=self.scope.currentIndex()
        if self.position_changed and not self.modified and scope!=2:
            self.result_info=self.info
            super().accept()
            return
        try:self.result_info=apply_style(dict(self.info,markdown=self.md.isChecked()),
                None if scope==2 else self.values(),self.uids if scope else None)
        except ValueError as exc:
            QMessageBox.warning(self,'样式无效',str(exc))
            return
        super().accept()

    def save_preset(self):
        name,ok=QInputDialog.getText(self,'保存样式','预设名称')
        name=name.strip()
        if not ok or not name:return
        if name in self.presets or name=='当前样式':
            QMessageBox.warning(self,'保存样式','名称已存在，请使用新名称。')
            return
        try:self.presets[name]=self.values()
        except ValueError as exc:
            QMessageBox.warning(self,'保存样式',str(exc))
            return
        self.settings.setValue('style_presets',json.dumps({k:v for k,v in self.presets.items() if k not in PRESETS}))
        self.choices.addItem(name)
        self.choices.setCurrentText(name)

    def save_file(self):
        path,_=QFileDialog.getSaveFileName(self,'导出样式','YuiSub-style.json','JSON (*.json)')
        if path:
            try:atomic(path,json.dumps(self.values(),ensure_ascii=False,indent=2).encode(),True)
            except (OSError,ValueError) as exc:QMessageBox.warning(self,'保存样式',str(exc))

    def load_file(self):
        editor=self.parent()
        folder=import_folder(self.settings,'style',editor.project_path,editor.source,editor.media_path)
        path,_=QFileDialog.getOpenFileName(self,'导入样式',folder,'JSON (*.json)')
        if path:
            try:
                data=json.loads(Path(path).read_text(encoding='utf-8-sig'))
                if not isinstance(data,dict) or not {'src','dst'}<=data.keys():raise ValueError('请选择 YuiSub 样式文件')
                self.load(validate(data))
                self.choices.setCurrentIndex(0)
                remember_import(self.settings,'style',path)
            except (OSError,ValueError) as exc:QMessageBox.warning(self,'导入样式',str(exc))

