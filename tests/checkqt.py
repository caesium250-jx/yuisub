from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import *
from PySide6.QtTest import QTest
from pathlib import Path
app=QApplication([])
p=QMediaPlayer();s=QVideoSink();p.setVideoSink(s);a=QAudioOutput();p.setAudioOutput(a)
for path in Path('.lab').glob('*/*'):
    p.setSource(QUrl.fromLocalFile(str(path.resolve())));QTest.qWait(300)
    print(path,p.duration(),p.mediaStatus(),p.pitchCompensation())
    p.play();QTest.qWait(400);p.pause()
    for t in [0,33,67,1000,5000,1020]:
        p.setPosition(t);QTest.qWait(120)
        print(t,p.position(),s.videoFrame().startTime())
    p.stop()

