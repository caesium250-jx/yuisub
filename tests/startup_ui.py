"""Verify the actual startup choices with isolated project history and link dispatch."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

import yuisub.app as editor
from yuisub.model import Cue
from yuisub.storage import project
from yuisub.welcome import AuthorDialog, ChangelogDialog, StartDialog, recent_projects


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
    with patch('yuisub.welcome.QFileDialog.getOpenFileName',return_value=(str(path),'')):
        QTimer.singleShot(0,lambda:click(app.activeModalWidget(),'打开项目'))
        assert w.start() and w.isVisible()
    poll=QTimer()
    poll.timeout.connect(lambda:app.quit() if w.rows else None)
    poll.start(20)
    QTimer.singleShot(4000,app.quit)
    app.exec()
    poll.stop()
    assert w.rows==state['rows']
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
    picker=StartDialog(settings,root/'missing')
    picker.show()
    app.processEvents()
    QTimer.singleShot(0,check_log)
    click(picker,'更新日志')
    assert picker.isVisible() and len(logs)==2 and logs[0]==logs[1]
    assert logs[0].startswith(f'YuiSub {editor.VERSION}') and '启动诊断.cmd' in logs[0]
    with patch('yuisub.welcome.QDesktopServices') as desktop:
        about=AuthorDialog(picker)
        about.show()
        click(about,'哔哩哔哩')
        click(about,'个人主页')
        assert [c.args[0].toString() for c in desktop.openUrl.call_args_list]==[
            'https://space.bilibili.com/12606474','https://caesium250-jx.github.io/homepage/']
        about.close()
    QTest.mouseClick(picker.findChild(QPushButton,'project'),Qt.LeftButton)
    assert picker.project_path==str(path)
    picker=StartDialog(settings,path)
    picker.show()
    click(picker,'清空记录')
    assert path.is_file() and not recent_projects(settings)
    click(picker,'恢复上次')
    assert picker.restore and picker.result()==StartDialog.Accepted
    picker=StartDialog(settings,root/'missing')
    picker.show()
    click(picker,'进入编辑器')
    assert not picker.project_path and picker.result()==StartDialog.Accepted
print('Startup, project history, recovery and author links passed')
