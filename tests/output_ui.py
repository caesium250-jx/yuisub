"""Main-window preview, playback transitions and actual burn-in geometry."""
import os
from pathlib import Path
from unittest.mock import patch
import subprocess
import tempfile
import time

import av
import numpy as np
from PySide6.QtCore import Qt, QSettings, QThreadPool, QUrl, QPoint
from PySide6.QtGui import QFont, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from yuisub import app as ed
from yuisub.audio import FF, FLAGS
from yuisub.burn import burn
from yuisub.fonts import register_fonts, SC
from yuisub.model import Cue
from yuisub.styling import apply_position, apply_style, position, PRESETS

app=QApplication([])
register_fonts()
app.setFont(QFont(SC,10))


def wait(predicate,timeout=6):
    start=time.monotonic()
    while not predicate():
        app.processEvents()
        time.sleep(.008)
        assert time.monotonic()-start<timeout, (w.current_position,w.preview_key,w.statusBar().currentMessage())


def rgb(image):
    img=image.convertToFormat(QImage.Format_RGBA8888_Premultiplied)
    return np.frombuffer(img.constBits(),np.uint8).reshape(img.height(),img.width(),4)[:,:,:3].copy()


def box(pixels):
    y,x=np.nonzero(pixels.max(axis=2)>110)
    assert x.size
    return np.array([x.min(),y.min(),x.max(),y.max()],int)


def click(mode):
    QTest.mouseClick(w.preview_buttons.button(mode),Qt.LeftButton)
    assert w.preview_actions.actions()[mode].isChecked()
    assert w.preview_minus.isVisible()==(mode==w.REVIEW)
    assert w.output_content.isVisible()==(mode==w.OUTPUT)


