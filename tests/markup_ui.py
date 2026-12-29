"""Exercise batch markup through the real editor in an isolated profile."""
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings, QThreadPool, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import yuisub.app as ed
from yuisub.fonts import register_fonts, SC
from yuisub.model import Cue
from yuisub.storage import read
from yuisub.styling import markdown,plain

app=QApplication([])
register_fonts()
app.setFont(QFont(SC,10))
with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(Path(tmp)/'test.ini'),QSettings.IniFormat)
    w=ed.Window()
    w.show()
    rows=tuple(Cue(i*2000,i*2000+1500,'今日はいい天気ですね。',dst,locked=i==3,note='有疑问')
               for i,dst in enumerate(('今天的天气真好。','不在选区','[top]*斜体*和正文','锁定行','')))
    w.rows=rows
    w.table_model.refresh(rows)
    w.timeline.set_rows(rows)
    w._select_ranges([(0,0),(2,4)],0)
    app.processEvents()
    assert w.markup_selection.isVisible()
    if os.getenv('YUISUB_SHOT'):w.right.grab().save('.lab/md-header.png')

    def run(configure,shortcut=False):
        errors=[]
        def action():
            d=app.activeModalWidget()
            try:
                assert isinstance(d,ed.MarkupDialog)
                configure(d)
                assert not d.isVisible()
            except BaseException as error:
                errors.append(error)
                if d:d.reject()
        QTimer.singleShot(45,action)
        if shortcut:
            w.table.setFocus()
            QTest.keyClick(w.table,Qt.Key_M,Qt.ControlModifier|Qt.ShiftModifier)
            QTest.qWait(100)
        else:w.markup_selection.click()
        if errors:raise errors[0]

    def apply(d):
        assert list(d.target.currentData())==['dst']
        assert not d.apply.isEnabled()
        d.flags['bold'].click()
        d.flags['color'].click()
        assert '可处理 2 句' in d.note.text(),d.note.text()
        assert d.apply.isEnabled()
        for _ in range(150):
            QTest.qWait(20)
            if not d.preview.crop.isEmpty():break
        assert not d.preview.crop.isEmpty(),d.note.text()
        if os.getenv('YUISUB_SHOT'):d.grab().save('.lab/md.png')
        d.apply.click()

    run(apply,shortcut=True)
    changed=w.rows
    assert changed[0].dst=='[color=#FFD54F]**今天的天气真好。**[/color]',changed[0]
    assert changed[0].src==rows[0].src and w.dst.toPlainText()==changed[0].dst
    assert [i for i in range(5) if changed[i]!=rows[i]]==[0,2]
    assert w._selected_indices()==[0,2,3,4] and w.timeline.rows==w.table_model.rows==changed
    run(apply)
    assert w.rows==changed and len(w.history.undo)==1
    w.undo()
    assert w.rows==rows and w._selected_indices()==[0,2,3,4]
    w.redo()
    assert w.rows==changed
    w.project_path=str(Path(tmp)/'markup.yuisub')
    assert w.save_project() and read(w.project_path)['rows']==changed

    def remove(d):
        d.operation.setCurrentIndex(1)
        d.flags['color'].click()
        d.apply.click()
    run(remove)
    assert w.rows[0].dst=='**今天的天气真好。**'
    def clear(d):
        d.operation.setCurrentIndex(2)
        d.apply.click()
    run(clear)
    assert w.rows[0]==rows[0] and w.rows[2].dst=='[top]斜体和正文'
    assert plain(w.rows[2].dst)==plain(rows[2].dst)
    w.mode.setCurrentIndex(1)
    def cancel(d):
        assert d.target.count()==1 and list(d.target.currentData())==['src']
        d.flags['bold'].click()
        d.reject()
    before=w.rows
    run(cancel)
    assert before==w.rows
    w.mode.setCurrentIndex(0)
    w.legacy_plain=True
    w.info={'ext':'.srt'}
    w.markdown_action.setChecked(False)
    def legacy(d):
        d.target.setCurrentIndex(2)
        d.flags['underline'].click()
        assert d.enable_md.isVisible() and not d.apply.isEnabled()
        d.enable_md.click()
        assert d.apply.isEnabled()
        d.apply.click()
    run(legacy)
    assert markdown(w._render_info()) and w.rows[0].src.startswith('++') and w.rows[0].dst.startswith('++')
    assert w.rows[4].dst=='' and w.rows[4].src.startswith('++') and w.rows[3]==rows[3]
    w.undo()
    assert not markdown(w._render_info()) and w.rows==before
    w.dirty=False
    w.close()
    QThreadPool.globalInstance().waitForDone(6000)
    app.processEvents()
print('PASS: batch Markdown, shortcut, preview, undo/redo, locked rows, save, remove, modes, legacy opt-in')
