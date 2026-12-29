"""Check the editor's actual help menu, keyboard search and literal markup examples."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QSettings, Qt, QTimer, QThreadPool
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

import yuisub.app as ed
from yuisub.fonts import SC,register_fonts
from yuisub.styling import plain

app=QApplication([])
register_fonts()
app.setFont(QFont(SC,10))


def reader(trigger,kind,term):
    errors=[]
    seen=[]
    def inspect():
        d=app.activeModalWidget()
        try:
            assert isinstance(d,kind),type(d)
            assert ed.VERSION in d.windowTitle()
            QTest.qWait(40)
            seen.append(d.text.toPlainText())
            if os.getenv('YUISUB_SHOT'):d.grab().save('.lab/'+kind.__name__+'.png')
            assert d.text.horizontalScrollBar().maximum()==0
            d.text.setFocus()
            QTest.keyClick(d.text,Qt.Key_F,Qt.ControlModifier)
            assert d.search.hasFocus()
            d.search.setText(term)
            assert d.text.textCursor().selectedText()==term and len(d.matches)>1
            QTest.keyClick(d.search,Qt.Key_Return)
            assert d.index==1 and d.isVisible()
            d.previous.click()
            assert d.index==0
            d.previous.click()
            assert d.index==len(d.matches)-1
            d.next.click()
            assert d.index==0
            d.search.setText('不存在的关键字123')
            assert d.count.text()=='未找到' and not d.next.isEnabled()
            d.search.clear()
            assert not d.count.text()
            d.resize(480,360)
            QTest.qWait(25)
            assert d.text.horizontalScrollBar().maximum()==0
        except BaseException as exc:errors.append(exc)
        finally:
            if d:d.reject()
    QTimer.singleShot(50,inspect)
    trigger()
    if errors:raise errors[0]
    return seen[0]


with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(Path(tmp)/'help.ini'),QSettings.IniFormat)
    w=ed.Window()
    w.show()
    app.processEvents()
    menu=next(a.menu() for a in w.menuBar().actions() if a.text()=='帮助')
    actions={a.text().rstrip('…'):a.trigger for a in menu.actions()}
    guide=reader(actions['使用指南与快捷键'],ed.GuideDialog,'字幕')
    assert all(word in guide for word in ('Ctrl+Alt+S','Ctrl+Shift+M','Ctrl+Shift+E','启动诊断.cmd'))
    shortcuts={a.shortcut().toString() for a in w.actions()}
    for key in ('Ctrl+O','Ctrl+Shift+O','Ctrl+I','Ctrl+Alt+S','Ctrl+E','Ctrl+Shift+E','Ctrl+Shift+M',
                'Ctrl+Shift+T','Ctrl+Shift+P','F1','F2','F3','Shift+F3','Ctrl+F3','Ctrl+Space','Ctrl+R'):
        assert key in shortcuts and key in guide,key
    notes=reader(actions['更新日志'],ed.ChangelogDialog,'字幕')
    assert notes.startswith('YuiSub '+ed.VERSION) and notes.count('YuiSub '+ed.VERSION)==1
    assert all(word in notes for word in ('导入文件','批量应用 Markdown','烧录与导出','启动诊断.cmd'))
    syntax=reader(actions['字幕标记语法'],ed.SyntaxDialog,'标记')
    for example,expected in [('**加粗**','加粗'),('[color=#FFD54F]重点[/color]','重点'),
                             ('第一行[br]第二行','第一行\n第二行'),(r'\*文字\*','*文字*')]:
        assert example in syntax and plain(example)==expected,(example,syntax)
    style=ed.StyleDialog(w,[])
    style.show()
    btn=next(b for b in style.findChildren(QPushButton) if b.text()=='语法说明')
    assert reader(btn.click,ed.SyntaxDialog,'标记')==syntax
    style.reject()
    def author():
        d=app.activeModalWidget()
        try:
            for btn in d.findChildren(QPushButton):
                if '↗' in btn.text():btn.click()
        finally:d.reject()
    with patch('yuisub.welcome.QDesktopServices.openUrl',return_value=True) as open_url:
        QTimer.singleShot(50,author)
        actions['关于 YuiSub 与作者']()
        assert [c.args[0].toString() for c in open_url.call_args_list]==[
            'https://space.bilibili.com/12606474','https://caesium250-jx.github.io/homepage/']
    w.close()
    QThreadPool.globalInstance().waitForDone(5000)
    app.processEvents()
print('PASS: offline guide, shortcuts, search, changelog, syntax, author links and style help')
