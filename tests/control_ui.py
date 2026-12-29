"""Input geometry and click targets. Run on Windows with QT_SCALE_FACTOR=1, 1.25, 1.5, 2."""
import os
import tempfile
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QPoint, QSettings, QSignalBlocker, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QColorDialog, QComboBox,
    QDialog, QInputDialog, QLabel, QLineEdit, QPushButton, QStyle, QStyleOptionComboBox,
    QStyleOptionSpinBox, QWidget)

import yuisub.app as ed
from yuisub.fonts import SC, register_fonts
from yuisub.model import Cue

app=QApplication([])
register_fonts()
app.setFont(QFont(SC,10))
controls=set()


def spin(box):
    opt=QStyleOptionSpinBox()
    box.initStyleOption(opt)
    def rect(part):
        return box.style().subControlRect(QStyle.CC_SpinBox,opt,part,box)
    edit=box.lineEdit()
    area=edit.geometry()
    assert box.rect().contains(area) and area.width()>0
    if box.buttonSymbols()==box.ButtonSymbols.NoButtons:
        assert box.isReadOnly()
        return
    up,down=rect(QStyle.SC_SpinBoxUp),rect(QStyle.SC_SpinBoxDown)
    assert down.right()<up.left() and area.right()<down.left(),(area,down,up)
    # Ignore model updates while exercising the actual Qt buttons even for color channels.
    with QSignalBlocker(box):
        old=box.value()
        for value in (box.minimum(),box.maximum()):
            box.setValue(value)
            needed=edit.fontMetrics().horizontalAdvance(edit.text())+4
            assert needed<=area.width(),(edit.text(),needed,area)
        for button,step in [(down,-1),(up,1)]:
            assert box.rect().contains(button) and min(button.width(),button.height())>=22
            # A click delivered directly to the spin box could mask an overlapping editor.
            for x in (button.left()+1,button.center().x(),button.right()-1):
                p=QPoint(x,button.center().y())
                top=box.window()
                assert top.childAt(box.mapTo(top,p)) is box,(box,area,p)
                box.setValue(box.minimum() if step==1 else box.maximum())
                before=box.value()
                QTest.mouseClick(box,Qt.LeftButton,pos=p)
                assert abs(box.value()-before-step*box.singleStep())<1e-6,(box,button,p,before,box.value())
        box.setValue(old)
    controls.add(box)


def check(window):
    for _ in range(4):app.processEvents()
    visible=[c for c in window.findChildren(QWidget)
             if isinstance(c,(QAbstractSpinBox,QComboBox,QLineEdit,QPushButton,QLabel))
             and c.window() is window and c.isVisible()]
    for c in visible:
        if isinstance(c,QAbstractSpinBox):spin(c)
        if isinstance(c,QComboBox):
            opt=QStyleOptionComboBox()
            c.initStyleOption(opt)
            field,arrow=(c.style().subControlRect(QStyle.CC_ComboBox,opt,part,c)
                         for part in (QStyle.SC_ComboBoxEditField,QStyle.SC_ComboBoxArrow))
            assert field.width()>0 and not field.intersects(arrow) and c.rect().contains(arrow)
    for a,b in combinations(visible,2):
        if a.parentWidget() is b.parentWidget():
            assert not a.geometry().intersects(b.geometry()),(a,b,a.geometry(),b.geometry())


def inspect(window):
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    check(window)
    window.resize(1,1)
    check(window)
    window.hide()


with tempfile.TemporaryDirectory() as tmp, patch.object(ed.LayerRenderer,'request'):
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(Path(tmp)/'test.ini'),QSettings.IniFormat)
    w=ed.Window()
    w.rows=tuple(Cue(i*1200,i*1200+1000,'原文','译文') for i in range(12))
    w.table_model.refresh(w.rows)
    w.timeline.set_rows(w.rows)
    w.select(0)
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.show()
    for width in (1920,1366,1):
        w.resize(width,800)
        for kind in ('all','clear'):
            w.select_batch(kind)
            ref=None
            for mode in (w.REVIEW,w.OFF,w.OUTPUT,w.REVIEW):
                w.set_preview_mode(mode)
                check(w)
                geo=[b.geometry() for b in (w.progress,w.preview_slot,*w.preview_buttons.buttons())]
                assert ref is None or geo==ref,(ref,geo)
                ref=geo
            for b,key,step in [(w.preview_plus,'preview_size_value',1),(w.preview_minus,'preview_size_value',-1),
                               (w.faster,'rate_index',1),(w.slower,'rate_index',-1)]:
                assert w.childAt(b.mapTo(w,b.rect().center())) is b
                old=getattr(w,key)
                QTest.mouseClick(b,Qt.LeftButton)
                assert getattr(w,key)==old+step

    w.select_batch('all')
    style=ed.StyleDialog(w,w.rows)
    for tab in range(style.tabs.count()):
        style.tabs.setCurrentIndex(tab)
        style.resize(880,550)
        inspect(style)
    color=QColorDialog(style)
    color.setOption(QColorDialog.DontUseNativeDialog)
    inspect(color)
    markup=ed.MarkupDialog(w,[0,1])
    markup.flags['size'].setChecked(True)
    inspect(markup)
    pos=ed.PositionDialog(style,w.video,{},w.rows[0],[w.rows[0].uid])
    pos.enable_controls(True)
    inspect(pos)
    w.media_path='demo.mp4'
    burn=ed.BurnDialog(w)
    for mode in (0,1,2,1):
        burn.rate_mode.setCurrentIndex(mode)
        inspect(burn)
    with patch.object(QDialog,'exec',lambda dialog:inspect(dialog)):
        w.select_batch('range')
    inspect(ed.ExportDialog(w,tmp,'demo',2))
    options=QInputDialog(w)
    options.setComboBoxItems(['导入译文','按时间对应'])
    inspect(options)
    guide=ed.GuideDialog(w)
    guide.search.setText('字幕')
    inspect(guide)
    assert len(controls)>=31,len(controls)
    print('PASS:',app.platformName(),w.devicePixelRatioF(),len(controls),'spin boxes, dropdowns, adjacent controls and mouse targets')
    w.close()


