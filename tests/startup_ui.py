"""Verify the direct startup with isolated project history and link dispatch."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QPushButton

import yuisub.app as editor
from yuisub.model import Cue
from yuisub.storage import project
from yuisub.welcome import AuthorDialog, ChangelogDialog, recent_projects


def click(dialog,prefix):
    control=next(b for b in dialog.findChildren(QPushButton) if b.text().startswith(prefix))
    QTest.mouseClick(control,Qt.LeftButton)


app=QApplication([])
logs=[]
def check_log():
    dialog=app.activeModalWidget()
    if isinstance(dialog,ChangelogDialog):
        logs.append(dialog.text.toPlainText())
    if dialog:dialog.reject()

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    os.environ['LOCALAPPDATA']=tmp
    editor.QSettings=lambda *_: QSettings(str(root/'startup.ini'),QSettings.IniFormat)
    path=root/'项目一.yuisub'
    state=dict(rows=(Cue(50,450,'原稿','译文'),),info={'ext':'.srt'},media='',selected=0)
    project(path,state)
    w=editor.Window()
    assert not w.isVisible()
    def start_editor(window):
        with patch.object(QDialog,'exec',side_effect=AssertionError('unexpected startup dialog')):
            assert window.start() and window.isVisible()
            app.processEvents()
            assert app.activeModalWidget() is None and not window.rows

    def wait_for_rows(window):
        for _ in range(200):
            if window.rows:
                break
            QTest.qWait(20)
        assert window.rows==state['rows']

    start_editor(w)
    with patch('yuisub.app.QFileDialog.getOpenFileName',return_value=(str(path),'')):
        w.choose_project()
    wait_for_rows(w)
    help_menu=next(a.menu() for a in w.menuBar().actions() if a.text()=='帮助')
    action=next(a for a in help_menu.actions() if a.text().startswith('更新日志'))
    QTimer.singleShot(0,check_log)
    action.trigger()
    assert w.save_project()
    w.settings.sync()
    w.close()
    del w
    settings=editor.QSettings()
    assert recent_projects(settings)==[str(path)]
    assert len(logs)==1 and logs[0].startswith(f'YuiSub {editor.VERSION}')
    assert '启动后直接进入编辑器' in logs[0]
    w=editor.Window()
    start_editor(w)
    w.recent_menu.aboutToShow.emit()
    w.recent_menu.actions()[0].trigger()
    wait_for_rows(w)
    assert not w.dirty and w.project_path==str(path)
    w.recent_menu.actions()[-1].trigger()
    assert path.is_file() and not recent_projects(w.settings)
    with patch('yuisub.welcome.QDesktopServices') as desktop:
        about=AuthorDialog(w)
        about.show()
        app.processEvents()
        links=about.findChildren(QPushButton,'authorLink')
        assert [b.text() for b in links]==['哔哩哔哩 ↗','个人主页 ↗']
        for b in links:
            assert b.focusPolicy()==Qt.NoFocus and not b.autoDefault() and not b.isDefault()
            assert b.shortcut().isEmpty()
        for key in (Qt.Key_Tab,Qt.Key_Backtab,Qt.Key_Right,Qt.Key_Left):
            QTest.keyClick(about.focusWidget(),key)
            assert about.focusWidget() not in links
        click(about,'哔哩哔哩')
        click(about,'个人主页')
        assert about.focusWidget() not in links
        assert [c.args[0].toString() for c in desktop.openUrl.call_args_list]==[
            'https://space.bilibili.com/12606474','https://caesium250-jx.github.io/homepage/']
        about.close()
    w.close()
    w=editor.Window()
    project(w.recovery,state)
    start_editor(w)
    assert '恢复' in w.statusBar().currentMessage()
    w.recent_menu.aboutToShow.emit()
    restore=w.recent_menu.actions()[0]
    assert restore.text()=='恢复上次未保存的编辑'
    restore.trigger()
    wait_for_rows(w)
    assert w.dirty
    w.recent_menu.aboutToShow.emit()
    assert not any('恢复' in a.text() for a in w.recent_menu.actions())
    w.dirty=False
    w.close()
print('Startup, project history, recovery and author links passed')
