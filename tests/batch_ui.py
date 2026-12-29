"""Real multiselect gestures and batch operations in an isolated Qt profile."""
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings, Qt, QThreadPool, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QSpinBox
from PySide6.QtTest import QTest

import yuisub.app as ed
from yuisub.fonts import register_fonts, SC
from yuisub.model import Cue
from yuisub.position_ui import PositionDialog
from yuisub.styling import position
from yuisub.storage import read

app=QApplication([])
register_fonts()
app.setFont(QFont(SC,10))

with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(Path(tmp)/'test.ini'),QSettings.IniFormat)
    w=ed.Window()
    w.show()
    table=w.table
    rows=tuple(Cue(i*2000,i*2000+1500,'字幕'+str(i),'译文'+str(i),
                   note=('未校对','有疑问','已校对')[i%3],locked=i==4) for i in range(10))
    w.rows=rows
    w.table_model.refresh(rows)
    w.timeline.set_rows(rows)
    w.select(0)
    app.processEvents()

    def click(i,modifier=Qt.NoModifier,col=4,button=Qt.LeftButton):
        ix=w.table_model.index(i,col)
        table.scrollTo(ix)
        app.processEvents()
        QTest.mouseClick(table.viewport(),button,modifier,table.visualRect(ix).center())
        app.processEvents()

    click(0)
    click(2,Qt.ControlModifier,6)
    assert w._selected_indices()==[0,2] and w.rows==rows, w._ranges()
    click(2,Qt.ControlModifier,6)
    assert w._selected_indices()==[0] and w.selected==0 and w.rows==rows
    click(2)
    click(5,Qt.ShiftModifier)
    assert w._selected_indices()==[2,3,4,5],w._ranges()
    assert w.batch_buttons['已校对'].isVisible() and not w.mode.isVisible()
    assert w.batch_label.isVisible() and w.batch_label.text()=='批量编辑'
    assert w.batch_label.geometry().right()<w.batch_buttons['未校对'].x()
    click(3,button=Qt.RightButton)
    assert w._selected_indices()==[2,3,4,5],w._ranges()
    QTest.mouseClick(w.batch_buttons['有疑问'],Qt.LeftButton)
    assert w._selected_indices()==[2,3,4,5]
    assert all(w.rows[i]==(r.changed(note='有疑问') if 2<=i<=5 else r) for i,r in enumerate(rows))
    assert len(w.history.undo)==1
    w.undo()
    assert w.rows==rows and w._selected_indices()==[2,3,4,5]
    w.redo()
    assert w._selected_indices()==[2,3,4,5] and w.rows[3].note=='有疑问'
    w.undo()
    def set_from_menu():
        menu=app.activePopupWidget()
        try:
            mark=next(a.menu() for a in menu.actions() if a.text().startswith('统一校对状态'))
            next(a for a in mark.actions() if a.text()=='未校对').trigger()
        finally:menu.close()
    QTimer.singleShot(40,set_from_menu)
    w._table_menu(table.visualRect(w.table_model.index(3,4)).center())
    assert w._selected_indices()==[2,3,4,5] and w.rows[2].note==w.rows[5].note=='未校对'
    assert w.rows[4]==rows[4]
    w.undo()
    menu_seen=[]
    def pick_questions():
        menu=app.activePopupWidget()
        if menu is w.batch_menu:
            action=next(a for a in menu.actions() if a.text().startswith('选择有疑问'))
            menu_seen.append(action.text())
            QTest.mouseClick(menu,Qt.LeftButton,pos=menu.actionGeometry(action).center())
        elif menu:menu.close()
    QTimer.singleShot(60,pick_questions)
    QTest.mouseClick(w.select_button,Qt.LeftButton)
    QTest.qWait(120)
    assert menu_seen, 'selection menu did not open'
    assert w._selected_indices()==[1,4,7]
    w.mark_selection('已校对')
    assert [i for i,r in enumerate(rows) if w.rows[i]!=r]==[1,7]
    assert w._selected_indices()==[1,4,7]
    timer=QTimer()
    def move():
        dialog=app.activeModalWidget()
        if isinstance(dialog,PositionDialog) and dialog.apply.isEnabled():
            timer.stop()
            assert len(dialog.uids)==2 and dialog.scope.currentData()=='selected'
            dialog.set_point(400,240)
            dialog.apply.click()
    timer.timeout.connect(move)
    timer.start(30)
    w.move_selection.click()
    assert w._selected_indices()==[1,4,7]
    assert [position(w.info,r.uid) for r in rows]==[[400,240] if i in (1,7) else None for i in range(10)]
    w.project_path=str(Path(tmp)/'batch.yuisub')
    assert w.save_project()
    saved=read(w.project_path)
    assert saved['rows']==w.rows and saved['info']['positions']==w.info['positions']
    w.undo()
    assert 'positions' not in w.info and w._selected_indices()==[1,4,7]
    w.select_batch('invert')
    assert w._selected_indices()==[0,2,3,5,6,8,9]
    QTest.keyClick(table,Qt.Key_A,Qt.ControlModifier)
    assert len(w._selected_indices())==10 and w.review_title.text()=='已选 10 句'
    QTest.keyClick(table,Qt.Key_Escape)
    assert not w._selected_indices() and w.selected==-1 and w.mode.isVisible()
    def choose_range():
        d=app.activeModalWidget()
        a,b=d.findChildren(QSpinBox)
        a.setValue(3)
        b.setValue(7)
        d.accept()
    QTimer.singleShot(20,choose_range)
    w.select_batch('range')
    assert w._selected_indices()==[2,3,4,5,6]
    click(1)
    assert w._selected_indices()==[1] and w.mode.isVisible()
    assert not w.batch_label.isVisible()
    click(1,col=6)
    assert w.rows[1].note=='有疑问'
    w.select_batch('all')
    w.mark_selection('有疑问')
    w.select_batch('未校对')
    assert w.selected==-1 and not w._selected_indices()
    w.select(0)
    w.dst.setFocus()
    QTest.keyClick(w.dst,Qt.Key_A,Qt.ControlModifier)
    assert w.dst.textCursor().hasSelection() and w._selected_indices()==[0]
    w.dirty=False
    w.close()
    QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
print('PASS: Ctrl/Shift, right-click, status, locked rows, undo/redo, multi-position, range, filter, save')
