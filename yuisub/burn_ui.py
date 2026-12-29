"""Snapshot-based MP4 export. The editor stays usable during encoding."""
from pathlib import Path
from fractions import Fraction
import math
from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtMultimedia import QMediaMetaData
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFormLayout, QLabel,
    QLineEdit, QProgressBar, QSpinBox, QVBoxLayout, QMessageBox)
from shiboken6 import isValid

from .audio import Control
from .burn import (burn, frame, CODECS, ENGINES, QUALITY, RESOLUTIONS, RATES, ASPECTS, FITS,
                   fitted_size, recommended_kbps)
from .jobs import run
from .storage import MODES
from .style_ui import btn, caption, row, DIALOG_STYLE


def choices(items,initial=0):
    combo=QComboBox()
    combo.addItems(items)
    combo.setCurrentIndex(initial)
    return combo


def source_specs(parent):
    tracks=parent.player.videoTracks()
    track=tracks[0] if tracks else parent.player.metaData()
    size=track.value(QMediaMetaData.Key.Resolution)
    dims=(size.width(),size.height()) if size and not size.isEmpty() else None
    orientation=track.stringValue(QMediaMetaData.Key.Orientation)
    if dims and ('90' in orientation or '270' in orientation):dims=dims[::-1]
    display=parent.video.video_size
    if not dims and display and not display.isEmpty():dims=display.width(),display.height()
    fps=track.value(QMediaMetaData.Key.VideoFrameRate) or 0
    return dims,float(fps) if math.isfinite(fps) and fps>0 else None


