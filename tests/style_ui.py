"""Run offscreen with tests/materials.py --quick from the repository root."""
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings, Qt, QTimer, QThreadPool
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtTest import QTest

import yuisub.app as editor
from yuisub.fonts import register_fonts, SC, JP, SONG, MINCHO
from yuisub.style_ui import StyleDialog
from yuisub.styling import profile
from yuisub.storage import read, project
from yuisub.model import Cue

app=QApplication([])
assert {SC,JP}<=register_fonts()
app.setFont(QFont(SC,10))


def wait(predicate,timeout=15):
    start=time.monotonic()
    while not predicate():
        app.processEvents()
        time.sleep(.012)
        assert time.monotonic()-start<timeout,'Timed out'


with tempfile.TemporaryDirectory() as directory:
    tmp=Path(directory)
    os.environ['LOCALAPPDATA']=directory
    editor.QSettings=lambda *_:QSettings(str(tmp/'temp.ini'),QSettings.IniFormat)
    w=editor.Window()
    w.audio.setMuted(True)
    w.show()
    video=next(Path('.lab').rglob('日本語30.mp4')).resolve()
    work=tmp/'old.yuisub'
    rows=(Cue(0,2000,'**保留星号**','译文'),Cue(2500,4500,'テスト','另一句'),Cue(5000,7800,'原文','最后一句'))
    project(work,dict(rows=rows,info={'ext':'.srt'},media=str(video),selected=0,position=100))
    raw=work.read_bytes()
    w.open_subtitle(str(work))
    wait(lambda:w.timeline.wave is not None and w.player.hasVideo())
    w.timeline.wave=None  # Release the mapped PCM before deleting this temporary profile.
    assert w.rows==rows and not w.markdown_action.isChecked()
    assert '**保留星号**' in w.subtitle_preview.text()
    assert w.save_project() and json.loads(work.read_bytes())['info']=={'ext':'.srt'}
    w.markdown_action.trigger()
    assert w.video.layer.isNull() and w.subtitle_preview.text().startswith('保留星号')
    w.set_preview_mode(w.OUTPUT)
    wait(lambda:not w.video.layer.isNull())
    assert w.table_model.index(0,4).data()=='保留星号'
    assert w.table_model.index(0,4).data(Qt.EditRole)=='**保留星号**'
    w.dst.setFocus()
    w.dst.selectAll()
    QTest.keyClick(w.dst,Qt.Key_B,Qt.ControlModifier)
    assert w.rows[0].dst=='**译文**'
    w.player.play()
    wait(lambda:not w.video.image.isNull())
    w.player.pause()
    w.select(0)
    from PySide6.QtCore import QItemSelectionModel
    w.table.selectionModel().select(w.table_model.index(1,0),QItemSelectionModel.Select|QItemSelectionModel.Rows)
    assert len(w.table.selectionModel().selectedRows())==2
    dlg=StyleDialog(w,w.rows[:2])
    dlg.show()
    assert dlg.values()['src']['font']==JP and dlg.values()['dst']['font']==SC
    for key,name in [('src.font',MINCHO),('dst.font',SONG)]:
        family=dlg.fields[key]
        family.setCurrentIndex(family.findData(name))
    assert dlg.values()['src']['font']==MINCHO and dlg.values()['dst']['font']==SONG
    old=dlg.values()
    old['src']['font']='Legacy Family'
    dlg.load(old)
    assert dlg.values()['src']['font']=='Legacy Family'
    colors=[]
    def sample_background():
        picker=app.activeModalWidget()
        colors.append(picker.grab().toImage().pixelColor(6,6).name())
        picker.reject()
    for value in ('#e9285e','#17dca8'):
        field=dlg.fields['src.color']
        field.set_value(value)
        QTimer.singleShot(60,sample_background)
        field.click()
    assert len(set(colors))==1 and colors[0] not in ('#e9285e','#17dca8'),colors
    dlg.preset(2)
    dlg.fields['dst.size'].setValue(73)
    assert dlg.scope.currentIndex()==1
    wait(lambda:not dlg.preview.layer.isNull())
    QTest.mouseClick(dlg.preview,Qt.LeftButton)
    assert dlg.preview.zoom and dlg.preview.crop.isValid()
    path=tmp/'样式.json'
    with patch('yuisub.style_ui.QFileDialog.getSaveFileName',return_value=(str(path),'')):
        dlg.save_file()
    assert json.loads(path.read_text(encoding='utf8'))['dst']['size']==73
    dlg.preset(1)
    with patch('yuisub.style_ui.QFileDialog.getOpenFileName',return_value=(str(path),'')):
        dlg.load_file()
    assert dlg.fields['dst.size'].value()==73
    dlg.accept()
    w._set_info(dlg.result_info)
    assert all(profile(w.info,r.uid)['dst']['size']==73 for r in rows[:2])
    assert profile(w.info,rows[2].uid)['dst']['size']!=73
    w.undo()
    assert 'presentation' not in w.info
    w.redo()
    assert w.save_project() and read(work)['info']==w.info
    assert next(tmp.glob('*.bak')).is_file()
    assert [r.start for r in read(work)['rows']]==[0,2500,5000]
    w.open_burn()
    b=w.burn_dialog
    b.target.setText(str(tmp/'输出.mp4'))
    b.engine.setCurrentIndex(1)
    assert b.source_size==(384,216) and abs(b.source_fps-30)<.01
    b.resolution.setCurrentIndex(b.resolution.findData(480))
    b.fps.setCurrentIndex(b.fps.findData('60'))
    high=b.bitrate.value()
    b.fps.setCurrentIndex(b.fps.findData('25'))
    assert b.bitrate.isReadOnly() and b.bitrate.value()<high
    b.rate_mode.setCurrentIndex(2)
    assert not b.bitrate.isVisible()
    b.rate_mode.setCurrentIndex(1)
    b.bitrate.setValue(1600)
    assert not b.bitrate.isReadOnly() and not b.quality.isEnabled()
    b.preview_frame()
    def close_preview():
        modal=app.activeModalWidget()
        if modal and modal.windowTitle().startswith('烧录预览'):
            modal.accept()
            timer.stop()
    timer=QTimer()
    timer.timeout.connect(close_preview)
    timer.start(50)
    wait(lambda:not timer.isActive())
    b.launch()
    assert b.busy and w.burn_dialog==b
    b.reject()
    assert not b.isVisible() and w.burn_status.isVisible()
    w.open_burn()
    assert w.burn_dialog==b and b.isVisible()
    b.reject()
    w.dst.setPlainText('后台仍可编辑')
    wait(lambda:w.burn_dialog is None)
    assert (tmp/'输出.mp4').stat().st_size>200
    import av
    with av.open(str(tmp/'输出.mp4')) as c:
        v=c.streams.video[0]
        assert (v.width,v.height,v.average_rate)==(854,480,25)
    assert not w.burn_status.isVisible()
    w.dirty=False
    w.close()
    QThreadPool.globalInstance().waitForDone(10000)
    app.processEvents()
print('PASS: literal old text, markup shortcut, styles by selection, presets, undo, frame preview and background export')

