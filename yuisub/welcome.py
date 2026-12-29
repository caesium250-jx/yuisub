"""Project picker and author information shared by startup and the editor."""
import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QIcon, QKeySequence,
                           QShortcut, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QMessageBox, QPushButton, QScrollArea, QTextBrowser, QVBoxLayout, QWidget)

from . import VERSION
from .fonts import SC, register_fonts
from .folders import import_folder, recent_projects


APP_ROOT=Path(__file__).resolve().parent.parent
ICON=APP_ROOT/'assets'/'yuisub.svg'
AUTHOR='憨憨使徒'
HOMEPAGE='https://caesium250-jx.github.io/homepage/'
BILIBILI='https://space.bilibili.com/12606474'


def remember_project(settings,path):
    path=os.path.abspath(path)
    others=[p for p in recent_projects(settings) if os.path.normcase(p)!=os.path.normcase(path)]
    settings.setValue('recent_projects',[path,*others[:9]])


STYLE="""
QDialog, QWidget { background:#16191d; color:#e5ebef; }
QLabel { background:transparent; }
QFrame#rail { background:#1d242b; border-right:1px solid #323c43; }
QLabel#brand { font-size:30px; font-weight:700; color:#f1fafc; }
QLabel#heading { font-size:17px; font-weight:600; }
QLabel#muted { color:#9cabb4; }
QLabel#copy { color:#c6d3db; }
QPushButton { background:#2a343c; border:1px solid #3e4d57; border-radius:7px;
              color:#e1ecf1; padding:9px 16px; }
QPushButton:hover { background:#344752; border-color:#628597; }
QPushButton:focus { border-color:#85cfde; }
QPushButton#authorLink { outline:none; border-color:#3e4d57; }
QPushButton:pressed { background:#25343d; }
QPushButton#primary { background:#89d8e2; color:#10272e; font-weight:600; border-color:#89d8e2; }
QPushButton#primary:hover { background:#aeedf1; }
QPushButton#primary:pressed { background:#6ac4d1; }
QPushButton#link { background:transparent; border:0; color:#8fcfdf; padding:5px 1px; }
QPushButton#link:hover, QPushButton#link:focus { color:#daffff; text-decoration:underline; }
QPushButton#project { background:#1e2429; border:1px solid #2c353b; text-align:left; padding:0; }
QPushButton#project:hover, QPushButton#project:focus { background:#283840; border-color:#588191; }
QPushButton#restore { background:#423526; color:#f4d29f; border-color:#826741; }
QPushButton#restore:hover { background:#59452f; }
QScrollArea { border:none; }
QLineEdit#find { background:#20272d; border:1px solid #3e4d57; border-radius:6px;
                 padding:6px 10px; selection-background-color:#396374; }
QLineEdit#find:focus { border-color:#77b7c3; }
QPushButton#step { padding:6px 11px; }
QPushButton#step:disabled { color:#7d8b92; background:#1d2328; border-color:#303b41; }
QTextBrowser { border:none; color:#dbe4ec; padding-right:8px;
               selection-background-color:#396374; selection-color:#ffffff; }
QScrollBar:vertical { background:#16191d; width:8px; }
QScrollBar::handle:vertical { background:#485961; border-radius:4px; min-height:24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height:0; }
"""


def label(text,kind=''):
    widget=QLabel()
    widget.setTextFormat(Qt.PlainText)
    widget.setText(text)
    widget.setObjectName(kind)
    return widget


def button(text,callback,kind=''):
    widget=QPushButton(text)
    widget.setObjectName(kind)
    widget.setAutoDefault(True)
    widget.setCursor(Qt.PointingHandCursor)
    widget.clicked.connect(callback)
    return widget


