import os
import re
import sys
from bisect import bisect_right
from pathlib import Path
from uuid import uuid4

from PySide6.QtCore import (QCoreApplication, QEvent, QItemSelection, QItemSelectionModel,
                            QPointF, QRect, QRectF, QSize, Signal, Qt, QSettings, QTimer, QUrl)
from PySide6.QtGui import QAction, QActionGroup, QColor, QFont, QIcon, QImage, QKeySequence, QPainter, QPalette, QPen
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox,
    QCheckBox, QFileDialog, QFormLayout, QHeaderView, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
    QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSlider, QSpinBox,
    QSplitter, QStyle, QStyledItemDelegate, QTableView, QVBoxLayout, QWidget)

from . import VERSION
from .fonts import SC, JP, register_fonts
from .folders import import_folder, recent_projects, remember_import
from .audio import Control, extract, probe
from .history import History
from .jobs import run
from .model import Cue, Table, clock, milliseconds
from .storage import ENC, MEDIA, MODES, SUBS, export, project, read, native_ass
from .timeline import Timeline
from .translation import load as load_translation, plan as plan_translation
from .waveform import generate
from .welcome import AuthorDialog, ChangelogDialog, GuideDialog, ICON, remember_project
from .styling import ass_plain, plain, formatted, markdown, channels, apply_position, position
from .style_ui import StyleDialog, SyntaxDialog, LayerRenderer, make_layer
from .position_ui import PositionDialog, ink
from .markup_ui import MarkupDialog
from .burn import ASPECTS, FITS, canvas_size
from .burn_ui import BurnDialog

# Qt's generated plugin search path can be split at commas in the ZIP's
# extraction directory. Give Qt the exact directory before QApplication.
if (Path(sys.prefix)/'python312._pth').is_file():
    QCoreApplication.setLibraryPaths([str(Path(sys.prefix)/'Lib/site-packages/PySide6/plugins')])


def dark_window_frame(widget):
    """Style the native Windows caption without replacing the system controls."""
    if sys.platform!='win32' or QApplication.platformName()!='windows':return
    hwnd=widget.effectiveWinId()
    if not hwnd:return
    import ctypes
    try:
        setter=ctypes.windll.dwmapi.DwmSetWindowAttribute
        def set_attr(key,value):
            data=ctypes.c_uint32(value)
            return setter(ctypes.c_void_p(hwnd),key,ctypes.byref(data),ctypes.sizeof(data))

        hints=QApplication.styleHints()
        high_contrast=hints.accessibility().contrastPreference()==Qt.ContrastPreference.HighContrast
        # DWMWA_USE_IMMERSIVE_DARK_MODE was 19 on older Windows 10 builds.
        if set_attr(20,int(not high_contrast))!=0:set_attr(19,int(not high_contrast))
        if sys.getwindowsversion().build>=22000:
            # Windows 11 border, caption and text use COLORREF (0x00BBGGRR).
            for key,color in ((34,0x3B3734),(35,0x211F1D),(36,0xEBEAE8)):
                set_attr(key,0xFFFFFFFF if high_contrast else color)
    except (AttributeError,OSError,RuntimeError):
        pass  # Leave the system frame intact when DWM is unavailable.


class ExportDialog(QDialog):
    def __init__(self,parent,folder,name,mode):
        super().__init__(parent)
        self.setWindowTitle('导出字幕')
        self.setMinimumWidth(540)
        self.output_path=''
        self.folder=QLineEdit(folder)
        browse=QPushButton('选择…')
        browse.clicked.connect(self._browse)
        folder_widget=QWidget();folder_layout=QHBoxLayout(folder_widget)
        folder_layout.setContentsMargins(0,0,0,0)
        folder_layout.addWidget(self.folder,1);folder_layout.addWidget(browse)
        self.name=QLineEdit(name)
        self.format=QComboBox()
        for label,ext in [('SRT 字幕','.srt'),('WebVTT 字幕','.vtt'),('ASS 字幕','.ass'),('SSA 字幕','.ssa'),('TXT 纯文本','.txt')]:
            self.format.addItem(label,ext)
        self.mode=QComboBox();self.mode.addItems(MODES);self.mode.setCurrentIndex(mode)
        self.encoding=QComboBox();self.encoding.addItems(ENC)
        self.target=QLabel()
        self.target.setWordWrap(True)
        self.target.setMaximumWidth(440)
        form=QFormLayout();form.addRow('保存文件夹',folder_widget)
        form.addRow('文件名称',self.name)
        form.addRow('文件格式',self.format)
        form.addRow('字幕内容',self.mode)
        form.addRow('文本编码',self.encoding)
        form.addRow('输出路径',self.target)
        buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText('导出')
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        layout=QVBoxLayout(self);layout.addLayout(form);layout.addWidget(buttons)
        self.folder.textChanged.connect(self._preview)
        self.name.textChanged.connect(self._preview)
        self.format.currentIndexChanged.connect(self._preview)
        self._preview()

    def _browse(self):
        folder=QFileDialog.getExistingDirectory(self,'选择导出文件夹',self.folder.text())
        if folder:self.folder.setText(folder)

    def _preview(self):
        self.target.setText(str(Path(self.folder.text())/(self.name.text()+self.format.currentData())))

    def _accept(self):
        folder=Path(self.folder.text()).expanduser()
        name=self.name.text().strip()
        if not folder.is_dir():
            QMessageBox.warning(self,'导出路径','请选择已经存在的文件夹');return
        if not name or name in ('.','..') or any(char in name for char in '\\/:*?"<>|') or name.endswith(('.',' ')):
            QMessageBox.warning(self,'文件名称','请输入不含扩展名的有效文件名');return
        self.output_path=str(folder/(name+self.format.currentData()))
        self.accept()


