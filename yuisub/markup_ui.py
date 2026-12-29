"""Selected subtitle rows share one undoable inline formatting operation."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QLabel,
                               QPushButton, QVBoxLayout)

from .batch_markup import FIELDS, format_cue
from .fonts import JP, SC, subtitle_families
from .style_ui import Color, DIALOG_STYLE, LayerRenderer, Sample, btn, caption, make_layer, number, row
from .styling import FONT, markdown


class MarkupDialog(QDialog):
    def __init__(self,parent,indices):
        super().__init__(parent)
        self.setWindowTitle('批量应用 Markdown')
        self.setStyleSheet(DIALOG_STYLE)
        self.resize(560,540)
        self.rows=parent.rows
        self.info=parent._render_info()
        self.indices=indices
        self.locked=sum(self.rows[i].locked for i in indices)
        self.updated={}
        self.target=QComboBox()
        if not parent.dst.isReadOnly():self.target.addItem('仅译文',('dst',))
        if not parent.src.isReadOnly():self.target.addItem('仅原文',('src',))
        if self.target.count()==2:
            self.target.addItem('原文和译文',('src','dst'))
            if not any(self.rows[i].dst.strip() for i in indices if not self.rows[i].locked):
                self.target.setCurrentIndex(1)
        self.operation=QComboBox()
        self.operation.addItems(['应用所选格式','移除所选格式','清除全部行内格式'])
        body=QVBoxLayout(self)
        body.setContentsMargins(18,16,18,16)
        body.setSpacing(10)
        body.addLayout(row(caption(f'已选 {len(indices)} 句','section'),None,self.target,self.operation))
        self.flags={}
        for key,label in [('bold','加粗'),('italic','斜体'),('underline','下划线'),('strike','删除线'),
                          ('color','颜色'),('size','字号'),('font','字体')]:
            button=QPushButton(label)
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setCursor(Qt.PointingHandCursor)
            self.flags[key]=button
        body.addLayout(row(*(self.flags[k] for k in ('bold','italic','underline','strike'))))
        self.color=Color('#FFD54F')
        self.size_box=number('size',64)
        self.family=QComboBox()
        self.family.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        for name,label in subtitle_families().items():
            if FONT.fullmatch(name):self.family.addItem(label,name)
        original_only=tuple(self.target.currentData() or ())==('src',)
        self.family.setCurrentIndex(max(0,self.family.findData(JP if original_only else SC)))
        self.values={'color':self.color,'size':self.size_box,'font':self.family}
        for key in self.values:self.flags[key].setFixedWidth(68)
        body.addLayout(row(self.flags['color'],self.color,None,self.flags['size'],self.size_box))
        body.addLayout(row(self.flags['font'],self.family))
        self.preview=Sample(parent.video.sample_frame())
        self.preview.zoom=True
        body.addWidget(self.preview,1)
        size=parent.video.picture_size()
        self.ratio=size.width()/size.height()
        self.aspect=parent.output_aspect if parent.video.canvas else 'source'
        self.renderer=LayerRenderer(self)
        self.renderer.ready.connect(self.preview.show_layer)
        self.renderer.failed.connect(lambda msg:self.note.setText('预览失败，'+msg[:100]))
        self.source=QLabel()
        self.source.setTextFormat(Qt.PlainText)
        self.source.setWordWrap(True)
        self.source.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.source.setStyleSheet('padding:6px; background:#20252b; border-radius:5px; color:#c6dfe0')
        body.addWidget(self.source)
        self.enable_md=QCheckBox('应用时启用整个工程的 Markdown，其他句的已有标记也会生效')
        self.enable_md.setVisible(not markdown(self.info))
        body.addWidget(self.enable_md)
        self.note=caption('')
        self.note.setTextFormat(Qt.PlainText)
        body.addWidget(self.note)
        self.apply=btn('应用到选中字幕',self.accept,True)
        body.addLayout(row(None,btn('取消',self.reject),self.apply))
        for c in self.flags.values():c.toggled.connect(self.refresh)
        self.enable_md.toggled.connect(self.refresh)
        self.operation.currentIndexChanged.connect(self.refresh)
        self.target.currentIndexChanged.connect(self.refresh)
        self.family.currentIndexChanged.connect(self.refresh)
        self.size_box.valueChanged.connect(self.refresh)
        self.color.clicked.connect(self.refresh)
        self.refresh()

    def options(self):
        if self.operation.currentIndex()==2:return dict.fromkeys(FIELDS,True)
        values=dict(color=self.color.value,size=self.size_box.value(),font=self.family.currentData())
        return {k:values.get(k,True) for k,b in self.flags.items() if b.isChecked()}

    def refresh(self):
        remove=self.operation.currentIndex()!=0
        for control in self.flags.values():control.setEnabled(self.operation.currentIndex()!=2)
        for key,control in self.values.items():
            control.setEnabled(not remove and self.flags[key].isChecked())
        targets=self.target.currentData()
        marks=self.options()
        self.apply.setEnabled(False)
        self.renderer.request(None)
        self.preview.show_layer(QImage())
        self.source.clear()
        if not targets:
            self.note.setText('当前为仅时间轴模式，无法编辑文字。')
            return
        eligible=[i for i in self.indices if not self.rows[i].locked and
                  any(getattr(self.rows[i],k).strip() for k in targets)]
        if not eligible:
            self.note.setText('所选内容为空或已锁定，请切换原文、译文或重新选择。')
            return
        index=self.parent().selected
        if index not in eligible:index=eligible[0]
        try:
            sample=format_cue(self.rows[index],targets,marks,remove)
            label='  /  '.join(getattr(sample,k).replace('\n',' ↵ ') for k in ('src','dst')
                               if k in targets and getattr(sample,k).strip())
            self.source.setText(f'第 {index+1} 句   '+label[:100]+('…' if len(label)>100 else ''))
            self.renderer.request(make_layer([sample],dict(self.info,markdown=True),self.ratio,aspect=self.aspect),90)
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        skipped=len(self.indices)-len(eligible)-self.locked
        note=f'可处理 {len(eligible)} 句'
        if self.locked:note+=f' · 跳过 {self.locked} 句锁定字幕'
        if skipped:note+=f' · 跳过 {skipped} 句空内容'
        self.note.setText(note+(' · 只改所选格式' if self.operation.currentIndex()!=2 else ' · 保留文字、换行和位置'))
        self.apply.setEnabled(bool(marks) and (markdown(self.info) or self.enable_md.isChecked()))

    def accept(self):
        if not self.apply.isEnabled():return
        marks=self.options()
        targets=self.target.currentData()
        changes={}
        for i in self.indices:
            try:new=format_cue(self.rows[i],targets,marks,self.operation.currentIndex()!=0)
            except ValueError as exc:
                self.note.setText(f'第 {i+1} 句 · {exc} 本次未修改任何字幕。')
                return
            if new!=self.rows[i]:changes[i]=new
        self.updated=changes
        super().accept()

