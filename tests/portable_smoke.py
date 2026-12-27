"""Run with the current portable package's python.exe and real media."""
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtMultimedia import QMediaPlayer
from PySide6.QtWidgets import QApplication

from yuisub.app import Window
from yuisub.storage import parse
from yuisub.translation import load as load_translation, plan as plan_translation

video=Path(sys.argv[1])
subtitle=Path(sys.argv[2])
output=Path(sys.argv[3])
translation=Path(sys.argv[4]) if len(sys.argv)>4 else None
app=QApplication([])
window=Window();window.show()
window.open_media(str(video))
window.open_subtitle(str(subtitle))
timer=QTimer()
def ready():
    if window.timeline.wave is not None and len(window.rows)>1000:app.quit()
timer.timeout.connect(ready);timer.start(100)
QTimer.singleShot(20000,app.quit)
app.exec();timer.stop()
assert window.timeline.wave is not None
assert window.player.duration()>3500000
assert len(window.rows)>1000
original_times=[(r.start,r.end) for r in window.rows]
if translation:
    texts,draft,_=load_translation(translation)
    matched,mismatches=plan_translation(window.rows,texts,draft,'order')
    assert len(matched)==len(window.rows) and mismatches==0
    window._apply_translation(matched)
    assert all(r.dst==texts[i] for i,r in enumerate(window.rows))
window.select(100)
window.seek(window.rows[100].start+50)
assert window.rows[100].src in window.subtitle_preview.text()
if translation:assert window.rows[100].dst in window.subtitle_preview.text()
window.play_cue()
assert window.player.playbackState()==QMediaPlayer.PlayingState
window.player.pause()
window.seek(1800000)
assert window._export(str(output),2 if translation else 0,'UTF-8',clean=False)
rows,_,_=parse(output.read_bytes(),'.srt')
assert len(rows)==len(window.rows)
assert [(r.start,r.end) for r in rows]==original_times
window.dirty=False;window.close()
output.unlink()
print('portable GUI, real media, real SRT, seek/play, wave and roundtrip: PASS')