class SubtitleOverlay(QWidget):
    dragStarted=Signal()
    moved=Signal(str,int,int)

    def __init__(self):
        super().__init__()
        self.setObjectName('videoStage')
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.sink=QVideoSink(self)
        self.sink.videoFrameChanged.connect(self._frame)
        self.sink.videoSizeChanged.connect(lambda:self.set_video_size(self.sink.videoSize()))
        self.image=QImage()
        self.layer=QImage()
        self.video_size=None
        self.canvas=None
        self.fit='pad'
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.ClickFocus)
        self.drag=None
        self.hover=False
        self.offset=QPointF()
        self.bounds=QRectF()
        self.uid=None
        self.label=QLabel(self)
        self.label.setObjectName('subtitlePreview')
        self.label.setWordWrap(True)
        self.label.setTextFormat(Qt.PlainText)
        self.label.setAlignment(Qt.AlignCenter)
        self.label.hide()

    def videoSink(self):
        return self.sink

    def _frame(self,frame):
        self.image=frame.toImage() if frame.isValid() else QImage()
        self.update()

    def picture_size(self):
        if self.canvas:return self.canvas
        if self.video_size and not self.video_size.isEmpty():return self.video_size
        if not self.image.isNull():return self.image.size()
        return QSize(960,540)

    def picture(self):
        size=self.picture_size().scaled(self.size(),Qt.KeepAspectRatio)
        return QRectF((self.width()-size.width())//2,(self.height()-size.height())//2,size.width(),size.height())

    def draw_picture(self,painter,area):
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.fillRect(area,Qt.black)
        if self.image.isNull():return
        target=QRectF(area)
        if self.canvas:
            size=self.video_size if self.video_size and not self.video_size.isEmpty() else self.image.size()
            mode=Qt.KeepAspectRatioByExpanding if self.fit=='crop' else Qt.KeepAspectRatio
            target.setSize(size.toSizeF().scaled(area.size(),mode))
            target.moveCenter(area.center())
        painter.drawImage(target,self.image)

    def sample_frame(self):
        if not self.canvas:return self.image
        size=self.canvas.scaled(QSize(1920,1080),Qt.KeepAspectRatio)
        img=QImage(size,QImage.Format_RGB32)
        p=QPainter(img)
        self.draw_picture(p,QRectF(img.rect()))
        p.end()
        return img

    def set_layer(self,image,uid=None,point=None):
        self.layer=image
        self.uid=uid
        self.drag=None
        self.hover=False
        self.offset=QPointF()
        self.bounds=ink(image) if uid and not image.isNull() else QRectF()
        self.anchor=point
        self.unsetCursor()
        self.update()

    def block(self):
        if self.bounds.isEmpty():return QRectF()
        area=self.picture()
        sx=area.width()/self.layer.width()
        sy=area.height()/self.layer.height()
        b=self.bounds
        return QRectF(area.x()+b.x()*sx,area.y()+b.y()*sy,b.width()*sx,b.height()*sy)

    def mousePressEvent(self,event):
        if event.button()==Qt.LeftButton and self.uid and self.block().adjusted(-4,-4,4,4).contains(event.position()):
            uid=self.uid
            self.dragStarted.emit()
            if self.uid!=uid:return
            self.drag=event.position()
            self.setCursor(Qt.ClosedHandCursor)
            self.update()
        else:super().mousePressEvent(event)

    def mouseMoveEvent(self,event):
        if self.drag is None:
            hit=bool(self.uid and not self.bounds.isEmpty() and self.block().adjusted(-4,-4,4,4).contains(event.position()))
            if hit!=self.hover:
                self.hover=hit
                self.setCursor(Qt.OpenHandCursor if hit else Qt.ArrowCursor)
                self.update()
            return
        delta=event.position()-self.drag
        b=self.block()
        area=self.picture().adjusted(1,1,-1,-1)
        self.offset=QPointF(min(area.right()-b.right(),max(area.left()-b.left(),delta.x())),
                            min(area.bottom()-b.bottom(),max(area.top()-b.top(),delta.y())))
        self.update()

    def mouseReleaseEvent(self,event):
        if event.button()!=Qt.LeftButton or self.drag is None:return super().mouseReleaseEvent(event)
        self.mouseMoveEvent(event)
        area=self.picture()
        start=self.block().center()-area.topLeft()
        if self.anchor and not self.canvas:
            start=QPointF(self.anchor[0]*area.width()/1000,self.anchor[1]*area.height()/1000)
        dest=start+self.offset
        moved=self.offset.manhattanLength()>=2
        self.cancel_drag()
        if moved:
            self.moved.emit(self.uid,min(1000,max(0,round(dest.x()*1000/area.width()))),
                            min(1000,max(0,round(dest.y()*1000/area.height()))))

    def leaveEvent(self,event):
        if self.drag is None:self.cancel_drag()
        super().leaveEvent(event)

    def cancel_drag(self):
        self.drag=None
        self.hover=False
        self.offset=QPointF()
        self.unsetCursor()
        self.update()

    def paintEvent(self,event):
        painter=QPainter(self)
        painter.fillRect(self.rect(),QColor('#14181b') if self.canvas else Qt.black)
        area=self.picture()
        painter.setClipRect(area)
        self.draw_picture(painter,area)
        if not self.layer.isNull():
            painter.drawImage(area.translated(self.offset),self.layer)
            if self.hover or self.drag is not None:
                painter.setPen(QPen(QColor('#87dadd'),1,Qt.DashLine))
                painter.drawRoundedRect(self.block().translated(self.offset).adjusted(-4,-4,4,4),3,3)

    def setFullScreen(self,enabled):
        if enabled and not self.isFullScreen():
            self._normal_parent=self.parentWidget()
            self.setParent(None)
            self.setWindowFlag(Qt.Window,True)
            self.showFullScreen()
        elif not enabled and self.isFullScreen():
            self.showNormal()
            self.setWindowFlag(Qt.Window,False)
            self.setParent(self._normal_parent)
            self._normal_parent.layout().insertWidget(0,self)
            self.show()

    def keyPressEvent(self,event):
        if event.key()==Qt.Key_Escape and self.drag is not None:
            self.cancel_drag()
        elif event.key()==Qt.Key_Escape and self.isFullScreen():
            self.setFullScreen(False)
        else:
            super().keyPressEvent(event)

    def set_video_size(self,size):
        self.video_size=size
        self.place_label()

    def resizeEvent(self,event):
        super().resizeEvent(event)
        self.place_label()

    def place_label(self):
        width,height=self.width(),self.height()
        if width<100 or height<100:return
        size=self.video_size
        ratio=size.width()/size.height() if size and size.width()>0 and size.height()>0 else 16/9
        picture_width=min(width,height*ratio)
        picture_height=picture_width/ratio
        left=(width-picture_width)/2
        top=(height-picture_height)/2
        natural=max((self.label.fontMetrics().horizontalAdvance(line) for line in self.label.text().splitlines()),default=0)+38
        label_width=max(150,min(int(picture_width*.88),natural))
        label_height=self.label.heightForWidth(label_width)
        if label_height<1:label_height=self.label.sizeHint().height()
        label_height=min(max(34,label_height),int(picture_height*.48))
        bottom=top+picture_height-max(10,int(picture_height*.045))
        self.label.setGeometry(round(left+(picture_width-label_width)/2),round(bottom-label_height),label_width,label_height)


class ReviewDelegate(QStyledItemDelegate):
    def initStyleOption(self,option,index):
        super().initStyleOption(option,index)
        if option.state & QStyle.State_Selected:
            mark=index.model().rows[index.row()].note
            color={'已校对':'#296958','有疑问':'#805728'}.get(mark,'#35647a')
            option.palette.setColor(QPalette.Highlight,QColor(color))
            option.palette.setColor(QPalette.HighlightedText,Qt.white)

    def paint(self,painter,option,index):
        super().paint(painter,option,index)
        if index.column()==0 and option.state & QStyle.State_Selected:
            painter.fillRect(option.rect.adjusted(0,1,4-option.rect.width(),-1),QColor('#b6e6ff'))


class Window(QMainWindow):
    rates=(.25,.5,.6,.7,.75,.8,.9,1,1.25,1.5,1.75,2)
    REVIEW,OFF,OUTPUT=range(3)
    preview_names=('字幕预览','无预览','输出预览')
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f'YuiSub {VERSION}')
        self.setWindowIcon(QIcon(str(ICON)))
        register_fonts()
        self.setFont(QFont(SC,10))
        self.resize(1450, 900)
        self.setAcceptDrops(True)
        self.settings=QSettings('YuiSub','YuiSub')
        self.cache=Path(os.getenv('LOCALAPPDATA',str(Path.home()))) / 'YuiSub' / 'cache'
        try:
            self.cache.mkdir(parents=True,exist_ok=True)
            marker=self.cache/f'.write-{uuid4().hex}'
            with marker.open('xb'):pass
            marker.unlink()
        except OSError:
            self.cache=Path(__file__).resolve().parent.parent / '.local' / 'cache'
            self.cache.mkdir(parents=True,exist_ok=True)
        self.recovery=self.cache.parent / 'recovery.yuisub'
        self.rows=()
        self.info={'ext':'.srt','enc':'UTF-8','newline':'\r\n'}
        self.legacy_plain=False
        self.burn_dialog=None
        self.preview_key=None
        self.next_key=None
        self.queue=()
        self.source=''
        self.project_path=''
        self.media_path=''
        self.pending_media_path=''
        self.subs=[]
        self.selected=-1
        self.dirty=False
        self.generation=0
        self.subtitle_generation=0
        self.wave_control=None
        self.history=History()
        self.loop=None
        self.loop_enabled=False
        self.follow=True
        self.preview_mode=self.REVIEW
        self.output_aspect='source'
        self.output_fit='pad'
        self.output_resolution=None
        self.native_snapshot=None
        self.scrubbing=False
        self.current_position=0
        self.resume_position=None
        self.player=QMediaPlayer(self)
        self.audio=QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.audio.setVolume(.7)
        self.player.setPitchCompensation(True)
        self._build()
        self._actions()
        self._style()
        self.set_preview_mode(self.settings.value('preview_mode',self.REVIEW,type=int))
        self.video.sink.videoSizeChanged.connect(lambda:self._refresh_preview())
        self.video.sink.videoFrameChanged.connect(self._video_preview)
        self.player.positionChanged.connect(self._position)
        self.player.durationChanged.connect(self._duration)
        self.player.mediaStatusChanged.connect(self._resume_media)
        self.player.playbackStateChanged.connect(lambda state:self._refresh_preview())
        self.player.errorOccurred.connect(lambda error,msg:self.statusBar().showMessage('播放错误：'+msg,12000))
        self.timer=QTimer(self)
        self.timer.timeout.connect(self._autosave)
        self.timer.start(30000)
        QApplication.instance().installEventFilter(self)
        self._restore()

    def start(self):
        available=self.screen().availableGeometry()
        if self.width()>available.width() or self.height()+40>available.height():
            self.showMaximized()
        else:
            self.show()
        if self.recovery.is_file():
            self.statusBar().showMessage('有未保存的编辑，可从「文件 → 最近项目」恢复。')
        return True

    def _build(self):
        self.video=SubtitleOverlay()
        self.video.dragStarted.connect(self._start_subtitle_drag)
        self.video.moved.connect(self._place_dragged)
        self.video_stage=self.video
        self.overlay=self.video
        self.subtitle_preview=self.video.label
        self.layer_renderer=LayerRenderer(self)
        self.layer_renderer.ready.connect(self._show_layer)
        self.layer_renderer.failed.connect(lambda msg:self.statusBar().showMessage('样式预览失败：'+msg,6000))
        self.player.setVideoOutput(self.video.videoSink())
        self.video.setContextMenuPolicy(Qt.CustomContextMenu)
        self.video.customContextMenuRequested.connect(self._video_menu)
        self.time=QLabel('00:00:00.000 / 00:00:00.000')
        self.time.setMinimumWidth(240)
        self.volume=QSlider(Qt.Horizontal)
        self.volume.setRange(0,100);self.volume.setValue(70)
        self.volume.setMaximumWidth(100)
        self.volume.valueChanged.connect(lambda v:self.audio.setVolume(v/100))
        self.progress=QSlider(Qt.Horizontal)
        self.progress.setRange(0,1000)
        self.progress.sliderPressed.connect(lambda:setattr(self,'scrubbing',True))
        self.progress.sliderReleased.connect(self._scrub_finished)
        self.progress.sliderMoved.connect(lambda value:self.time.setText(clock(value)+' / '+clock(self.player.duration())))
        self.preview_buttons=QButtonGroup(self)
        selector=QHBoxLayout()
        selector.setSpacing(0)
        tips=('校对用纯文字，暂停时显示选中字幕，字号不影响成片。',
              '隐藏 YuiSub 叠加的字幕，只看原片。',
              '拖动画面中的字幕调整位置，多选后一起移动。右键视频可设置输出画幅。')
        for index,name in enumerate(self.preview_names):
            button=QPushButton(name)
            button.setObjectName('previewMode')
            button.setProperty('end',('left','middle','right')[index])
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.setToolTip(tips[index])
            self.preview_buttons.addButton(button,index)
            selector.addWidget(button)
        self.preview_buttons.idClicked.connect(self.set_preview_mode)
        self.output_content=QComboBox()
        self.output_content.setFocusPolicy(Qt.TabFocus)
        self.output_content.addItems(MODES)
        self.output_content.setCurrentIndex(2)
        self.output_content.setToolTip('输出预览的原文和译文顺序，与烧录窗口同步')
        self.output_content.currentIndexChanged.connect(self._content_changed)
        self.preview_minus=QPushButton('−')
        self.preview_plus=QPushButton('+')
        for button in (self.preview_minus,self.preview_plus):
            button.setFixedSize(30,27)
            button.setToolTip('只调整校对文字的大小，不影响输出')
        self.preview_minus.clicked.connect(lambda:self._change_preview_size(-1))
        self.preview_plus.clicked.connect(lambda:self._change_preview_size(1))
        self.preview_value_label=QLabel()
        self.preview_value_label.setObjectName('previewSizeValue')
        self.preview_value_label.setFixedWidth(45)
        self.preview_value_label.setAlignment(Qt.AlignCenter)
        self._set_preview_size(int(self.settings.value('preview_size',22)))
        progress_row=QHBoxLayout()
        progress_row.setContentsMargins(3,0,3,0)
        progress_row.setSpacing(8)
        # Keep the same slot even when no preview controls are visible.
        self.preview_slot=QWidget()
        self.preview_slot.setFixedSize(120,32)
        slot_row=QHBoxLayout(self.preview_slot)
        slot_row.setContentsMargins(0,0,0,0)
        slot_row.setSpacing(4)
        self.review_controls=(self.preview_minus,self.preview_value_label,self.preview_plus)
        for control in self.review_controls:slot_row.addWidget(control)
        slot_row.addWidget(self.output_content)
        progress_row.addWidget(self.progress,1)
        progress_row.addWidget(self.preview_slot)
        progress_row.addLayout(selector)
        controls=QHBoxLayout()
        for label,fn in [('◀',lambda:self.seek(self.player.position()-2000)),('▶ / Ⅱ',self.toggle),('■',self.player.stop),('▶',lambda:self.seek(self.player.position()+2000)),('◀帧',lambda:self.frame(-1)),('帧▶',lambda:self.frame(1))]:
            b=QPushButton(label);b.clicked.connect(fn);controls.addWidget(b)
        controls.addWidget(self.time,1);controls.addWidget(QLabel('音量'));controls.addWidget(self.volume)
        vp=QWidget();vl=QVBoxLayout(vp);vl.setContentsMargins(0,0,0,0)
        vl.setSpacing(2)
        vl.addWidget(self.video_stage,1);vl.addLayout(progress_row);vl.addLayout(controls)

        self.prev=QLabel('上一条')
        self.next=QLabel('下一条')
        self.src=QPlainTextEdit();self.dst=QPlainTextEdit()
        for box in (self.src,self.dst):
            box.setContextMenuPolicy(Qt.CustomContextMenu)
            box.customContextMenuRequested.connect(lambda p,box=box:self._markup_menu(box,p))
        self.src.setPlaceholderText('原文 / 日语')
        self.dst.setPlaceholderText('译文 / 中文')
        self.src.textChanged.connect(lambda:self._text('src',self.src))
        self.dst.textChanged.connect(lambda:self._text('dst',self.dst))
        self.start_edit=QLineEdit();self.end_edit=QLineEdit()
        for box in (self.start_edit,self.end_edit):box.setMaximumHeight(30)
        self.start_edit.editingFinished.connect(lambda:self._time_edit('start',self.start_edit))
        self.end_edit.editingFinished.connect(lambda:self._time_edit('end',self.end_edit))
        times=QHBoxLayout()
        times.addWidget(QLabel('开始'));times.addWidget(self.start_edit)
        times.addWidget(QLabel('结束'));times.addWidget(self.end_edit)
        for label,fn in [('取起点',lambda:self.set_edge('start')),('取终点',lambda:self.set_edge('end'))]:
            b=QPushButton(label);b.clicked.connect(fn);times.addWidget(b)
        listen=QHBoxLayout()
        for label,fn in [('播放本句',self.play_cue)]:
            b=QPushButton(label);b.clicked.connect(fn);listen.addWidget(b)
        speeds=QHBoxLayout()
        speeds.setSpacing(2)
        self.slower=QPushButton('−')
        self.speed=QPushButton('1×')
        self.faster=QPushButton('+')
        self.speed.setObjectName('playbackRate')
        for button,tip in ((self.slower,'降低倍速'),(self.speed,'恢复正常速度（1×）'),(self.faster,'提高倍速')):
            button.setToolTip(tip)
            button.setAccessibleName(tip)
            button.setFixedWidth(66 if button is self.speed else 30)
            speeds.addWidget(button)
        self.slower.clicked.connect(lambda:self._set_rate(self.rate_index-1))
        self.faster.clicked.connect(lambda:self._set_rate(self.rate_index+1))
        self.speed.clicked.connect(lambda:self._set_rate(self.rates.index(1)))
        self._set_rate(self.rates.index(1))
        listen.addLayout(speeds)
        for label,fn in [('循环本句',self.toggle_loop),('上一句',lambda:self.navigate(-1)),('下一句',lambda:self.navigate(1))]:
            b=QPushButton(label);b.clicked.connect(fn);listen.addWidget(b)
        self.mode=QComboBox();self.mode.addItems(['日中双语','单语原文','原文只读','仅时间轴'])
        self.mode.currentIndexChanged.connect(self._mode)
        self.mode.setMaximumWidth(180)
        ep=QWidget();el=QVBoxLayout(ep);el.setContentsMargins(8,4,8,4);el.setSpacing(3)
        edit_header=QHBoxLayout()
        self.review_title=QLabel('单句校对')
        self.review_title.setObjectName('panelTitle')
        edit_header.addWidget(self.review_title)
        self.batch_menu=QMenu('批量选择',self)
        self.batch_menu.aboutToShow.connect(self._populate_selection_menu)
        self.select_button=QPushButton('批量选择')
        self.select_button.setMenu(self.batch_menu)
        self.select_button.setToolTip('Ctrl 点选多句，Shift 连选，字幕列表中按 Ctrl+A 全选')
        edit_header.addWidget(self.select_button)
        edit_header.addStretch(1)
        self.batch_label=QLabel('批量编辑')
        self.batch_label.setObjectName('batchLabel')
        self.batch_label.setToolTip('右侧操作作用于选中的字幕，自动跳过锁定行。Ctrl+Z 可整批撤销。')
        edit_header.addWidget(self.batch_label)
        self.batch_buttons={}
        for mark,tint in zip(Table.marks,('#cbd7df','#94e0bf','#ffd08a')):
            button=QPushButton(mark)
            button.setStyleSheet(f'QPushButton {{color:{tint};padding:3px 6px}}')
            button.setToolTip(f'将选中的字幕统一标为「{mark}」')
            button.clicked.connect(lambda checked=False,m=mark:self.mark_selection(m))
            self.batch_buttons[mark]=button
            edit_header.addWidget(button)
        self.move_selection=QPushButton('统一位置')
        self.move_selection.clicked.connect(self.edit_position)
        edit_header.addWidget(self.move_selection)
        self.markup_selection=QPushButton('Markdown…')
        self.markup_selection.setToolTip('批量应用或移除行内格式 · Ctrl+Shift+M')
        self.markup_selection.clicked.connect(self.batch_markup)
        edit_header.addWidget(self.markup_selection)
        edit_header.addWidget(self.mode)
        el.addLayout(edit_header);el.addWidget(self.prev)
        el.addWidget(QLabel('原文'));el.addWidget(self.src,1)
        el.addWidget(QLabel('译文'));el.addWidget(self.dst,1)
        el.addLayout(times);el.addLayout(listen);el.addWidget(self.next)

        self.table_model=Table()
        self.table_model.edited.connect(self._change)
        self.table=QTableView()
        self.selection_gesture=False
        self.table.setModel(self.table_model)
        self.table.setItemDelegate(ReviewDelegate(self.table))
        self.table.setEditTriggers(QTableView.DoubleClicked|QTableView.EditKeyPressed)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.ExtendedSelection)
        self.table.verticalHeader().setDefaultSectionSize(24)
        for col,width in enumerate((42,96,96,88,160,160,72)):
            self.table.setColumnWidth(col,width)
        self.table.horizontalHeader().setSectionResizeMode(4,QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(5,QHeaderView.Stretch)
        self.table.selectionModel().currentRowChanged.connect(lambda current,previous:self.select(current.row()) if current.isValid() else None)
        self.table.selectionModel().selectionChanged.connect(self._selection_header)
        self.table_model.modelReset.connect(self._selection_header)
        self._selection_header()
        self.table.doubleClicked.connect(lambda ix:self.seek(self.rows[ix.row()].start) if ix.isValid() else None)
        self.table.clicked.connect(self._table_click)
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.timeline=Timeline()
        self.timeline.seek.connect(self.seek)
        self.timeline.select.connect(self.select)
        self.timeline.change.connect(self._change)
        self.timeline.create.connect(self._wave_create)
        self.timeline.setContextMenuPolicy(Qt.CustomContextMenu)
        self.timeline.customContextMenuRequested.connect(self._timeline_menu)
        self.right=QSplitter(Qt.Vertical);self.right.addWidget(self.table);self.right.addWidget(ep)
        self.right.setSizes([390,300])
        self.top=QSplitter(Qt.Horizontal);self.top.addWidget(vp);self.top.addWidget(self.right)
        self.top.setSizes([800,650])
        self.main_split=QSplitter(Qt.Vertical)
        self.main_split.addWidget(self.top);self.main_split.addWidget(self.timeline)
        self.main_split.setSizes([700,190])
        self.setCentralWidget(self.main_split)
        # Mouse clicks return to playback shortcuts. Tab still enables keyboard controls.
        for control in self.main_split.findChildren(QWidget):
            if isinstance(control,(QPushButton,QCheckBox,QSlider)):
                control.setFocusPolicy(Qt.TabFocus)
        self.statusBar().showMessage('就绪 · 打开视频或字幕开始编辑')
        self.burn_status=QPushButton('烧录')
        self.burn_status.clicked.connect(self.open_burn)
        self.statusBar().addPermanentWidget(self.burn_status)
        self.burn_status.hide()

    def _set_rate(self,index):
        self.rate_index=max(0,min(index,len(self.rates)-1))
        rate=self.rates[self.rate_index]
        self.player.setPlaybackRate(rate)
        self.speed.setText(f'{rate:g}×')
        self.slower.setEnabled(self.rate_index>0)
        self.faster.setEnabled(self.rate_index<len(self.rates)-1)

    def _action(self,menu,name,key,fn):
        a=QAction(name,self)
        if key:a.setShortcut(QKeySequence(key));a.setShortcutContext(Qt.ApplicationShortcut)
        a.triggered.connect(fn);menu.addAction(a);self.addAction(a)
        return a

    def _actions(self):
        file=self.menuBar().addMenu('文件')
        for name,key,fn in [('打开媒体','Ctrl+O',self.choose_media),('打开字幕','Ctrl+Shift+O',self.choose_subtitle),('导入译文','Ctrl+I',self.import_translation),('指定编码打开字幕','',self.choose_encoded_subtitle),('导入内嵌字幕','',self.import_embedded),('打开工程','',self.choose_project)]:self._action(file,name,key,fn)
        self.recent_menu=file.addMenu('最近项目')
        self.recent_menu.aboutToShow.connect(self._populate_recent)
        for name,key,fn in [('保存','Ctrl+S',self.save),('另存为','Ctrl+Shift+S',self.save_as),('导出字幕','Ctrl+E',self.export_dialog),('保存工程','Ctrl+Alt+S',self.save_project)]:self._action(file,name,key,fn)
        self._action(file,'烧录字幕到视频…','Ctrl+Shift+E',self.open_burn)
        edit=self.menuBar().addMenu('编辑')
        for name,key,fn in [('撤销','Ctrl+Z',self.undo),('重做','Ctrl+Y',self.redo),('在选中字幕前插入','Shift+F3',lambda:self.insert_gap(-1)),('在选中字幕后插入','F3',lambda:self.insert_gap(1)),('绑定下一行文本','Ctrl+F3',self.bind_next_text),('删除所选字幕','Ctrl+Delete',self.delete_cue),('上一句','Alt+Up',lambda:self.navigate(-1)),('下一句','Alt+Down',lambda:self.navigate(1)),('确认并播放下一句','Ctrl+Return',self.next_play),('取起点','F1',lambda:self.set_edge('start')),('取终点','F2',lambda:self.set_edge('end'))]:self._action(edit,name,key,fn)
        self._action(edit,'定位下一处时间重叠','',self.next_overlap)
        edit.addMenu(self.batch_menu)
        self.mark_menu=edit.addMenu('统一校对状态')
        self._populate_marks(self.mark_menu)
        edit.aboutToShow.connect(lambda:self.mark_menu.setEnabled(bool(self._ranges())))
        edit.addSeparator()
        self._action(edit,'字幕样式…','Ctrl+Shift+T',self.edit_styles)
        self._action(edit,'调整字幕位置…','Ctrl+Shift+P',self.edit_position)
        self._action(edit,'批量应用 Markdown…','Ctrl+Shift+M',self.batch_markup)
        self.markdown_action=self._action(edit,'启用 Markdown','',self.toggle_markdown)
        self.markdown_action.setCheckable(True)
        self.markdown_action.setChecked(True)
        self.markdown_action.toggled.connect(self._sync_display)
        play=self.menuBar().addMenu('播放')
        for name,key,fn in [('播放 / 暂停','',self.toggle),('播放本句','Ctrl+Space',self.play_cue),('循环本句','Ctrl+R',self.toggle_loop),('上一帧',',',lambda:self.frame(-1)),('下一帧','.',lambda:self.frame(1)),('全屏预览','F11',self._fullscreen)]:self._action(play,name,key,fn)
        view=self.menuBar().addMenu('视图')
        self._action(view,'适配完整媒体','',lambda:self.timeline.set_media(self.timeline.duration,self.timeline.wave))
        self.preview_actions=QActionGroup(self)
        for i,name in enumerate(self.preview_names):
            action=view.addAction(name)
            action.setCheckable(True)
            action.triggered.connect(lambda checked,index=i:self.set_preview_mode(index))
            self.preview_actions.addAction(action)
        view.addSeparator()
        self._action(view,'恢复默认布局','',lambda:(self.top.setSizes([800,650]),self.right.setSizes([390,300]),self.main_split.setSizes([700,190])))
        about=self.menuBar().addMenu('帮助')
        self._action(about,'使用指南与快捷键…','',lambda:GuideDialog(self).exec())
        self._action(about,'字幕标记语法…','',lambda:SyntaxDialog(self).exec())
        self._action(about,'更新日志…','',lambda:ChangelogDialog(self).exec())
        self._action(about,'关于 YuiSub 与作者…','',lambda:AuthorDialog(self).exec())

    def _style(self):
        self.setStyleSheet('''
            QMainWindow,QWidget{background:#151617;color:#e2e4e5}
            QMenuBar,QMenu{background:#1d1f21;color:#e2e4e5}
            QMenuBar::item{padding:5px 10px;border-radius:4px}
            QMenuBar::item:selected,QMenu::item:selected{background:#354b55}
            QMenu::item{padding:5px 18px}
            QLabel#panelTitle{color:#cbd0d3;font-weight:600}
            QLabel#batchLabel{color:#93c9cb;font-weight:600;padding-right:3px}
            QPlainTextEdit,QLineEdit,QComboBox{background:#1d1f21;color:#ebedef;border:1px solid #41464a;border-radius:5px;padding:3px 5px;selection-background-color:#585f65}
            QPlainTextEdit:focus,QLineEdit:focus,QComboBox:focus{border:1px solid #85a8b4}
            QTableView QLineEdit{padding:0 2px}
            /* Qt reserves one button width in the edit field. Reserve the second
               here so both native hit targets stay outside the child QLineEdit. */
            QAbstractSpinBox{background:#20252b;color:#ebedef;border:1px solid #42494e;
                border-radius:5px;padding:4px 32px 4px 5px;min-height:23px}
            QAbstractSpinBox:focus{border-color:#85a8b4}
            QAbstractSpinBox QLineEdit{background:transparent;border:0;padding:0}
            QAbstractSpinBox::up-button,QAbstractSpinBox::down-button{
                subcontrol-origin:padding;subcontrol-position:center right;width:24px;height:25px}
            QAbstractSpinBox::down-button{right:27px}
            QAbstractSpinBox::up-button{right:2px}
            QTableView{background:#1a1c1e;alternate-background-color:#202428;color:#e5e7e8;border:1px solid #3d484d;border-radius:6px;gridline-color:#303336}
            QHeaderView::section{background:#292c2f;color:#c7cacc;border:0;border-right:1px solid #383c3f;border-bottom:1px solid #43474a;padding:4px}
            QTableCornerButton::section{background:#292c2f;border:0}
            QPushButton{background:#303337;color:#e8eaeb;border:1px solid #494e52;border-radius:6px;padding:4px 9px;min-height:19px}
            QPushButton:hover{background:#394b53;border-color:#718c98}
            QPushButton:pressed{background:#24272a}
            QPushButton:disabled{color:#777d81;background:#242628;border-color:#363a3d}
            QPushButton#playbackRate{padding:4px 2px;color:#bfe5f5;font-weight:600}
            QPushButton#previewMode{border-radius:0;padding:4px 8px;color:#b6c1c8}
            QPushButton#previewMode[end="left"]{border-top-left-radius:6px;border-bottom-left-radius:6px}
            QPushButton#previewMode[end="right"]{border-top-right-radius:6px;border-bottom-right-radius:6px}
            QPushButton#previewMode:checked{background:#244a52;border-color:#5fa5aa;color:#adf5f1}
            QPushButton:has-menu{padding-right:19px}
            QPushButton::menu-indicator{subcontrol-origin:padding;subcontrol-position:center right;right:5px}
            QSplitter::handle{background:#313437}
            QStatusBar{background:#1d1f21;border-top:1px solid #34383b;color:#b8bdc1}
            QScrollBar:vertical{background:#1a1c1e;width:12px;margin:2px;border:0}
            QScrollBar:horizontal{background:#1a1c1e;height:12px;margin:2px;border:0}
            QScrollBar::handle:vertical,QScrollBar::handle:horizontal{background:#5b6970;border-radius:5px;min-height:26px;min-width:26px;margin:1px}
            QScrollBar::handle:vertical:hover,QScrollBar::handle:horizontal:hover{background:#7f9eab}
            QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;border:0}
            QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;border:0}
            QScrollBar::add-page,QScrollBar::sub-page{background:transparent}
            QSlider::groove:horizontal{height:5px;background:#3a3e41;border-radius:2px}
            QSlider::sub-page:horizontal{background:#789eac;border-radius:2px}
            QSlider::handle:horizontal{background:#d6e7ed;border:1px solid #90adb8;width:12px;height:12px;margin:-5px 0;border-radius:6px}
            QCheckBox{spacing:5px;color:#c4c9cc}
            QCheckBox::indicator{width:14px;height:14px;border:1px solid #747b80;border-radius:4px;background:#25282a}
            QCheckBox::indicator:checked{background:#9ebfca;border-color:#c2dce4}
            QLabel#previewSizeValue{background:#22282b;color:#d8e3e7;border:1px solid #4a585e;border-radius:5px;min-height:25px}
            QWidget#videoOverlay{background:transparent}
            QWidget#videoStage{background:#08090a;border:1px solid #333638;border-radius:6px}
            QLabel#subtitlePreview{background:rgba(0,0,0,195);color:#ffffff;border:1px solid rgba(255,255,255,65);border-radius:6px;padding:8px 12px}
        ''')
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        for splitter in (self.top,self.right,self.main_split):splitter.setHandleWidth(5)

    def _restore(self):
        value=self.settings.value('layout_v3')
        if value:self.main_split.restoreState(value)
        value=self.settings.value('top_v3')
        if value:self.top.restoreState(value)
        value=self.settings.value('right_v3')
        if value:self.right.restoreState(value)

    def _ensure_discard(self):
        if not self.dirty:return True
        answer=QMessageBox.question(self,'未保存的更改','当前字幕有未保存的更改。是否先保存？',QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel)
        if answer==QMessageBox.Cancel:return False
        if answer==QMessageBox.Save:return self.save()
        self.recovery.unlink(missing_ok=True)
        return True

    def choose_media(self):
        folder=import_folder(self.settings,'media',self.media_path,self.source,self.project_path)
        path,_=QFileDialog.getOpenFileName(self,'打开媒体',folder,'媒体文件 (*.mp4 *.mkv *.mov *.avi *.flv *.ts *.m2ts *.webm *.mp3 *.wav *.aac *.flac *.m4a);;全部文件 (*)')
        if path:self.open_media(path)

    def _resume_media(self,status):
        if status not in (QMediaPlayer.LoadedMedia,QMediaPlayer.BufferedMedia):return
        if self.pending_media_path and self.player.source()==QUrl.fromLocalFile(self.pending_media_path):
            remember_import(self.settings,'media',self.pending_media_path)
            self.pending_media_path=''
        if self.resume_position is not None:
            position=self.resume_position
            self.resume_position=None
            self.seek(min(position,self.player.duration()) if self.player.duration() else position)

    def open_media(self,path,resume=None,*,remember=True):
        if Path(path).suffix.lower() not in MEDIA:
            QMessageBox.warning(self,'格式','此媒体格式暂不支持');return
        self.generation+=1;gen=self.generation
        if self.wave_control:self.wave_control.stop()
        self.media_path=str(Path(path).resolve())
        self.pending_media_path=self.media_path if remember else ''
        self.subs=[]
        self.timeline.set_media(60000)
        self.resume_position=resume
        self.player.setSource(QUrl.fromLocalFile(self.media_path))
        self._resume_media(self.player.mediaStatus())
        self.setWindowTitle(f'YuiSub {VERSION} · '+Path(path).name)
        self.statusBar().showMessage('正在读取媒体时间戳…')
        ctrl=Control();self.wave_control=ctrl
        def ready(result):
            if gen!=self.generation or result is None:return
            pts,desc,subs,duration=result
            self.pts=pts;self.subs=subs
            self.timeline.set_media(max(duration,self.player.duration()))
            self.statusBar().showMessage(desc+f' · {len(pts)} 帧 · {len(subs)} 条内嵌字幕轨',8000)
            run(lambda:generate(path,0,self.cache,ctrl,lambda ms:None),lambda wave:self._wave_ready(gen,wave),lambda message:self.statusBar().showMessage('无法生成波形：'+message,10000))
        run(lambda:probe(path,self.cache,ctrl.cancel),ready,self._error)

    def import_embedded(self):
        if not self.media_path or not self.subs:
            QMessageBox.information(self,'内嵌字幕','当前媒体没有可导入的文本字幕轨');return
        labels=[f'{index} · {codec} · {language or "未标记语言"}' for index,codec,language in self.subs]
        label,ok=QInputDialog.getItem(self,'内嵌字幕','选择字幕轨',labels,0,False)
        if not ok or not self._ensure_discard():return
        index,codec,_=self.subs[labels.index(label)]
        run(lambda:extract(self.media_path,index,codec),self._load_extracted,self._error)

    def _load_extracted(self,data):
        self.rows=data['rows'];self.info=data['info'];self.queue=data['queue'];self.source='';self.project_path=''
        self.history=History()
        self.legacy_plain=False
        self.markdown_action.setChecked(markdown(self.info))
        self.table_model.refresh(self.rows);self.timeline.set_rows(self.rows)
        self.output_content.setCurrentIndex(2)
        self.select(0 if self.rows else -1);self.dirty=True
        self._refresh_preview()
        self._report_loaded(f'已导入 {len(self.rows)} 条内嵌字幕，请另存为文件')

    def _wave_ready(self,gen,wave):
        if gen==self.generation and wave:
            self.timeline.wave=wave;self.timeline._cache_key=None;self.timeline.update()
            self.statusBar().showMessage('波形已就绪',5000)

    def choose_subtitle(self):
        folder=import_folder(self.settings,'subtitle',self.media_path,self.source,self.project_path)
        path,_=QFileDialog.getOpenFileName(self,'打开字幕',folder,'字幕文件 (*.srt *.ass *.ssa *.vtt *.txt *.yuisub)')
        if path:self.open_subtitle(path)

    def import_translation(self):
        if not self.rows:
            QMessageBox.information(self,'导入译文','请先打开原字幕');return
        folder=import_folder(self.settings,'translation',self.source or self.media_path,self.project_path,self.media_path)
        path,_=QFileDialog.getOpenFileName(self,'导入 AI 译文稿',folder,'译文文件 (*.srt *.vtt *.ass *.ssa *.txt)')
        if not path:return
        token=self.subtitle_generation
        self.statusBar().showMessage('正在读取译文稿…')
        def ready(result):
            if token!=self.subtitle_generation:return
            texts,translated,encoding=result
            method='order'
            if translated is not None:
                options=['按序号对应','按时间码对应']
                default=0 if len(texts)==len(self.rows) else 1
                choice,ok=QInputDialog.getItem(self,'译文对应方式',f'原字幕 {len(self.rows)} 条，译文 {len(texts)} 条。',options,default,False)
                if not ok:return
                method='time' if choice==options[1] else 'order'
            try:pairs,mismatch=plan_translation(self.rows,texts,translated,method)
            except ValueError as e:self._error(str(e));return
            if not pairs:
                QMessageBox.warning(self,'导入译文','没有找到可对应的字幕');return
            sample='\n'.join(f'{i+1}. {pairs[i].replace(chr(10)," / ")[:58]}' for i in list(pairs)[:3])
            message=(f'将向 {len(pairs)} 条字幕写入译文；{len(self.rows)-len(pairs)} 条保持原样。\n'
                     + (f'按序号对应的时间码不同：{mismatch} 条。\n' if mismatch else '')
                     + f'文件编码：{encoding}\n\n预览：\n{sample}\n\n原文和时间轴不会改变。确定导入？')
            if QMessageBox.question(self,'确认导入译文',message)!=QMessageBox.Yes:return
            self._apply_translation(pairs)
            remember_import(self.settings,'translation',path,self.source or self.media_path)
        run(lambda:load_translation(path),ready,self._error)

    def _apply_translation(self,pairs):
        self.history.push(self._state())
        updated=[];changed=0;locked=0
        for i,r in enumerate(self.rows):
            if i not in pairs:updated.append(r);continue
            new=r.changed(dst=pairs[i])
            if new==r and r.locked:locked+=1
            elif new!=r:changed+=1
            updated.append(new)
        self.rows=tuple(updated)
        self.table_model.refresh(self.rows)
        self.timeline.set_rows(self.rows)
        self.select(self.selected)
        self._refresh_preview()
        if changed:self.dirty=True
        self.statusBar().showMessage(f'已导入 {changed} 条译文'+(f'，跳过 {locked} 条锁定字幕' if locked else ''),8000)

    def choose_encoded_subtitle(self):
        folder=import_folder(self.settings,'subtitle',self.media_path,self.source,self.project_path)
        path,_=QFileDialog.getOpenFileName(self,'指定编码打开字幕',folder,'字幕文件 (*.srt *.ass *.ssa *.vtt *.txt)')
        if not path:return
        encoding,ok=QInputDialog.getItem(self,'文本编码','选择编码',ENC,0,False)
        if ok:self.open_subtitle(path,encoding=encoding)

    def choose_project(self):
        folder=import_folder(self.settings,'project',self.source,self.media_path)
        path,_=QFileDialog.getOpenFileName(self,'打开工程',folder,'YuiSub 工程 (*.yuisub)')
        if path:self.open_subtitle(path)

    def _populate_recent(self):
        menu=self.recent_menu
        menu.clear()
        if self.recovery.is_file() and not self.dirty:
            menu.addAction('恢复上次未保存的编辑',self._restore_edits)
            menu.addSeparator()
        paths=recent_projects(self.settings)
        if not paths:
            menu.addAction('还没有最近项目').setEnabled(False)
            return
        for path in paths:
            title=menu.fontMetrics().elidedText(path,Qt.ElideMiddle,460)
            action=menu.addAction(title.replace('&','&&'))
            action.setStatusTip(path)
            action.triggered.connect(lambda checked=False,p=path:self.open_subtitle(p))
        menu.addSeparator()
        menu.addAction('清空记录',lambda:self.settings.remove('recent_projects'))

    def _restore_edits(self):
        if not self.dirty and self.recovery.is_file():
            self.open_subtitle(str(self.recovery),recover=True)

    def open_subtitle(self,path,recover=False,encoding=None):
        if not recover and not self._ensure_discard():return
        self.subtitle_generation+=1;token=self.subtitle_generation
        self.statusBar().showMessage('正在读取字幕…')
        def ready(data):
            if token!=self.subtitle_generation:return
            if any(r.track!=1 for r in data['rows']):
                QMessageBox.warning(self,'单轨工程','此文件包含多轨字幕，当前版本仅支持单轨。文件未导入。');return
            self.history=History()
            self.loop=None
            self.loop_enabled=False
            self.rows=data['rows'];self.info=data.get('info',{'ext':'.srt','enc':'UTF-8','newline':'\r\n'})
            self.legacy_plain='format' in data and 'markdown' not in self.info and 'presentation' not in self.info
            self.markdown_action.setChecked(markdown(self._render_info()))
            self.queue=data.get('queue',())
            self.source=data.get('source','')
            self.project_path=path if Path(path).suffix.lower()=='.yuisub' and not recover else ''
            self.table_model.refresh(self.rows)
            self.timeline.set_rows(self.rows)
            self.output_content.setCurrentIndex(2)
            selected=data.get('selected',0)
            self.select(selected if isinstance(selected,int) and 0<=selected<len(self.rows) else 0)
            self._refresh_preview()
            self.dirty=recover
            if data.get('media') and Path(data['media']).exists():
                position=data.get('position')
                self.open_media(data['media'],position if isinstance(position,int) and position>=0 else None,remember=False)
            self._report_loaded(f'已读取 {len(self.rows)} 条字幕'+(' · 恢复快照' if recover else ''))
            if self.project_path:remember_project(self.settings,self.project_path)
            elif not recover:remember_import(self.settings,'subtitle',path,self.media_path)
        run(lambda:read(path,encoding),ready,self._error)

    def _report_loaded(self,message):
        count=len(self.table_model.indexer.overlaps())
        if count:message+=f' · 已有 {count} 处时间重叠，可在“编辑”菜单定位'
        self.statusBar().showMessage(message,10000 if count else 5000)

    def next_overlap(self):
        conflicts=self.table_model.indexer.overlaps()
        if not conflicts:
            self.statusBar().showMessage('没有时间重叠',4000)
            return
        if self.selected in conflicts:
            i=conflicts[(conflicts.index(self.selected)+1)%len(conflicts)]
        else:
            position=self.rows[self.selected].start if self.selected>=0 else 0
            i=next((j for j in conflicts if self.rows[j].start>=position),conflicts[0])
        self.select(i)
        self.seek(self.rows[i].start)
        self.statusBar().showMessage(f'第 {i+1} 条与前面的字幕重叠 · 共 {len(conflicts)} 处',6000)

    def _error(self,message):
        self.statusBar().showMessage(message,12000)
        QMessageBox.warning(self,'操作失败',message)

    def _render_info(self):
        if self.legacy_plain and 'markdown' not in self.info:return dict(self.info,markdown=False)
        return self.info

    def _state(self):
        return self.rows,self.selected,self.info,self._ranges()

    def _apply(self,state):
        self.rows,self.selected,self.info,ranges=state
        self.markdown_action.setChecked(markdown(self._render_info()))
        self.table_model.refresh(self.rows)
        self.timeline.set_rows(self.rows)
        self._select_ranges(ranges,self.selected)
        self._refresh_preview()
        self.dirty=True

    def _change(self,i,new):
        if i<0 or i>=len(self.rows) or self.rows[i]==new:return
        old=self.rows[i]
        if (old.start,old.end)!=(new.start,new.end):
            limited=self.table_model.indexer.limit_timing(old,new)
            if limited!=new:
                self.statusBar().showMessage('已停在相邻字幕边界，避免时间重叠',2500)
                new=limited
                if new==old:
                    if self.selected==i:self._display(i)
                    return
        self.history.push(self._state(),('edit',i))
        rows=list(self.rows);rows[i]=new;self.rows=tuple(rows)
        self.table_model.refresh(self.rows,i)
        if (old.start,old.end,old.track)!=(new.start,new.end,new.track):
            self.timeline.set_rows(self.rows)
            self.table_model.active(self.current_position)
        else:self.timeline.rows=self.rows;self.timeline.update()
        if self.selected==i:self._display(i)
        self._refresh_preview()
        self.dirty=True

    def select(self,i):
        self.selected=i if 0<=i<len(self.rows) else -1
        self.timeline.selected=self.selected;self.timeline.update()
        if self.selected>=0:
            if self.table.currentIndex().row()!=self.selected:self.table.selectRow(self.selected)
            row_rect=self.table.visualRect(self.table_model.index(self.selected,0))
            if not self.table.viewport().rect().intersects(row_rect):
                self.table.scrollTo(self.table_model.index(self.selected,0),QTableView.PositionAtCenter)
        self._display(self.selected)
        self._refresh_preview()

    def _set_box(self,box,value):
        if box.toPlainText()==value:return
        cursor=box.textCursor();pos=cursor.position()
        box.blockSignals(True);box.setPlainText(value)
        cursor=box.textCursor();cursor.setPosition(min(pos,len(value)));box.setTextCursor(cursor)
        box.blockSignals(False)

    def _display(self,i):
        if i<0:
            for box in (self.src,self.dst):self._set_box(box,'')
            for box in (self.start_edit,self.end_edit):box.setText('')
            self.prev.setText('上一条');self.next.setText('下一条');return
        r=self.rows[i]
        self._set_box(self.src,r.src);self._set_box(self.dst,r.dst)
        self.start_edit.setText(clock(r.start));self.end_edit.setText(clock(r.end))
        def brief(r):return plain(r.dst or r.src,self.table_model.markdown_enabled).replace('\n',' / ')
        self.prev.setText('上一条：'+brief(self.rows[i-1]) if i else '上一条：—')
        self.next.setText('下一条：'+brief(self.rows[i+1]) if i+1<len(self.rows) else '下一条：—')

    def _text(self,key,box):
        if self.selected<0:return
        self._change(self.selected,self.rows[self.selected].changed(**{key:box.toPlainText()}))

    def _time_edit(self,key,box):
        if self.selected<0:return
        try:self._change(self.selected,self.rows[self.selected].changed(**{key:milliseconds(box.text())}))
        except ValueError:
            self.statusBar().showMessage('时间格式无效或开始不小于结束',4000)
            self._display(self.selected)

    def _mode(self,i):
        self.table_model.mode=i
        self.src.setReadOnly(i in (2,3))
        self.dst.setReadOnly(i in (1,3))

    def add_cue(self,start,end):
        try:r=Cue(max(0,start),max(start+1,end))
        except ValueError:return False
        if self.table_model.indexer.between(self.rows,r.start,r.end):
            self.statusBar().showMessage('新字幕只能放在没有字幕的间隙',5000)
            return False
        self.history.push(self._state())
        self.rows=tuple(sorted((*self.rows,r),key=lambda x:x.start))
        self.table_model.refresh(self.rows);self.timeline.set_rows(self.rows)
        self.select(self.rows.index(r));self.dst.setFocus();self.dirty=True
        return True

    def insert_gap(self,direction):
        if self.selected<0:
            self.statusBar().showMessage('请先在字幕列表选择一条字幕',4000);return False
        bounds=self._gap_bounds(direction)
        if bounds is None:
            self.statusBar().showMessage('相邻字幕之间没有可填充的间隙',5000);return False
        return self.add_cue(*bounds)

    def _gap_bounds(self,direction):
        if self.selected<0:return None
        order=sorted(range(len(self.rows)),key=lambda i:(self.rows[i].start,self.rows[i].end))
        k=order.index(self.selected)
        current=self.rows[self.selected]
        if direction<0:
            start=self.rows[order[k-1]].end if k else 0
            end=current.start
        else:
            if k+1>=len(order):return None
            start=current.end
            end=self.rows[order[k+1]].start
        if end<=start or any(r.start<end and r.end>start for r in self.rows):return None
        return start,end

    def _wave_create(self,start,end):
        if not self.rows:return self.add_cue(start,end)
        if self.selected<0:
            self.statusBar().showMessage('请先选择相邻字幕，再建立间隙字幕',5000);return False
        current=self.rows[self.selected]
        direction=-1 if end<=current.start else 1 if start>=current.end else 0
        bounds=self._gap_bounds(direction) if direction else None
        if bounds and bounds[0]<=start<end<=bounds[1]:return self.insert_gap(direction)
        self.statusBar().showMessage('选区必须位于当前字幕前后的间隙内',5000)
        return False

    def bind_next_text(self):
        if not self.queue:
            self.statusBar().showMessage('没有待绑定的文本行',4000);return
        if self.timeline.mark and abs(self.timeline.mark[1]-self.timeline.mark[0])>=50:
            start,end=sorted(self.timeline.mark)
        else:start,end=self.player.position(),self.player.position()+2000
        if not self.add_cue(start,end):return
        self._change(self.selected,self.rows[self.selected].changed(src=self.queue[0]))
        self.queue=self.queue[1:]
        self.statusBar().showMessage(f'已绑定文本，剩余 {len(self.queue)} 行',4000)

    def _ranges(self):
        return tuple(sorted((s.top(),s.bottom()) for s in self.table.selectionModel().selection()))

    def _selected_indices(self):
        return [i for a,b in self._ranges() for i in range(a,b+1)]

    def _selection_header(self):
        count=sum(b-a+1 for a,b in self._ranges())
        multi=count>1
        self.review_title.setText(f'已选 {count} 句' if multi else '单句校对')
        self.select_button.setEnabled(bool(self.rows))
        self.mode.setVisible(not multi)
        for widget in (self.batch_label,*self.batch_buttons.values(),self.move_selection,self.markup_selection):
            widget.setVisible(multi)

    def _select_ranges(self,ranges,current=None):
        model=self.table.selectionModel()
        if not ranges:
            model.clear()
            self.select(-1)
            return
        selection=QItemSelection()
        for a,b in ranges:
            selection.select(self.table_model.index(a,0),self.table_model.index(b,6))
        if current is None or not any(a<=current<=b for a,b in ranges):current=ranges[0][0]
        model.select(selection,QItemSelectionModel.ClearAndSelect)
        model.setCurrentIndex(self.table_model.index(current,0),QItemSelectionModel.NoUpdate)
        self.select(current)

    def select_batch(self,kind):
        if not self.rows:return
        if kind=='range':
            dialog=QDialog(self)
            dialog.setWindowTitle('按字幕序号选择')
            body=QFormLayout(dialog)
            first,last=QSpinBox(),QSpinBox()
            for box in (first,last):
                box.setRange(1,len(self.rows))
                box.setButtonSymbols(QSpinBox.PlusMinus)
            first.setValue(max(1,self.selected+1))
            last.setValue(len(self.rows))
            body.addRow('起始序号',first)
            body.addRow('结束序号',last)
            buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel)
            buttons.button(QDialogButtonBox.Ok).setText('选择')
            buttons.button(QDialogButtonBox.Cancel).setText('取消')
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            body.addRow(buttons)
            accepted=dialog.exec()==QDialog.Accepted
            dialog.deleteLater()
            if not accepted:return
            a,b=sorted((first.value()-1,last.value()-1))
            ranges=[(a,b)]
        elif kind=='all':ranges=[(0,len(self.rows)-1)]
        elif kind=='clear':ranges=[]
        else:
            selected=set(self._selected_indices()) if kind=='invert' else None
            ranges=[]
            for i,r in enumerate(self.rows):
                match=i not in selected if selected is not None else r.review_mark==kind
                if not match:continue
                if ranges and ranges[-1][1]==i-1:ranges[-1]=(ranges[-1][0],i)
                else:ranges.append((i,i))
        self._select_ranges(ranges,self.selected)
        self.table.setFocus()
        count=sum(b-a+1 for a,b in ranges)
        self.statusBar().showMessage(f'已选择 {count} 句' if count else
            ('已取消选择' if kind in ('clear','invert') else f'没有「{kind}」的字幕'),3500)

    def _populate_selection_menu(self):
        menu=self.batch_menu
        menu.clear()
        def add(label,kind):
            self._menu_item(menu,label,lambda checked=False:self.select_batch(kind),bool(self.rows))
        add('全选字幕','all')
        add('按序号范围…','range')
        menu.addSeparator()
        counts=dict.fromkeys(Table.marks,0)
        for cue in self.rows:counts[cue.review_mark]+=1
        for mark in Table.marks:add(f'选择{mark}　{counts[mark]} 句',mark)
        menu.addSeparator()
        add('反选','invert')
        add('取消选择','clear')

    def _populate_marks(self,menu):
        for mark in Table.marks:
            self._menu_item(menu,mark,lambda checked=False,m=mark:self.mark_selection(m))

    def mark_selection(self,value):
        indices=self._selected_indices()
        if not indices or value not in Table.marks:return
        locked=sum(self.rows[i].locked for i in indices)
        changed=[i for i in indices if not self.rows[i].locked and self.rows[i].note!=value]
        if changed:
            self.history.push(self._state())
            updated=list(self.rows)
            for i in changed:updated[i]=updated[i].changed(note=value)
            self.rows=tuple(updated)
            self.table_model.rows=self.rows
            self.table_model.dataChanged.emit(self.table_model.index(changed[0],0),
                                               self.table_model.index(changed[-1],6))
            self.timeline.rows=self.rows
            self.timeline.update()
            self.dirty=True
        self.statusBar().showMessage(f'选中 {len(indices)} 句 · {len(changed)} 句改为「{value}」'+
                                     (f' · 跳过 {locked} 句锁定字幕' if locked else ''),4500)

    def delete_cue(self):
        selected=self._selected_indices()
        selected={i for i in selected if 0<=i<len(self.rows) and not self.rows[i].locked}
        if not selected:return
        self.history.push(self._state())
        i=min(selected);self.rows=tuple(r for j,r in enumerate(self.rows) if j not in selected)
        self.table_model.refresh(self.rows);self.timeline.set_rows(self.rows)
        self.select(min(i,len(self.rows)-1));self.dirty=True

    def _table_click(self,ix):
        if self.selection_gesture:
            # Ctrl can remove the current row while leaving it as the focus index.
            ranges=self._ranges()
            if not ranges:
                self.table.selectionModel().clearCurrentIndex()
                self.select(-1)
            elif not any(a<=self.selected<=b for a,b in ranges):
                self.table.selectionModel().setCurrentIndex(
                    self.table_model.index(ranges[0][0],0),QItemSelectionModel.NoUpdate)
            return
        if ix.isValid() and ix.column()==6 and self._selected_indices()==[ix.row()]:
            self.cycle_mark(ix.row())

    def cycle_mark(self,i):
        if not 0<=i<len(self.rows):return
        current=self.rows[i].review_mark
        self.set_mark(i,Table.marks[(Table.marks.index(current)+1)%len(Table.marks)])

    def set_mark(self,i,value):
        if 0<=i<len(self.rows) and value in Table.marks:
            self._change(i,self.rows[i].changed(note=value))

    def _menu_item(self,menu,label,fn,enabled=True):
        action=menu.addAction(label)
        action.setEnabled(enabled)
        action.triggered.connect(fn)
        return action

    def _table_menu(self,point):
        ix=self.table.indexAt(point)
        if ix.isValid() and not self.table.selectionModel().isSelected(ix):
            self._select_ranges([(ix.row(),ix.row())])
        available=self.selected>=0
        menu=QMenu(self)
        menu.addMenu(self.batch_menu)
        count=len(self._selected_indices())
        mark=menu.addMenu(f'统一校对状态 · {count} 句' if count>1 else '标注')
        self._populate_marks(mark)
        mark.setEnabled(count>0)
        self._menu_item(menu,f'统一字幕位置 · {count} 句…' if count>1 else '调整字幕位置…',self.edit_position,count>0)
        self._menu_item(menu,'批量应用 Markdown…',self.batch_markup,count>0)
        menu.addSeparator()
        self._menu_item(menu,'播放本句',self.play_cue,available)
        self._menu_item(menu,'循环本句',self.toggle_loop,available)
        menu.addSeparator()
        self._menu_item(menu,'在前一段间隙插入字幕',lambda:self.insert_gap(-1),available)
        self._menu_item(menu,'在后一段间隙插入字幕',lambda:self.insert_gap(1),available)
        menu.addSeparator()
        self._menu_item(menu,'播放位置设为开始',lambda:self.set_edge('start'),available)
        self._menu_item(menu,'播放位置设为结束',lambda:self.set_edge('end'),available)
        self._menu_item(menu,'复制原文',lambda:QApplication.clipboard().setText(self.rows[self.selected].src),available)
        self._menu_item(menu,'复制译文',lambda:QApplication.clipboard().setText(self.rows[self.selected].dst),available)
        self._menu_item(menu,'粘贴到译文',lambda:self._change(self.selected,self.rows[self.selected].changed(dst=QApplication.clipboard().text())),available)
        self._menu_item(menu,'清空译文',lambda:self._change(self.selected,self.rows[self.selected].changed(dst='')),available)
        menu.addSeparator()
        self._menu_item(menu,'导入译文稿…',self.import_translation,available)
        self._menu_item(menu,'字幕样式…',self.edit_styles,available)
        self._menu_item(menu,'导出字幕…',self.export_dialog,bool(self.rows))
        self._menu_item(menu,'烧录字幕到视频…',self.open_burn,bool(self.rows and self.media_path))
        self._menu_item(menu,'删除所选字幕',self.delete_cue,available)
        menu.addSeparator()
        self._menu_item(menu,'撤销',self.undo,bool(self.history.undo))
        self._menu_item(menu,'重做',self.redo,bool(self.history.redo))
        menu.exec(self.table.viewport().mapToGlobal(point))

    def _timeline_menu(self,point):
        hit=self.timeline._hit(point.x(),point.y())
        if hit:self.select(hit[0])
        mark=self.timeline.mark
        has_range=bool(mark and abs(mark[1]-mark[0])>=50)
        menu=QMenu(self)
        self._menu_item(menu,'播放本句',self.play_cue,self.selected>=0)
        self._menu_item(menu,'循环本句',self.toggle_loop,self.selected>=0)
        self._menu_item(menu,'播放选定范围',lambda:self._play_mark(False),has_range)
        self._menu_item(menu,'循环选定范围',lambda:self._play_mark(True),has_range)
        menu.addSeparator()
        self._menu_item(menu,'在前一段间隙插入字幕',lambda:self.insert_gap(-1),self.selected>=0)
        self._menu_item(menu,'在后一段间隙插入字幕',lambda:self.insert_gap(1),self.selected>=0)
        self._menu_item(menu,'将选定间隙建立为字幕',lambda:self._wave_create(*sorted(self.timeline.mark)),has_range)
        self._menu_item(menu,'调整字幕位置…',self.edit_position,self.selected>=0)
        menu.exec(self.timeline.mapToGlobal(point))

    def _video_menu(self,point):
        menu=QMenu(self)
        self._menu_item(menu,'播放 / 暂停',self.toggle)
        self._menu_item(menu,'播放本句',self.play_cue,self.selected>=0)
        menu.addSeparator()
        menu.addActions(self.preview_actions.actions())
        aspect_menu=menu.addMenu('输出画幅')
        for key,label in ASPECTS.items():
            a=aspect_menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(key==self.output_aspect)
            a.triggered.connect(lambda checked=False,k=key:self._preview_canvas(k,self.output_fit))
        aspect_menu.addSeparator()
        for key,label in FITS.items():
            a=aspect_menu.addAction(label)
            a.setCheckable(True)
            a.setEnabled(self.output_aspect!='source')
            a.setChecked(key==self.output_fit)
            a.triggered.connect(lambda checked=False,k=key:self._preview_canvas(self.output_aspect,k))
        menu.addSeparator()
        self._menu_item(menu,'字幕样式…',self.edit_styles)
        self._menu_item(menu,'调整字幕位置…',self.edit_position,bool(self.rows))
        self._menu_item(menu,'导入译文稿…',self.import_translation,bool(self.rows))
        menu.exec(self.video.mapToGlobal(point))

    def _play_mark(self,repeat):
        if not self.timeline.mark:return
        start,end=sorted(self.timeline.mark)
        if end-start<50:return
        self.loop=(start,end,repeat)
        self.seek(start);self.player.play()

    def undo(self):
        state=self.history.take(self._state())
        if state:self._apply(state)

    def redo(self):
        state=self.history.take(self._state(),True)
        if state:self._apply(state)

    def navigate(self,delta):
        if not self.rows:return
        self.select(max(0,min(len(self.rows)-1,self.selected+delta)))

    def next_play(self):
        self.navigate(1);self.play_cue()

    def set_edge(self,edge):
        if self.selected<0:return
        r=self.rows[self.selected]
        try:self._change(self.selected,r.changed(**{edge:self.player.position()}))
        except ValueError:self.statusBar().showMessage('时间必须满足开始 < 结束',4000)

    def toggle(self):
        if self.player.playbackState()==QMediaPlayer.PlayingState:self.player.pause()
        else:self.player.play()

    def seek(self,t):
        self.current_position=max(0,int(t))
        self.player.setPosition(self.current_position)
        self._refresh_preview()

    def frame(self,direction):
        pts=getattr(self,'pts',None)
        pos=self.player.position()
        if pts is not None and len(pts):
            import numpy as np
            ix=np.searchsorted(pts,pos+(.5 if direction>0 else -.5),side='right' if direction>0 else 'left')
            ix=max(0,min(len(pts)-1,ix if direction>0 else ix-1))
            self.seek(int(pts[ix]))
        else:self.seek(pos+direction*33)
        self.player.pause()

    def play_cue(self):
        if self.selected<0:return
        r=self.rows[self.selected]
        self.loop=(r.start,r.end,False)
        self.seek(r.start);self.player.play()

    def toggle_loop(self):
        self.loop_enabled=not self.loop_enabled
        if self.loop_enabled and self.selected>=0:
            r=self.rows[self.selected]
            self.loop=(r.start,r.end,True);self.seek(r.start);self.player.play()
        else:self.loop=None
        self.statusBar().showMessage('循环播放已开启' if self.loop_enabled else '循环播放已关闭',3000)

    def _position(self,pos):
        self.current_position=pos
        self.time.setText(clock(pos)+' / '+clock(self.player.duration()))
        if not self.scrubbing:self.progress.setValue(pos)
        self.timeline.set_position(pos,self.follow)
        self.table_model.active(pos)
        if not (self.preview_mode==self.OUTPUT and self.player.isPlaying() and self.player.hasVideo()):
            self._refresh_preview()
        if self.loop and pos>=self.loop[1]-10:
            a,b,repeat=self.loop
            if repeat:self.seek(a)
            else:self.player.pause();self.loop=None

    def _duration(self,duration):
        self.progress.setRange(0,max(1,duration))
        if duration>self.timeline.duration:self.timeline.duration=duration;self.timeline.update()

    def _scrub_finished(self):
        self.scrubbing=False
        self.seek(self.progress.value())

    def set_preview_mode(self,mode):
        if mode not in (self.REVIEW,self.OFF,self.OUTPUT):mode=self.REVIEW
        self.preview_mode=mode
        self.preview_buttons.button(mode).setChecked(True)
        self.preview_actions.actions()[mode].setChecked(True)
        for control in self.review_controls:control.setVisible(mode==self.REVIEW)
        self.output_content.setVisible(mode==self.OUTPUT)
        self.video.canvas=(QSize(*canvas_size(self.output_aspect,self.output_resolution))
                           if mode==self.OUTPUT and self.output_aspect!='source' else None)
        self.video.fit=self.output_fit
        self.video.update()
        self.settings.setValue('preview_mode',mode)
        self._refresh_preview()

    def _preview_canvas(self,aspect,fit):
        self.output_aspect=aspect
        self.output_fit=fit
        if aspect!='source' and not self.output_resolution:self.output_resolution=1080
        if aspect=='source':self.output_resolution=None
        self.set_preview_mode(self.OUTPUT)

    def _start_subtitle_drag(self):
        if self.player.isPlaying():self.player.pause()

    def _place_dragged(self,uid,x,y):
        if self.preview_mode!=self.OUTPUT or uid!=self.video.uid:return
        selected=[r.uid for r in self.selected_cues() if not r.locked]
        targets=selected if uid in selected else [uid]
        self._set_info(apply_position(self.info,[x,y],targets))
        self.statusBar().showMessage(f'已移动 {len(targets)} 句 · X {x/10:g}%  Y {y/10:g}% · Ctrl+Z 撤销',4000)

    def _content_changed(self,index):
        if self.preview_mode!=self.OUTPUT:return
        if self.burn_dialog and not self.burn_dialog.busy:
            self.burn_dialog.mode.setCurrentIndex(index)
        self._refresh_preview()

    def _set_info(self,info):
        if info==self.info:return
        self.history.push(self._state())
        self.info=info
        self.markdown_action.setChecked(markdown(self._render_info()))
        self.dirty=True
        self._refresh_preview()

    def _sync_display(self,enabled):
        self.table_model.markdown_enabled=enabled
        self.timeline.markdown_enabled=enabled
        self.table.viewport().update()
        self.timeline.update()
        if 0<=self.selected<len(self.rows):self._display(self.selected)

    def toggle_markdown(self,enabled):
        self._set_info(dict(self.info,markdown=enabled))

    def selected_cues(self):
        return [self.rows[i] for i in self._selected_indices()]

    def batch_markup(self):
        indices=self._selected_indices()
        if not indices:
            self.statusBar().showMessage('请先选择要应用格式的字幕。',4000)
            return
        if self.src.isReadOnly() and self.dst.isReadOnly():
            self.statusBar().showMessage('仅时间轴模式下无法编辑字幕文字。',4000)
            return
        if self.player.isPlaying():self.player.pause()
        generation=self.subtitle_generation
        dialog=MarkupDialog(self,indices)
        try:
            if dialog.exec()!=QDialog.Accepted or generation!=self.subtitle_generation or dialog.rows is not self.rows:return
            changes=dialog.updated
            enable_md=dialog.enable_md.isChecked()
        finally:
            dialog.deleteLater()
        if not changes and not enable_md:
            self.statusBar().showMessage('选中字幕无需更改。',4000)
            return
        self.history.push(self._state())
        if changes:
            rows=list(self.rows)
            for index,cue in changes.items():rows[index]=cue
            self.rows=tuple(rows)
            self.table_model.rows=self.timeline.rows=self.rows
            self.table_model.dataChanged.emit(self.table_model.index(min(changes),4),
                                               self.table_model.index(max(changes),5))
        if not markdown(self._render_info()):
            self.info=dict(self.info,markdown=True)
            self.markdown_action.setChecked(True)
        self._display(self.selected)
        self.timeline.update()
        self._refresh_preview()
        self.dirty=True
        self.statusBar().showMessage(f'已更新 {len(changes)} 句 · Ctrl+Z 整批撤销',5000)

    def edit_position(self):
        if not self.rows:return
        if self.player.isPlaying():self.player.pause()
        selection=[r for r in self.selected_cues() if not r.locked]
        if not selection:
            self.statusBar().showMessage('请先选择未锁定的字幕。',4000)
            return
        sample=self.rows[self.selected] if self.selected>=0 and self.rows[self.selected] in selection else selection[0]
        generation=self.subtitle_generation
        info=self._render_info()
        dialog=PositionDialog(self,self.video,info,sample,[r.uid for r in selection])
        if dialog.exec()==QDialog.Accepted and generation==self.subtitle_generation and dialog.result_info!=info:
            self._set_info(dialog.result_info)
            self.statusBar().showMessage('已调整字幕位置 · Ctrl+Z 撤销 · Ctrl+S 保存工程',4000)
        dialog.deleteLater()

    def edit_styles(self):
        if self.player.isPlaying():self.player.pause()
        generation=self.subtitle_generation
        dialog=StyleDialog(self,self.selected_cues())
        if dialog.exec()==QDialog.Accepted and generation==self.subtitle_generation:
            self._set_info(dialog.result_info)
            self.statusBar().showMessage('已应用字幕样式 · Ctrl+S 保存工程',4000)
        dialog.deleteLater()

    def _mark_text(self,box,left,right):
        if box.isReadOnly() or self.selected<0 or self.rows[self.selected].locked:return
        if not self.markdown_action.isChecked():
            if QMessageBox.question(self,'字幕标记','启用此工程的 Markdown 解析？')!=QMessageBox.Yes:return
            self.toggle_markdown(True)
        cursor=box.textCursor()
        text=cursor.selectedText().replace('\u2029','\n')
        if right and text.startswith(left) and text.endswith(right) and len(text)>=len(left)+len(right):
            cursor.insertText(text[len(left):-len(right)])
        else:
            cursor.insertText(left+text+right)
            if right and not text:
                cursor.setPosition(cursor.position()-len(right))
        box.setTextCursor(cursor)
        box.setFocus()

    def _markup_menu(self,box,p):
        menu=box.createStandardContextMenu()
        if not box.isReadOnly() and self.selected>=0:
            menu.addSeparator()
            inline=menu.addMenu('字幕标记')
            for name,left,right in [('加粗   Ctrl+B','**','**'),('斜体   Ctrl+Shift+I','*','*'),
                    ('下划线   Ctrl+U','++','++'),('删除线','~~','~~'),
                    ('颜色','[color=#FFD54F]','[/color]'),('字号','[size=72]','[/size]'),
                    ('字体',f'[font={JP if box is self.src else SC}]','[/font]'),('换行','[br]',''),
                    ('顶部','[top]',''),('底部','[bottom]','')]:
                inline.addAction(name,lambda checked=False,a=left,b=right:self._mark_text(box,a,b))
            menu.addAction('字幕样式…',self.edit_styles)
            menu.addAction('调整字幕位置…',self.edit_position)
        menu.exec(box.mapToGlobal(p))
        menu.deleteLater()

    def open_burn(self):
        if self.burn_dialog:
            self.burn_dialog.showNormal()
            self.burn_dialog.raise_()
            self.burn_dialog.activateWindow()
            return
        if not self.rows or not self.media_path or not self.player.hasVideo():
            QMessageBox.information(self,'烧录字幕','请先打开视频并添加字幕，等待视频加载完成。')
            return
        self.player.pause()
        dialog=self.burn_dialog=BurnDialog(self)
        def done():
            self.burn_dialog=None
            dialog.deleteLater()
        dialog.finished.connect(done)
        dialog.show()

    def _change_preview_size(self,delta):
        self._set_preview_size(self.preview_size_value+delta)

    def _set_preview_size(self,size):
        size=max(14,min(48,int(size)))
        self.preview_size_value=size
        self.preview_value_label.setText(f'{size} pt')
        self.preview_minus.setEnabled(size>14)
        self.preview_plus.setEnabled(size<48)
        font=QFont(SC,size)
        font.setWeight(QFont.DemiBold)
        self.subtitle_preview.setFont(font)
        self.overlay.place_label()
        self.settings.setValue('preview_size',size)
        if self.rows:self._refresh_preview()

    def _show_layer(self,image):
        if self.preview_mode!=self.OUTPUT or self.preview_key is None:return
        cues=self.preview_key[0]
        uid=cues[0].uid if len(cues)==1 and not cues[0].locked else None
        self.video.set_layer(image,uid,position(self.info,uid) if uid else None)
        self.subtitle_preview.hide()
        self.video.update()

    def _video_preview(self,frame):
        if self.preview_mode==self.OUTPUT and self.player.isPlaying() and frame.isValid():
            ms=frame.startTime()//1000
            self._refresh_preview(ms if ms>=0 else self.current_position)

    def _prefetch_layer(self,pos,info,options):
        index=self.table_model.indexer
        k=bisect_right(index.starts,pos)
        if k>=len(index.order) or index.starts[k]-pos>3000:return
        cue=self.rows[index.order[k]]
        key=(cue,id(self.info),options)
        if key==self.next_key or not channels(cue,options['mode']):return
        self.next_key=key
        try:self.layer_renderer.prefetch(make_layer([cue],info,**options))
        except ValueError:pass

    def _clear_layer(self):
        if self.preview_key is not None:
            self.preview_key=None
            self.layer_renderer.request(None)
            self.video.set_layer(QImage())

    def _output_preview(self,pos,info):
        self.subtitle_preview.hide()
        mode=self.output_content.currentIndex()
        size=self.video.picture_size()
        ratio=size.width()/size.height() if not size.isEmpty() else 16/9
        # Select the same ASS rendering path as the whole export, including
        # native templates where only some rows have custom styling.
        snapshot=(id(self.rows),id(self.info))
        if self.native_snapshot!=snapshot:
            self.preview_native=native_ass(self.rows,info)
            self.native_snapshot=snapshot
        options=dict(ratio=ratio,mode=mode,native=self.preview_native,aspect=self.output_aspect,
                     height=min(size.height() or 540,1080))
        # ASS timestamps are truncated to centiseconds, with a minimum of one.
        tick=pos//10
        indices=self.table_model.indexer.between(self.rows,tick*10-9,tick*10+10)
        cues=tuple(self.rows[i] for i in indices if self.rows[i].start//10<=tick<
                   max(self.rows[i].end,self.rows[i].start+10)//10 and channels(self.rows[i],mode))
        key=(cues,id(self.info),options)
        if not cues:self._clear_layer()
        elif key!=self.preview_key:
            self._clear_layer()
            self.preview_key=key
            try:self.layer_renderer.request(make_layer(cues,info,**options),0 if self.player.isPlaying() else 35)
            except ValueError as exc:self.statusBar().showMessage(str(exc),5000)
        self._prefetch_layer(pos,info,options)

    def _refresh_preview(self,frame_ms=None):
        if self.preview_mode!=self.OUTPUT or not self.rows:
            self.next_key=None
            self.layer_renderer.ahead=None
            self._clear_layer()
        if self.preview_mode==self.OFF or not self.rows:
            self.subtitle_preview.hide()
            return
        pos=self.current_position if frame_ms is None else frame_ms
        info=self._render_info()
        if self.preview_mode==self.OUTPUT:
            self._output_preview(pos,info)
            return
        active=self.table_model.indexer.between(self.rows,pos,pos+1)
        paused=not self.player.isPlaying()
        candidates=[self.selected] if paused and self.selected>=0 else active[:2]
        enabled=markdown(info)
        lines=[]
        for i in candidates:
            r=self.rows[i]
            value=plain(r.src,enabled)
            if r.dst and r.dst!=r.src:value+=(('' if not value else '\n')+plain(r.dst,enabled))
            if info.get('ext') in ('.ass','.ssa'):value=ass_plain(value)
            else:value=re.sub(r'\{\\[^}]*\}','',value).replace(r'\N','\n')
            if value.strip():lines.append(value)
        if not lines:
            if paused and self.selected>=0:lines=['（当前字幕尚无文字）']
            else:self.subtitle_preview.hide();return
        self.subtitle_preview.setText('\n'.join(lines))
        self.overlay.place_label()
        self.subtitle_preview.show()

    def _fullscreen(self):
        if self.video.isFullScreen():self.video.setFullScreen(False)
        else:self.video.setFullScreen(True)

    def save(self):
        if self.project_path or self._needs_project():return self.save_project()
        if not self.source or Path(self.source).suffix.lower()=='.txt':return self.save_as()
        return self._export(self.source,2 if any(r.dst for r in self.rows) else 0,self.info.get('enc','UTF-8'))

    def _needs_project(self):
        info=self._render_info()
        return bool(self.info.get('presentation') or 'markdown' in self.info or any(formatted(r,info) for r in self.rows))

    def save_as(self):
        path,_=QFileDialog.getSaveFileName(self,'另存字幕',self.source or '字幕.srt','SRT (*.srt);;ASS (*.ass);;SSA (*.ssa);;VTT (*.vtt);;TXT (*.txt)')
        if not path:return False
        if self._export(path,2 if any(r.dst for r in self.rows) else 0,'UTF-8'):
            self.source=path;return True
        return False

    def export_dialog(self):
        if not self.rows:return
        folder=self.settings.value('export_folder','')
        if not folder or not Path(folder).is_dir():
            folder=str(Path(self.source).parent) if self.source else str(Path.home())
        name=Path(self.source).stem+'_校对' if self.source else 'YuiSub_导出'
        dialog=ExportDialog(self,folder,name,2 if any(r.dst for r in self.rows) else 0)
        if dialog.exec()==QDialog.Accepted:
            self.settings.setValue('export_folder',str(Path(dialog.output_path).parent))
            self._export(dialog.output_path,dialog.mode.currentIndex(),dialog.encoding.currentText(),False)

    def _export(self,path,mode,enc,clean=True):
        try:
            styled=self._needs_project()
            if Path(path).suffix.lower() in ('.ass','.ssa') and self.info.get('ext') not in ('.ass','.ssa') and not styled:
                if QMessageBox.question(self,'格式转换','导出 ASS/SSA 将创建默认样式，原格式无法完整保留。继续？')!=QMessageBox.Yes:return False
            if self.info.get('ext') in ('.ass','.ssa') and Path(path).suffix.lower() not in ('.ass','.ssa'):
                if QMessageBox.question(self,'格式转换','目标格式不能保留 ASS 样式、注释及特效。继续？')!=QMessageBox.Yes:return False
            export(path,self.rows,self._render_info(),mode,enc)
            if clean and not styled:
                self.dirty=False
                self.recovery.unlink(missing_ok=True)
            self.statusBar().showMessage('已保存：'+path,5000)
            return True
        except Exception as e:self._error(str(e));return False

    def save_project(self):
        path=self.project_path
        if not path:
            path,_=QFileDialog.getSaveFileName(self,'保存工程',str(Path.home()/'未命名.yuisub'),'YuiSub 工程 (*.yuisub)')
        if not path:return False
        try:
            project(path,self._project_state(),True)
            remember_project(self.settings,path)
            self.project_path=path;self.dirty=False;self.recovery.unlink(missing_ok=True)
            self.statusBar().showMessage('工程已保存：'+path,5000);return True
        except Exception as e:self._error(str(e));return False

    def _project_state(self):
        info=self.info if self.legacy_plain else dict(self.info,markdown=markdown(self.info))
        return dict(rows=self.rows,info=info,queue=self.queue,source=self.source,media=self.media_path,selected=self.selected,position=self.player.position())

    def _autosave(self):
        if not self.dirty:return
        try:project(self.recovery,self._project_state())
        except OSError:pass

    def dragEnterEvent(self,e):
        if e.mimeData().hasUrls():e.acceptProposedAction()

    def dropEvent(self,e):
        for url in e.mimeData().urls():
            path=url.toLocalFile()
            if Path(path).suffix.lower() in MEDIA:self.open_media(path)
            elif Path(path).suffix.lower() in (*SUBS,'.yuisub'):self.open_subtitle(path)

    def eventFilter(self,obj,event):
        if event.type() in (QEvent.Show,QEvent.ThemeChange) and isinstance(obj,(QMainWindow,QDialog)) and obj.isWindow():
            dark_window_frame(obj)
        if event.type()==QEvent.MouseButtonPress and obj is self.table.viewport():
            self.selection_gesture=bool(event.modifiers() & (Qt.ControlModifier|Qt.ShiftModifier))
        if event.type()==QEvent.KeyPress and obj is self.table and event.key()==Qt.Key_Escape:
            self.select_batch('clear')
            return True
        if event.type()==QEvent.KeyPress and obj in (self.src,self.dst):
            pair={(Qt.Key_B,Qt.ControlModifier):'**',(Qt.Key_U,Qt.ControlModifier):'++',
                  (Qt.Key_I,Qt.ControlModifier|Qt.ShiftModifier):'*'}.get((event.key(),event.modifiers()))
            if pair:
                self._mark_text(obj,pair,pair)
                return True
        if (event.type()==QEvent.MouseButtonPress and isinstance(obj,QWidget)
            and obj.window() in (self,self.video) and QApplication.activePopupWidget() is None):
            focus=QApplication.focusWidget()
            if (isinstance(focus,(QPlainTextEdit,QLineEdit,QComboBox,QPushButton,QSlider,QCheckBox))
                and obj is not focus and not focus.isAncestorOf(obj)
                and not isinstance(obj,(QPlainTextEdit,QLineEdit,QComboBox))):
                self.setFocus(Qt.MouseFocusReason)
        if (event.type()==QEvent.KeyPress and event.key()==Qt.Key_Space and
            isinstance(obj,QWidget) and obj.window() in (self,self.video) and
            event.modifiers()==Qt.NoModifier and QApplication.activePopupWidget() is None and
            not isinstance(QApplication.focusWidget(),(QPlainTextEdit,QLineEdit,QComboBox,QPushButton,QSlider,QCheckBox))):
            self.toggle();return True
        return super().eventFilter(obj,event)

    def closeEvent(self,e):
        if self.burn_dialog and self.burn_dialog.busy:
            e.ignore()
            self.open_burn()
            self.statusBar().showMessage('请等待烧录完成或先取消烧录。',6000)
            return
        if not self._ensure_discard():e.ignore();return
        if self.wave_control:self.wave_control.stop()
        self.settings.setValue('layout_v3',self.main_split.saveState())
        self.settings.setValue('top_v3',self.top.saveState())
        self.settings.setValue('right_v3',self.right.saveState())
        QApplication.instance().removeEventFilter(self)
        e.accept()


def main():
    app=QApplication([])
    register_fonts()
    app.setFont(QFont(SC,10))
    app.setApplicationName('YuiSub')
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(QIcon(str(ICON)))
    app.setOrganizationName('YuiSub')
    window=Window()
    if not window.start():return 0
    return app.exec()