with tempfile.TemporaryDirectory() as tmp:
    path=Path(tmp)
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(path/'qt.ini'),QSettings.IniFormat)
    src=path/'video.mp4'
    subprocess.run([FF,'-v','error','-f','lavfi','-i','color=black:s=960x540:r=30',
                    '-f','lavfi','-i','anullsrc=r=48000:cl=mono','-t','4',
                    '-c:v','libx264','-c:a','aac',str(src)],check=True,creationflags=FLAGS)
    w=ed.Window()
    w.audio.setMuted(True)
    w.show()
    w.open_media(str(src))
    wait(lambda:w.player.hasVideo() and w.timeline.wave is not None)
    with patch.object(ed.QFileDialog,'getOpenFileName',return_value=('','')) as picker:
        w.choose_media()
        w.choose_subtitle()
        assert all(Path(call.args[2])==path.resolve() for call in picker.call_args_list)
    w.timeline.wave=None
    rows=(Cue(0,1000,'朝の光','**清晨**'),Cue(1400,2400,'[top]日本語','[color=#00FF00]绿色[/color]'),
          Cue(2400,3500,'最後の一言'))
    w.rows=rows
    w.table_model.refresh(rows)
    w.timeline.set_rows(rows)
    w.info=apply_position(apply_style({},PRESETS['综艺亮黄']),[320,770],[rows[0].uid])
    w.select(1)
    w.seek(400)
    assert w.subtitle_preview.text()=='日本語\n绿色'
    w._set_preview_size(42)
    app.processEvents()
    geometry=w.progress.geometry()
    paused_at=(w.progress.value(),w.player.position())
    slot=w.preview_slot.geometry()
    modes=[b.geometry() for b in w.preview_buttons.buttons()]
    assert geometry.right()<slot.left() and slot.right()<modes[0].left()
    assert all(w.preview_slot.rect().contains(c.geometry()) for c in w.review_controls)
    assert w.preview_plus.geometry().width()>0
    click(w.OFF)
    app.processEvents()
    assert (w.progress.value(),w.player.position())==paused_at
    assert w.progress.geometry()==geometry
    assert w.preview_slot.geometry()==slot and [b.geometry() for b in w.preview_buttons.buttons()]==modes
    assert w.subtitle_preview.isHidden() and w.video.layer.isNull()
    click(w.OUTPUT)
    wait(lambda:not w.video.layer.isNull())
    assert (w.progress.value(),w.player.position())==paused_at
    assert w.progress.geometry()==geometry
    assert w.preview_slot.geometry()==slot and [b.geometry() for b in w.preview_buttons.buttons()]==modes
    assert w.preview_slot.rect().contains(w.output_content.geometry())
    assert w.output_content.mapTo(w.progress.parent(),QPoint()).x()>geometry.right()
    assert w.subtitle_preview.isHidden()
    actual=rgb(w.video.layer)
    assert actual.shape==(540,960,3)
    assert box(actual)[1]>350
    w.open_burn()
    assert w.burn_dialog.mode.currentIndex()==2
    w.burn_dialog.mode.setCurrentIndex(1)
    assert w.output_content.currentIndex()==1
    w.burn_dialog.reject()
    wait(lambda:not w.video.layer.isNull())
    single=rgb(w.video.layer)
    assert np.count_nonzero(single)<np.count_nonzero(actual)
    w.seek(2800)
    assert w.video.layer.isNull()
    w.output_content.setCurrentIndex(2)
    wait(lambda:not w.video.layer.isNull())
    w.seek(1120)
    assert w.video.layer.isNull() and w.subtitle_preview.isHidden()
    w.seek(1750)
    wait(lambda:not w.video.layer.isNull())
    top=rgb(w.video.layer)
    assert box(top)[3]<150
    w.output_content.setCurrentIndex(3)
    wait(lambda:not w.video.layer.isNull())
    assert not np.array_equal(top,rgb(w.video.layer))
    w.output_content.setCurrentIndex(2)
    w.seek(400)
    wait(lambda:not w.video.layer.isNull())
    click(w.REVIEW)
    assert w.video.layer.isNull() and w.subtitle_preview.text()=='日本語\n绿色'
    w._set_preview_size(15)
    click(w.OUTPUT)
    wait(lambda:not w.video.layer.isNull())
    assert np.array_equal(actual,rgb(w.video.layer))
    assert not w.dirty
    out=path/'out.mp4'
    burn(src,out,rows,w.info,2,4000,engine=1)
    with av.open(str(out)) as c:
        for i,f in enumerate(c.decode(video=0)):
            if i not in (12,51):continue
            ref=f.to_ndarray(format='rgb24')
            layer=actual if i==12 else top
            assert abs(box(ref)-box(layer)).max()<=3,(box(ref),box(layer))
            assert np.abs(ref.astype(float)-layer).mean()<1.5
    w.seek(200)
    w.player.play()
    wait(lambda:550<w.player.position()<850)
    assert not w.video.layer.isNull() and box(rgb(w.video.layer))[1]>350
    wait(lambda:1100<w.player.position()<1330)
    assert w.video.layer.isNull()
    wait(lambda:1650<w.player.position()<1950)
    assert not w.video.layer.isNull() and box(rgb(w.video.layer))[3]<150
    w.player.pause()
    w.seek(400)
    w._select_ranges([(0,1)],0)
    wait(lambda:not w.video.layer.isNull())
    base=w.info
    def drag(delta,cancel=False):
        QTest.qWait(45)
        wait(lambda:w.video.uid==rows[0].uid)
        start=w.video.block().center().toPoint()
        QTest.mouseMove(w.video,QPoint(5,5))
        QTest.mouseMove(w.video,start)
        QTest.qWait(20)
        assert w.video.hover,(start,w.video.block(),w.video.uid)
        QTest.mousePress(w.video,Qt.LeftButton,pos=start)
        QTest.mouseMove(w.video,start+delta)
        if cancel:QTest.keyClick(w.video,Qt.Key_Escape)
        QTest.mouseRelease(w.video,Qt.LeftButton,pos=start+delta)
    drag(QPoint(15,-25),True)
    assert w.info==base
    drag(QPoint(70,-50))
    placed=position(w.info,rows[0].uid)
    assert placed[0]>320 and placed[1]<770 and position(w.info,rows[1].uid)==placed
    assert position(w.info,rows[2].uid) is None and w.rows==rows and w._selected_indices()==[0,1]
    w.undo()
    assert w.info==base
    w._select_ranges([(0,0)],0)
    wait(lambda:not w.video.layer.isNull())
    w.open_burn()
    b=w.burn_dialog
    b.aspect.setCurrentIndex(b.aspect.findData('9:16'))
    assert b.output_size(b.resolution.currentData())==(1080,1920)
    assert w.video.picture().height()>w.video.picture().width()
    b.fit.setCurrentIndex(b.fit.findData('crop'))
    assert w.video.fit=='crop'
    b.reject()
    wait(lambda:not w.video.layer.isNull())
    drag(QPoint(24,-80))
    assert position(w.info,rows[0].uid)[1]<770 and position(w.info,rows[1].uid) is None
    assert w.progress.geometry()==geometry
    w.seek(1800)
    w._set_info(apply_position(w.info,[650,450],[rows[1].uid]))
    QTest.qWait(60)
    click(w.OFF)
    QTest.qWait(400)
    assert w.video.layer.isNull() and w.subtitle_preview.isHidden()
    w.player.setSource(QUrl())
    w.dirty=False
    w.close()
    QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
    w=ed.Window()
    assert w.preview_mode==w.OFF and w.preview_buttons.checkedId()==w.OFF
    with patch.object(ed.QFileDialog,'getOpenFileName',return_value=('','')) as picker:
        w.choose_media()
        assert Path(picker.call_args.args[2])==path.resolve()
    w.close()
print('PASS: three modes, actual MP4 vs main overlay, gaps, playback, order, font independence, stale renders')
