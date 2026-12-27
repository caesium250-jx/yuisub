"""Exercise mouse/keyboard handoff and review colors using a temporary project."""
import os
import json
import tempfile
from pathlib import Path

from PySide6.QtCore import QEventLoop, QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import yuisub.app as editor
from yuisub.storage import read


def wait_until(condition):
    loop=QEventLoop()
    poll=QTimer()
    poll.timeout.connect(lambda:loop.quit() if condition() else None)
    poll.start(25)
    QTimer.singleShot(10000,loop.quit)
    loop.exec()
    poll.stop()
    assert condition(), 'Timed out waiting for media or project'


def click(widget,point=QPoint()):
    QTest.mouseClick(widget,Qt.LeftButton,Qt.NoModifier,point)
    app.processEvents()


def check_tint(row,green):
    image=w.table.viewport().grab().toImage()
    for col in range(7):
        rect=w.table.visualRect(w.table_model.index(row,col))
        pixel=image.pixelColor((rect.topLeft()+QPoint(6,3))*image.devicePixelRatio())
        if green:assert pixel.green()>pixel.red()+12,(row,col,pixel.name())
        else:assert pixel.red()>pixel.green()+12,(row,col,pixel.name())


app=QApplication([])
with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    editor.QSettings=lambda *_: QSettings(str(Path(tmp)/'ui.ini'),QSettings.IniFormat)
    # A real 0.5.1 save with only the machine-specific media path replaced.
    legacy=json.loads(Path(__file__).with_name('legacy-051.json').read_text(encoding='utf-8-sig'))
    legacy['media']=str(next(Path('.lab').rglob(legacy['media'])).resolve())
    fixture=json.dumps(legacy,ensure_ascii=False).encode('utf-8')
    path=Path(tmp)/'copy.yuisub'
    path.write_bytes(fixture)
    original=read(path)
    w=editor.Window()
    w.audio.setMuted(True)
    w.show()
    w.open_subtitle(str(path))
    wait_until(lambda:w.timeline.wave is not None and w.resume_position is None)
    w.timeline.wave=None
    assert w.rows==original['rows'] and w.selected==original['selected']==1
    assert w.table_model.index(2,6).data()=='未校对'
    assert w.rows[2].changed(note='').review_mark=='未校对'
    assert abs(w.player.position()-original['position'])<35,w.player.position()
    assert not w.dirty and path.read_bytes()==fixture
    assert w.save_project() and read(path)==original
    assert next(path.parent.glob('*.bak')).read_bytes()==fixture
    assert json.loads(path.read_bytes())==legacy
    check_tint(0,True)
    check_tint(1,False)
    w.select(0)
    check_tint(0,True)
    check_tint(1,False)
    click(w.slower)
    assert abs(w.player.playbackRate()-.9)<.001
    click(w.speed)
    click(w.faster)
    assert w.player.playbackRate()==1.25
    click(w.speed)
    assert w.player.playbackRate()==1

    click(w.dst.viewport())
    before=w.dst.toPlainText()
    QTest.keyClicks(w.dst,' ,.')
    assert len(w.dst.toPlainText())==len(before)+3 and not w.player.isPlaying()
    for target in (w.video,w.prev,w.timeline,w.speed):
        click(w.dst.viewport())
        assert w.dst.hasFocus()
        before=w.rows
        click(target)
        assert not w.dst.hasFocus()
        QTest.keyClick(app.focusWidget() or w,Qt.Key_Space)
        assert w.player.isPlaying() and w.rows==before
        w.player.pause()
    click(w.src.viewport())
    click(w.table.viewport(),w.table.visualRect(w.table_model.index(0,4)).center())
    before=w.rows
    pos=w.player.position()
    QTest.keyClick(app.focusWidget() or w,Qt.Key_Period)
    assert w.rows==before and w.player.position()>pos
    click(w.start_edit)
    w.start_edit.selectAll()
    QTest.keyClicks(w.start_edit,'0.6')
    click(w.video)
    assert w.rows[0].start==600
    t=w.timeline
    t.start=0
    t.mspp=10
    y=t.height()-24
    for x,expected in [(60,(0,'start')),(120,(0,'move')),(198,(0,'end')),(202,(1,'start'))]:
        QTest.mouseMove(t,QPoint(x,y))
        assert t.hover==expected,(x,t.hover)
    QTest.mousePress(t,Qt.LeftButton,Qt.NoModifier,QPoint(202,y))
    QTest.mouseMove(t,QPoint(212,y))
    QTest.mouseRelease(t,Qt.LeftButton,Qt.NoModifier,QPoint(212,y))
    assert w.rows[1].start==2100 and w.rows[0].end==2000
    QTest.mouseMove(t,QPoint(220,50))
    assert t.hover is None
    def drag(x,dest):
        QTest.mousePress(t,Qt.LeftButton,Qt.NoModifier,QPoint(x,y))
        QTest.mouseMove(t,QPoint(dest,y))
        QTest.mouseRelease(t,Qt.LeftButton,Qt.NoModifier,QPoint(dest,y))
        assert not w.table_model.indexer.overlaps()
    drag(300,800)
    assert (w.rows[1].start,w.rows[1].end)==(2600,4500)
    drag(320,20)
    assert (w.rows[1].start,w.rows[1].end)==(2000,3900)
    drag(390,700)
    assert w.rows[1].end==4500
    drag(201,80)
    assert w.rows[1].start==2000
    click(w.start_edit)
    w.start_edit.selectAll()
    QTest.keyClicks(w.start_edit,'0.1')
    click(w.video)
    assert w.start_edit.text()=='00:00:02.000'
    w.seek(6500)
    w.set_edge('end')
    assert w.rows[1].end==4500
    w.table_model.setData(w.table_model.index(1,3),'9.0')
    assert w.rows[1].end==4500 and w.rows[2]==original['rows'][2]
    assert not w.table_model.indexer.overlaps()
    w.dirty=False
    w.close()
print('Review UI and previous project roundtrip passed')
