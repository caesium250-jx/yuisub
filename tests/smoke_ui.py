"""Launch the real editor offscreen and exercise the editing workflow."""
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from yuisub.app import ExportDialog, Window
from yuisub.storage import parse

app=QApplication([])
window=Window()
window.show()
video=next(Path('.lab').rglob('日本語30.mp4'))
window.open_media(str(video))
def check_ready():
    if window.timeline.wave is not None:app.quit()
poll=QTimer();poll.timeout.connect(check_ready);poll.start(50)
QTimer.singleShot(10000,app.quit)
app.exec()
poll.stop()
assert window.player.duration()==10000
assert window.progress.maximum()==10000
assert window.timeline.wave is not None
assert len(window.pts)==300
window.player.play()
frame_poll=QTimer()
frame_poll.timeout.connect(lambda:app.quit() if not window.video.image.isNull() else None)
frame_poll.start(30)
QTimer.singleShot(3000,app.quit)
app.exec()
frame_poll.stop()
assert not window.video.image.isNull()
assert window.subtitle_preview.parentWidget() is window.video
window.player.pause()
window.video.setFullScreen(True)
assert window.video.isFullScreen()
window.video.setFullScreen(False)
assert not window.video.isFullScreen()
assert window.main_split.count()==2
assert window.right.widget(0) is window.table
assert window.table_model.columnCount()==7
window.add_cue(1234,3456)
window.src.setPlainText('日本語')
window.dst.setPlainText('中文字幕')
assert window.rows[0].src=='日本語'
assert window.rows[0].dst=='中文字幕'
window._change(0,window.rows[0].changed(end=4000))
assert window.rows[0].end==4000
window.undo()
assert window.rows[0].end==3456
window.redo()
assert window.rows[0].end==4000
window.add_cue(5000,6000)
window.select(0)
assert window.insert_gap(1)
assert (window.rows[1].start,window.rows[1].end,window.rows[1].track)==(4000,5000,1)
assert not window.add_cue(3500,4500)
window.cycle_mark(1)
assert window.rows[1].note=='已校对'
window.cycle_mark(1)
assert window.rows[1].note=='有疑问'
window.table.clicked.emit(window.table_model.index(1,6))
assert window.rows[1].note=='未校对'
assert window.table_model.index(1,6).data()=='未校对'
window._apply_translation({0:'早上好',1:'第二句'})
assert window.rows[0].src=='日本語'
assert window.rows[0].end==4000
window.select(0)
window.seek(3000);window._position(3000)
assert '日本語' in window.subtitle_preview.text()
assert window.overlay.video_size.width()==384
picture_bottom=(window.overlay.height()+window.overlay.width()/(384/216))/2
assert window.subtitle_preview.geometry().bottom()<picture_bottom
initial_preview_size=window.preview_size_value
QTest.mouseClick(window.preview_plus,Qt.LeftButton)
assert window.preview_size_value==min(48,initial_preview_size+1)
assert window.subtitle_preview.font().pointSize()==window.preview_size_value
QTest.mouseClick(window.preview_minus,Qt.LeftButton)
assert window.preview_size_value==initial_preview_size
QTest.mouseClick(window.preview_buttons.button(window.OFF),Qt.LeftButton)
assert window.subtitle_preview.isHidden()
assert window.preview_actions.actions()[window.OFF].isChecked()
window.preview_actions.actions()[window.REVIEW].trigger()
assert window.preview_buttons.checkedId()==window.REVIEW
assert not window.subtitle_preview.isHidden()
window.select(2)
assert '尚无文字' in window.subtitle_preview.text()
window.select(0)
window.timeline.mspp=10
window.timeline.start=0
assert window.timeline._hit(window.timeline.time_x(2000),window.timeline.height()-25)[0]==0
with tempfile.TemporaryDirectory() as directory:
    dialog=ExportDialog(window,directory,'校对版',2)
    dialog._accept()
    assert Path(dialog.output_path).name=='校对版.srt'
    output=Path(directory)/'中文字幕.srt'
    assert window._export(str(output),2,'UTF-8')
    cues,_,_=parse(output.read_bytes(),'.srt')
    assert (cues[0].start,cues[0].end)==(1234,4000)
    assert cues[0].src=='日本語\n早上好'
window.dirty=False
window.close()
print('UI smoke passed: media, wave, edit, undo/redo, bilingual export')
