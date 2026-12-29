"""Offscreen placement in the real editor, including drag and scope changes."""
import os
import tempfile
import time
from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt, QSettings, QPoint, QThreadPool, QTimer
from PySide6.QtGui import QFont, QImage
from PySide6.QtTest import QTest

import yuisub.app as ed
from yuisub.fonts import register_fonts, SC
from yuisub.model import Cue
from yuisub.position_ui import PositionDialog
from yuisub.style_ui import StyleDialog
from yuisub.styling import apply_style, position, profile, PRESETS
from yuisub.storage import read

app=QApplication([])
register_fonts()
app.setFont(QFont(SC,10))


def wait(test):
    t=time.monotonic()
    while not test():
        app.processEvents()
        time.sleep(.01)
        assert time.monotonic()-t<6


def load_dialog():
    d=app.activeModalWidget()
    if not isinstance(d,PositionDialog) or not d.apply.isEnabled():return
    timer.stop()
    d.set_point(380,240)
    d.apply.click()


with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(Path(tmp)/'profile.ini'),QSettings.IniFormat)
    w=ed.Window()
    w.show()
    rows=(Cue(0,1000,'**テスト**','第一句'),Cue(1100,2100,'[top]テスト','第二句'))
    w.rows=rows
    w.table_model.refresh(w.rows)
    w.timeline.set_rows(rows)
    w.select(1)
    w.info=apply_style({},PRESETS['综艺亮黄'],[rows[0].uid])
    original=w.info
    w.video.image=QImage(1280,720,QImage.Format_RGB32)
    w.video.image.fill(Qt.black)
    timer=QTimer()
    timer.timeout.connect(load_dialog)
    timer.start(40)
    w.edit_position()
    assert position(w.info,rows[0].uid) is None
    assert position(w.info,rows[1].uid)==[380,240]
    assert w.rows==rows and w._needs_project()
    assert w.info['presentation']==original['presentation']
    w.undo()
    assert w.info==original
    w.redo()
    assert position(w.info,rows[1].uid)==[380,240]
    w.project_path=str(Path(tmp)/'位置.yuisub')
    assert w.save_project()
    data=read(w.project_path)
    assert data['rows']==rows and position(data['info'],rows[1].uid)==[380,240]

    def dialog():
        d=PositionDialog(w,w.video,w.info,rows[1],[rows[1].uid])
        d.show()
        wait(lambda:d.apply.isEnabled())
        return d

    d=dialog()
    canvas=d.canvas
    dest=canvas.picture().center().toPoint()
    start=canvas.block().center().toPoint()
    QTest.mousePress(canvas,Qt.LeftButton,pos=start)
    QTest.mouseMove(canvas,dest)
    QTest.mouseRelease(canvas,Qt.LeftButton,pos=dest)
    assert all(abs(v-500)<12 for v in d.point),d.point
    prev=d.point
    QTest.keyClick(canvas,Qt.Key_Right)
    assert d.point[0]==prev[0]+1
    QTest.keyClick(canvas,Qt.Key_Up,Qt.ShiftModifier)
    assert d.point[1]==prev[1]-10
    QTest.mouseClick(canvas,Qt.LeftButton,pos=canvas.picture().topLeft().toPoint()+QPoint(1,1))
    assert min(d.point)>1
    d.scope.setCurrentIndex(d.scope.findData('base'))
    d.x.setValue(50)
    d.y.setValue(74)
    d.apply.click()
    w._set_info(d.result_info)
    assert position(w.info,rows[0].uid)==[500,740]
    assert position(w.info,rows[1].uid)==[380,240]
    d=dialog()
    d.reset.click()
    assert d.canvas.point==[500,740]
    d.apply.click()
    assert position(d.result_info,rows[1].uid)==[500,740]
    assert 'overrides' not in d.result_info['positions']
    d=dialog()
    d.scope.setCurrentIndex(d.scope.findData('all'))
    d.reset.click()
    d.apply.click()
    assert 'positions' not in d.result_info
    assert d.result_info['presentation']==original['presentation']
    style=StyleDialog(w,[rows[0]])
    style.show()
    style.tabs.setCurrentIndex(2)
    timer.start(40)
    style.move_btn.click()
    style.accept()
    assert style.result_info['presentation']==original['presentation']
    assert position(style.result_info,rows[0].uid)==[380,240]
    w.dirty=False
    w.close()
    QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
print('PASS: positioning, click, drag, keyboard, global scope, reset, undo and project round trip')