class BurnDialog(QDialog):
    updated=Signal(int,str,object)

    def __init__(self,parent):
        super().__init__(parent)
        self.setWindowTitle('烧录字幕到视频')
        self.setStyleSheet(DIALOG_STYLE)
        self.setWindowModality(Qt.WindowModal)
        self.setMinimumWidth(560)
        self.busy=False
        self.control=None
        self.generation=0
        self.media=Path(parent.media_path)
        self.rows=parent.rows
        self.info=parent._render_info()
        self.duration=parent.player.duration() or parent.timeline.duration
        self.selected=parent.selected
        self.position=parent.player.position()
        content=parent.output_content.currentIndex()
        if content==2 and parent.preview_mode!=parent.OUTPUT and not any(r.dst for r in self.rows):
            content=0
        self.mode=choices(MODES,content)
        self.mode.currentIndexChanged.connect(parent.output_content.setCurrentIndex)
        self.codec=choices(CODECS)
        self.quality=choices(QUALITY,1)
        self.engine=choices(ENGINES)
        self.source_size,self.source_fps=source_specs(parent)
        # The sink accounts for non-square pixels, e.g. 720x576 PAL widescreen.
        display=parent.video.video_size
        self.display_size=(display.width(),display.height()) if display and not display.isEmpty() else self.source_size
        self.has_audio=parent.player.hasAudio()
        self.aspect=QComboBox()
        self.fit=QComboBox()
        for widget,options,chosen in ((self.aspect,ASPECTS,parent.output_aspect),
                                      (self.fit,FITS,parent.output_fit)):
            for value,label in options.items():widget.addItem(label,value)
            widget.setCurrentIndex(widget.findData(chosen))
        self.fit.setToolTip('完整画面保留原片并补黑边。居中裁切会舍弃画面边缘。字幕按最终画幅重新绘制。')
        self.resolution=QComboBox()
        self.load_sizes(parent.output_resolution)
        self.fps=QComboBox()
        self.fps.addItem('跟随原片'+(f'  {self.source_fps:.3f}'.rstrip('0').rstrip('.') if self.source_fps else ''))
        for rate in RATES:
            value=f'{float(Fraction(rate)):.3f}'.rstrip('0').rstrip('.')
            self.fps.addItem(value+' fps',rate)
        self.fps.setToolTip('跟随原片会保留可变帧率。指定帧率时复制或丢弃画面，播放速度不变。')
        self.rate_mode=choices(['推荐码率','手动指定','恒定质量'])
        self.bitrate=QSpinBox()
        self.bitrate.setRange(100,200000)
        self.bitrate.setSingleStep(500)
        self.bitrate.setSuffix(' kbps')
        self.bitrate.setToolTip('目标平均视频码率，实际值随画面复杂度变化。')
        self.estimate=caption('')
        for widget in (self.resolution,self.fps,self.codec,self.quality,self.rate_mode):
            widget.currentIndexChanged.connect(self.refresh_rate)
        self.bitrate.valueChanged.connect(self.refresh_rate)
        self.aspect.currentIndexChanged.connect(self.change_aspect)
        self.fit.currentIndexChanged.connect(self.sync_canvas)
        self.resolution.currentIndexChanged.connect(self.sync_canvas)
        self.refresh_rate()
        filename=self.media.with_name(self.media.stem+'_字幕.mp4')
        self.target=QLineEdit(str(filename))
        self.target.setCursorPosition(len(self.target.text()))
        self.browse=btn('另存为…',self.choose)
        self.preview=btn('单帧预览',self.preview_frame)
        self.start=btn('开始烧录',self.launch,True)
        self.stop=btn('取消烧录',self.cancel)
        self.stop.hide()
        self.dismiss=btn('关闭',self.reject)
        self.status=caption('字幕将写入新的 MP4，原视频不会被覆盖。')
        self.status.setTextFormat(Qt.PlainText)
        self.progress=QProgressBar()
        self.progress.setFixedHeight(8)
        self.progress.setTextVisible(False)
        self.progress.hide()
        body=QVBoxLayout(self)
        body.setContentsMargins(22,20,22,20)
        body.setSpacing(15)
        title=caption(self.media.name,'section')
        title.setTextFormat(Qt.PlainText)
        body.addWidget(title)
        form=QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setVerticalSpacing(12)
        form.addRow('字幕内容',self.mode)
        form.addRow('输出画幅',row(self.aspect,'适配',self.fit))
        form.addRow('分辨率',row(self.resolution,'帧率',self.fps))
        form.addRow('视频编码',row(self.codec,'画质',self.quality))
        form.addRow('视频码率',row(self.rate_mode,self.bitrate))
        form.addRow('',self.estimate)
        form.addRow('硬件加速',self.engine)
        form.addRow('输出文件',row(self.target,self.browse))
        body.addLayout(form)
        body.addWidget(self.status)
        body.addWidget(self.progress)
        body.addLayout(row(self.preview,None,self.stop,self.dismiss,self.start))
        self.updated.connect(self.update_progress,Qt.QueuedConnection)

    def output_size(self,resolution):
        size=self.display_size if resolution else self.source_size
        return fitted_size(*(size or (1920,1080)),resolution,self.aspect.currentData())

    def load_sizes(self,chosen):
        fixed=self.aspect.currentData()!='source'
        self.fit.setEnabled(fixed)
        self.resolution.blockSignals(True)
        self.resolution.clear()
        if not fixed:
            self.resolution.addItem('跟随原片'+('  %d × %d'%self.source_size if self.source_size else ''))
        for height in RESOLUTIONS:
            w,h=self.output_size(height)
            self.resolution.addItem(f'{height}p   {w} × {h}',height)
        self.resolution.setCurrentIndex(max(0,self.resolution.findData(chosen or (1080 if fixed else None))))
        self.resolution.blockSignals(False)

    def change_aspect(self):
        self.load_sizes(self.resolution.currentData() if self.aspect.currentData()!='source' else None)
        self.refresh_rate()
        self.sync_canvas()

    def sync_canvas(self):
        parent=self.parent()
        parent.output_resolution=self.resolution.currentData()
        parent.output_aspect=self.aspect.currentData()
        parent.output_fit=self.fit.currentData()
        if parent.preview_mode==parent.OUTPUT:parent.set_preview_mode(parent.OUTPUT)

    def refresh_rate(self):
        mode=self.rate_mode.currentIndex()
        dims=self.output_size(self.resolution.currentData())
        fps=self.fps.currentData()
        fps=float(Fraction(fps)) if fps else (self.source_fps or 30)
        suggested=recommended_kbps(dims,fps,self.codec.currentIndex(),self.quality.currentIndex())
        self.quality.setEnabled(mode!=1)
        self.bitrate.setVisible(mode!=2)
        self.bitrate.setReadOnly(mode!=1)
        self.bitrate.setButtonSymbols(QSpinBox.PlusMinus if mode==1 else QSpinBox.NoButtons)
        if mode==0:
            self.bitrate.blockSignals(True)
            self.bitrate.setValue(suggested)
            self.bitrate.blockSignals(False)
        if mode==2:
            self.estimate.setText('由编码器按画质分配码率，输出大小随画面变化。')
            return
        audio=192 if self.has_audio else 0
        mb=(self.bitrate.value()+audio)*self.duration/8_000_000
        size=f'{mb/1000:.2f} GB' if mb>=1000 else f'{mb:.1f} MB'
        hint=f'建议 {suggested} kbps' if mode else '根据分辨率、帧率和编码推荐'
        self.estimate.setText(f'{hint}   ·   预计约 {size}'+('（含首条音轨）' if audio else ''))

    def choose(self):
        path,_=QFileDialog.getSaveFileName(self,'保存新视频',self.target.text(),'MP4 (*.mp4)',
                                           options=QFileDialog.DontConfirmOverwrite)
        if path:self.target.setText(path)

    def preview_frame(self):
        mode=self.mode.currentIndex()
        resolution=self.resolution.currentData()
        aspect,fit=self.aspect.currentData(),self.fit.currentData()
        fps=self.fps.currentData()
        ms=self.position
        if self.selected>=0:
            cue=self.rows[self.selected]
            if not cue.start<=ms<cue.end:ms=(cue.start+cue.end)//2
        self.preview.setEnabled(False)
        self.preview.setText('正在渲染…')
        generation=self.generation
        def show(result):
            if not isValid(self) or generation!=self.generation:return
            self.preview.setText('单帧预览')
            self.preview.setEnabled(True)
            if isinstance(result,str):
                QMessageBox.warning(self,'无法预览',result)
                return
            dialog=QDialog(self)
            body=QVBoxLayout(dialog)
            label=QLabel()
            limit=self.screen().availableGeometry().size()*.8
            picture=QPixmap.fromImage(QImage.fromData(result))
            dialog.setWindowTitle(f'烧录预览 · {picture.width()} × {picture.height()} · {ms/1000:.3f} 秒 · {MODES[mode]}')
            shape=picture.size() if resolution or not self.display_size else QSize(*self.display_size)
            label.setPixmap(picture.scaled(shape.scaled(limit,Qt.KeepAspectRatio),Qt.IgnoreAspectRatio,Qt.SmoothTransformation))
            body.addWidget(label)
            dialog.exec()
        run(lambda:frame(self.media,self.rows,self.info,mode,ms,resolution,fps,aspect=aspect,fit=fit),show,show)

    def launch(self):
        if self.busy:return
        target=Path(self.target.text().strip())
        if not target.is_absolute() or target.suffix.lower()!='.mp4' or not target.parent.is_dir():
            QMessageBox.warning(self,'输出路径','请选择已有文件夹中的新 MP4 文件。')
            return
        if target.exists() or target.is_symlink():
            QMessageBox.warning(self,'文件已存在','请使用一个新的文件名，以免覆盖已有视频。')
            return
        from .styling import channels
        if not any(r.start<self.duration and channels(r,self.mode.currentIndex()) for r in self.rows):
            QMessageBox.warning(self,'没有可烧录的字幕','视频时长内没有对应的字幕，请检查字幕内容和时间轴。')
            return
        self.generation+=1
        self.control=Control()
        self.busy=True
        for w in (self.mode,self.codec,self.engine,self.quality,self.target,self.browse,
                  self.aspect,self.fit,self.resolution,self.fps,self.rate_mode,self.bitrate):w.setEnabled(False)
        self.preview.hide()
        self.stop.show()
        self.dismiss.setText('后台运行')
        self.start.hide()
        self.progress.setValue(0)
        self.progress.show()
        self.hide()
        self.setWindowModality(Qt.NonModal)
        self.show()
        self.update_progress(0,'准备字幕',None)
        args=(self.media,target,self.rows,self.info,self.mode.currentIndex(),self.duration,
              self.codec.currentIndex(),self.quality.currentIndex(),self.engine.currentIndex(),
              self.control,self.updated.emit)
        options=dict(resolution=self.resolution.currentData(),fps=self.fps.currentData(),
                     aspect=self.aspect.currentData(),fit=self.fit.currentData(),
                     bitrate=None if self.rate_mode.currentIndex()==2 else self.bitrate.value())
        run(lambda:burn(*args,**options),lambda path:self.finish(True,path),lambda msg:self.finish(False,msg))

    def update_progress(self,percent,engine,eta):
        if not self.busy or self.control.cancel.is_set():return
        self.progress.setValue(percent)
        left=f'  ·  预计剩余 {eta//60:02}:{eta%60:02}' if eta is not None else ''
        self.status.setText(f'{engine}  ·  {percent}%{left}   使用开始烧录时的字幕快照')
        self.parent().burn_status.setText(f'烧录 {percent}%')
        self.parent().burn_status.show()

    def finish(self,success,message):
        self.busy=False
        self.parent().burn_status.hide()
        if success:text='烧录完成，已保存到 '+message
        elif self.control.cancel.is_set():text='烧录已取消，未保留半成品。'
        else:text='烧录失败  '+message
        self.parent().statusBar().showMessage(text,15000)
        if not success and not self.control.cancel.is_set():
            QMessageBox.warning(self.parent(),'烧录失败',message)
        self.accept()

    def cancel(self):
        if not self.busy:return
        self.control.stop()
        self.stop.setEnabled(False)
        self.status.setText('正在取消并清理临时文件…')

    def reject(self):
        if self.busy:self.hide()
        else:
            self.generation+=1
            super().reject()

    def closeEvent(self,event):
        if self.busy:
            self.hide()
            event.ignore()
        else:super().closeEvent(event)

