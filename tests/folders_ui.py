"""Check picker navigation with real files and an isolated settings profile."""
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings,QThreadPool,QTimer
from PySide6.QtWidgets import QApplication,QFileDialog,QMessageBox
from PySide6.QtTest import QTest

import yuisub.app as ed
from yuisub.folders import import_folder
from yuisub.storage import project
from yuisub.welcome import StartDialog

app=QApplication([])


def wait(predicate):
    limit=time.monotonic()+6
    while not predicate():
        QTest.qWait(20)
        assert time.monotonic()<limit,'timeout waiting for import'


def check_picker(open_picker,expected):
    # Inspect the actual dialog directory rather than just the requested argument.
    seen=[]
    def inspect():
        dialog=app.activeModalWidget()
        if isinstance(dialog,QFileDialog):seen.append(Path(dialog.directory().absolutePath()))
        if dialog:dialog.reject()
    QTimer.singleShot(55,inspect)
    open_picker()
    assert seen==[expected],(open_picker,seen,expected)


def choose(path):
    return patch.object(QFileDialog,'getOpenFileName',return_value=(str(path),''))


with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(root/'test.ini'),QSettings.IniFormat)
    a,b,subs,drafts,projects,styles=[root/s for s in ('第 40 集','第 41 集','字幕','AI 译文','项目','样式')]
    for folder in (a,b,subs,drafts,projects,styles):folder.mkdir()
    for folder in (a,b,subs):
        (folder/'日文.srt').write_text('1\n00:00:01,000 --> 00:00:02,000\nこんにちは\n',encoding='utf8')
        (folder/'中文.txt').write_text('你好',encoding='utf8')
    draft=drafts/'中文.txt'
    draft.write_text('您好',encoding='utf8')
    initial=Path.home()
    w=ed.Window()
    w.show()
    assert w.windowTitle()=='YuiSub '+ed.VERSION
    check_picker(w.choose_media,initial)
    w.media_path=str(a/'正片.mp4')
    check_picker(w.choose_subtitle,a)
    w.open_subtitle(str(a/'日文.srt'))
    wait(lambda:len(w.rows)==1)
    check_picker(w.import_translation,a)
    with choose(a/'中文.txt'),patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
        w.import_translation()
        wait(lambda:w.rows[0].dst=='你好')
    w.dirty=False
    w.media_path=str(b/'正片.mp4')
    check_picker(w.choose_subtitle,b)
    check_picker(w.choose_encoded_subtitle,b)
    with choose(b/'日文.srt'):w.choose_subtitle()
    wait(lambda:Path(w.source)==b/'日文.srt')
    check_picker(w.import_translation,b)
    with choose(draft),patch.object(QMessageBox,'question',return_value=QMessageBox.No) as question:
        w.import_translation()
        wait(lambda:question.called)
    check_picker(w.import_translation,b)
    with choose(draft),patch.object(QMessageBox,'question',return_value=QMessageBox.Yes):
        w.import_translation()
        wait(lambda:w.rows[0].dst=='您好')
    w.dirty=False
    with choose(subs/'日文.srt'),patch.object(ed.QInputDialog,'getItem',return_value=('UTF-8',True)):
        w.choose_encoded_subtitle()
    wait(lambda:Path(w.source)==subs/'日文.srt')
    check_picker(w.choose_subtitle,subs)
    check_picker(w.import_translation,drafts)
    with patch.object(w,'_error') as error,patch('yuisub.jobs.traceback.print_exc'):
        w.open_subtitle(str(a/'missing.srt'))
        wait(lambda:error.called)
    check_picker(w.choose_subtitle,subs)
    w.project_path=str(projects/'进度.yuisub')
    assert w.save_project()
    check_picker(w.choose_project,projects)
    style=ed.StyleDialog(w,[w.rows[0]])
    check_picker(style.load_file,projects)
    with choose(styles/'预设.json'),patch.object(QFileDialog,'getSaveFileName',return_value=(str(styles/'预设.json'),'')):
        style.save_file()
        style.load_file()
    check_picker(style.load_file,styles)
    style.close()
    w.settings.sync()
    w.close()
    w=ed.Window()
    w.show()
    picker=StartDialog(w.settings,w.recovery)
    check_picker(picker.choose,projects)
    check_picker(w.choose_project,projects)
    check_picker(w.choose_subtitle,subs)
    assert Path(import_folder(w.settings,'translation'))==drafts
    assert Path(import_folder(w.settings,'style'))==styles
    w.open_subtitle(str(projects/'进度.yuisub'))
    wait(lambda:bool(w.rows))
    check_picker(w.import_translation,drafts)
    draft.rename(root/'移走的译文.txt')
    drafts.rmdir()
    check_picker(w.import_translation,subs)
    project(w.recovery,w._project_state())
    w.open_subtitle(str(w.recovery),recover=True)
    wait(lambda:w.dirty)
    check_picker(w.choose_project,projects)
    check_picker(w.choose_subtitle,subs)
    w.dirty=False
    w.close()
    QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
print('PASS: real file picker, episode switching, independent folders, cancel, failure, restart, recovery and missing paths')