class BrandedDialog(QDialog):
    def __init__(self,title,parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowIcon(QIcon(str(ICON)))
        self.setWindowFlag(Qt.WindowContextHelpButtonHint,False)
        register_fonts()
        self.setFont(QFont(SC,10))
        self.setStyleSheet(STYLE)

    def logo(self,size):
        logo=QLabel()
        logo.setPixmap(self.windowIcon().pixmap(QSize(size,size),self.devicePixelRatioF()))
        return logo


class ReaderDialog(BrandedDialog):
    """Searchable offline reference shared by the editor, startup and style windows."""
    def __init__(self,title,contents,parent=None):
        super().__init__(f'YuiSub {VERSION} · {title}',parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(690,560)
        body=QVBoxLayout(self)
        body.setContentsMargins(24,18,20,12)
        body.setSpacing(12)
        header=QHBoxLayout()
        header.addWidget(self.logo(34))
        header.addSpacing(6)
        header.addWidget(label(title,'heading'))
        header.addStretch()
        header.addWidget(label(f'YuiSub  {VERSION}','muted'))
        body.addLayout(header)
        tools=QHBoxLayout()
        self.search=QLineEdit()
        self.search.setObjectName('find')
        self.search.setClearButtonEnabled(True)
        self.search.setPlaceholderText('查找关键词或快捷键    Ctrl+F')
        self.count=label('','muted')
        self.previous=button('上一处',lambda:self.step(-1),'step')
        self.next=button('下一处',lambda:self.step(1),'step')
        tools.addWidget(self.search,1)
        tools.addWidget(self.count)
        tools.addWidget(self.previous)
        tools.addWidget(self.next)
        body.addLayout(tools)
        self.text=QTextBrowser()
        self.text.setOpenLinks(False)
        self.text.setMarkdown(contents)
        heading=QTextCharFormat()
        heading.setForeground(QColor('#93d7df'))
        block=self.text.document().begin()
        while block.isValid():
            if block.blockFormat().headingLevel()==3:
                cursor=QTextCursor(block)
                cursor.movePosition(QTextCursor.EndOfBlock,QTextCursor.KeepAnchor)
                cursor.mergeCharFormat(heading)
            block=block.next()
        body.addWidget(self.text,1)
        footer=QHBoxLayout()
        footer.addWidget(label('回车查找下一处    ·    Ctrl+C 复制选中文本','muted'))
        footer.addStretch()
        footer.addWidget(button('关闭',self.accept,'link'))
        body.addLayout(footer)
        for b in self.findChildren(QPushButton):b.setAutoDefault(False)
        self.search.textChanged.connect(self.find_matches)
        self.search.returnPressed.connect(lambda:self.step(1))
        self.find_key=QShortcut(QKeySequence.Find,self)
        self.find_key.activated.connect(self.focus_search)
        self.find_matches('')
        self.text.setFocus()

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def find_matches(self,value):
        query=value.strip()
        self.matches=[]
        doc=self.text.document()
        offset=0
        while query:
            hit=doc.find(query,offset)
            if hit.isNull():break
            self.matches.append(hit)
            offset=hit.selectionEnd()
        for b in (self.previous,self.next):b.setEnabled(len(self.matches)>1)
        self.index=0
        if self.matches:self.step(0)
        else:
            cursor=self.text.textCursor()
            cursor.clearSelection()
            self.text.setTextCursor(cursor)
            self.count.setText('未找到' if query else '')

    def step(self,delta):
        if not self.matches:return
        self.index=(self.index+delta)%len(self.matches)
        self.text.setTextCursor(self.matches[self.index])
        self.text.ensureCursorVisible()
        self.count.setText(f'{self.index+1} / {len(self.matches)}')


def read_help(name,title):
    paths=[APP_ROOT/name]
    if name=='CHANGELOG.md' and APP_ROOT.name=='app':
        paths.append(APP_ROOT.parent/'更新日志.txt')
    for path in paths:
        try:
            contents=path.read_text(encoding='utf-8-sig')
            if contents.strip():return contents
        except (OSError,UnicodeError):
            continue
    return f'无法读取{title}。请重新完整解压免安装包，确认 app 文件夹里有 {name}。'


class ChangelogDialog(ReaderDialog):
    def __init__(self,parent=None):
        super().__init__('更新日志',read_help('CHANGELOG.md','更新日志'),parent)


class GuideDialog(ReaderDialog):
    def __init__(self,parent=None):
        super().__init__('使用指南与快捷键',read_help('HELP.md','使用指南'),parent)


class AuthorDialog(BrandedDialog):
    def __init__(self,parent=None):
        super().__init__('关于 YuiSub 与作者',parent)
        self.setMinimumWidth(490)
        body=QVBoxLayout(self)
        body.setContentsMargins(30,28,30,26)
        body.setSpacing(16)
        header=QHBoxLayout()
        header.addWidget(self.logo(66))
        header.addSpacing(10)
        titles=QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(label('YuiSub','brand'))
        titles.addWidget(label(f'版本 {VERSION}','muted'))
        header.addLayout(titles)
        header.addStretch()
        body.addLayout(header)
        intro=label('YuiSub 是一款桌面字幕编辑器，专为日语节目的听译、双语校对和时间轴制作而设计。你可以对照视频逐句试听，在波形上调整时间，标记有疑问的句子，留到下一轮复查。','copy')
        intro.setWordWrap(True)
        body.addWidget(intro)
        body.addSpacing(4)
        body.addWidget(label(f'开发者    {AUTHOR}','heading'))
        links=QHBoxLayout()
        for name,url in [('哔哩哔哩 ↗',BILIBILI),('个人主页 ↗',HOMEPAGE)]:
            link=button(name,lambda checked=False,url=url:self.open_link(url),'authorLink')
            link.setAutoDefault(False)
            link.setFocusPolicy(Qt.NoFocus)
            link.setToolTip(url)
            links.addWidget(link)
        links.addStretch()
        body.addLayout(links)
        close=button('关闭',self.accept,'link')
        body.addWidget(close,0,Qt.AlignRight)
        close.setFocus()

    def open_link(self,url):
        if not QDesktopServices.openUrl(QUrl(url)):
            QMessageBox.information(self,'无法启动浏览器','请在浏览器中打开以下地址：\n'+url)


class StartDialog(BrandedDialog):
    def __init__(self,settings,recovery):
        super().__init__(f'YuiSub {VERSION}')
        self.settings=settings
        self.project_path=''
        self.restore=False
        self.resize(714,412)
        self.setMinimumSize(640,390)
        layout=QHBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        layout.setSpacing(0)
        rail=QFrame()
        rail.setObjectName('rail')
        rail.setMinimumWidth(230)
        actions=QVBoxLayout(rail)
        actions.setContentsMargins(26,30,26,23)
        actions.setSpacing(10)
        actions.addWidget(self.logo(68))
        actions.addWidget(label('YuiSub','brand'))
        actions.addWidget(label(f'版本 {VERSION}','muted'))
        actions.addSpacing(15)
        self.browse=button('打开项目…',self.choose,'primary')
        self.browse.setDefault(True)
        actions.addWidget(self.browse)
        actions.addWidget(button('进入编辑器',self.accept))
        actions.addStretch()
        links=QHBoxLayout()
        links.addWidget(button('更新日志',lambda:ChangelogDialog(self).exec(),'link'))
        links.addStretch()
        links.addWidget(button('关于作者  ↗',lambda:AuthorDialog(self).exec(),'link'))
        actions.addLayout(links)
        layout.addWidget(rail)
        recent=QVBoxLayout()
        recent.setContentsMargins(24,28,24,24)
        recent.setSpacing(14)
        header=QHBoxLayout()
        header.addWidget(label('最近项目','heading'))
        header.addStretch()
        self.clear=button('清空记录',self.clear_recent,'link')
        self.clear.setToolTip('只清空最近项目列表，保留磁盘上的工程文件')
        header.addWidget(self.clear)
        recent.addLayout(header)
        if recovery.is_file():
            recent.addWidget(button('恢复上次未保存的编辑',self.recover,'restore'))
        self.scroll=QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        recent.addWidget(self.scroll,1)
        layout.addLayout(recent,1)
        self.refresh()

    def refresh(self):
        paths=recent_projects(self.settings)
        self.clear.setVisible(bool(paths))
        area=QWidget()
        rows=QVBoxLayout(area)
        rows.setContentsMargins(0,0,6,0)
        rows.setSpacing(7)
        if not paths:
            rows.addStretch()
            rows.addWidget(label('还没有最近项目','heading'),0,Qt.AlignCenter)
            rows.addWidget(label('打开或保存 .yuisub 工程后，会在这里显示。','muted'),0,Qt.AlignCenter)
        for path in paths:
            row=button('',lambda checked=False,path=path:self.open_path(path),'project')
            row.setAccessibleName(path)
            row.setToolTip(path)
            lines=QVBoxLayout(row)
            lines.setContentsMargins(14,9,14,9)
            lines.setSpacing(2)
            for text,kind in [(Path(path).name,''),(str(Path(path).parent),'muted')]:
                line=label(text,kind)
                line.setAttribute(Qt.WA_TransparentForMouseEvents)
                line.setMinimumWidth(0)
                line.setText(line.fontMetrics().elidedText(text,Qt.ElideMiddle,320))
                lines.addWidget(line)
            row.setMinimumHeight(lines.sizeHint().height()+2)
            rows.addWidget(row)
        rows.addStretch()
        self.scroll.setWidget(area)

    def clear_recent(self):
        self.settings.remove('recent_projects')
        self.refresh()

    def choose(self):
        path,_=QFileDialog.getOpenFileName(self,'打开项目',import_folder(self.settings,'project'),'YuiSub 工程 (*.yuisub)')
        if path:self.open_path(path)

    def open_path(self,path):
        if not Path(path).is_file():
            QMessageBox.information(self,'找不到工程','工程可能已移动，请用“打开项目”重新选择文件。')
            return
        self.project_path=path
        self.accept()

    def recover(self):
        self.restore=True
        self.accept()
