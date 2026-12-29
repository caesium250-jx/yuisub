"""Build an offline Windows portable GUI application without third-party packagers."""
import os
import hashlib
import shutil
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from yuisub import VERSION
from yuisub.fonts import FONT_FILES
BASE=Path(sys.base_prefix)
SITE=ROOT/'.venv'/'Lib'/'site-packages'
DEST=ROOT/'dist'/f'YuiSub-{VERSION}'


def copytree(source,target,ignore=None):
    shutil.copytree(source,target,dirs_exist_ok=True,ignore=ignore)


def icon(path):
    os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
    app=QGuiApplication.instance() or QGuiApplication([])
    renderer=QSvgRenderer(str(ROOT/'assets'/'yuisub.svg'))
    images=[]
    for size in (16,20,24,28,32,40,48,64,96,128,256):
        canvas=QImage(size*4,size*4,QImage.Format_ARGB32_Premultiplied)
        canvas.fill(Qt.transparent)
        painter=QPainter(canvas)
        painter.setRenderHint(QPainter.Antialiasing)
        renderer.render(painter)
        painter.end()
        canvas=canvas.scaled(size,size,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
        buffer=QBuffer();buffer.open(QIODevice.WriteOnly)
        canvas.save(buffer,'PNG')
        images.append((size,bytes(buffer.data())))
    head=struct.pack('<HHH',0,1,len(images))
    offset=6+16*len(images)
    entries=[]
    for size,data in images:
        entries.append(struct.pack('<BBBBHHII',size if size<256 else 0,size if size<256 else 0,0,0,1,32,len(data),offset))
        offset+=len(data)
    path.write_bytes(head+b''.join(entries)+b''.join(data for _,data in images))


def launcher_resources():
    numbers=VERSION.split('.')
    numeric=','.join(numbers+['0']*(4-len(numbers)))
    return f'''1 ICON "YuiSub.ico"
1 VERSIONINFO
FILEVERSION {numeric}
PRODUCTVERSION {numeric}
FILEOS 0x40004
FILETYPE 1
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904b0"
    BEGIN
      VALUE "FileDescription", "YuiSub"
      VALUE "FileVersion", "{VERSION}"
      VALUE "OriginalFilename", "YuiSub.exe"
      VALUE "ProductName", "YuiSub"
      VALUE "ProductVersion", "{VERSION}"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
'''


def main():
    if DEST.resolve().parent != (ROOT/'dist').resolve() or DEST.is_symlink():
        raise SystemExit('Refusing to replace a directory outside this project dist folder')
    check_runtime()
    if DEST.exists():shutil.rmtree(DEST)
    build(DEST)


def check_runtime():
    for path in (*FONT_FILES, ROOT/'assets'/'NotoSansCJK-OFL.txt', ROOT/'assets'/'NotoSerif-OFL.txt'):
        if not path.is_file() or not path.stat().st_size:raise SystemExit(f'Missing font asset: {path}')
    if sys.version_info[:2]!=(3,12) or struct.calcsize('P')!=8:
        raise SystemExit('Use 64-bit Python 3.12 to build YuiSub')
    if not SITE.is_dir():raise SystemExit('Missing project .venv')


def build(dest):
    check_runtime()
    dest.mkdir(parents=True,exist_ok=False)
    for filename in ('python.exe','pythonw.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
        shutil.copy2(BASE/filename,dest/filename)
    copytree(BASE/'DLLs',dest/'DLLs',lambda directory,names:{name for name in names if name=='__pycache__'})
    excluded={'site-packages','test','__pycache__','ensurepip','idlelib','tkinter','turtledemo','venv','lib2to3'}
    def skip(directory,names):
        if Path(directory)==BASE/'Lib':return {name for name in names if name in excluded or name.endswith('.pyc')}
        return {name for name in names if name=='__pycache__' or name.endswith('.pyc')}
    copytree(BASE/'Lib',dest/'Lib',skip)
    def skip_site(directory,names):
        return {name for name in names if name in {'pip','pip-25.0.1.dist-info','__pycache__'} or name.endswith('.pyc')}
    copytree(SITE,dest/'Lib'/'site-packages',skip_site)
    copytree(ROOT/'yuisub',dest/'app'/'yuisub',lambda directory,names:{name for name in names if name=='__pycache__' or name.endswith('.pyc')})
    copytree(ROOT/'assets',dest/'app'/'assets')
    shutil.copy2(ROOT/'run.py',dest/'app'/'run.py')
    notes=(ROOT/'CHANGELOG.md').read_text(encoding='utf-8-sig')
    if not notes.startswith(f'## YuiSub {VERSION}\n'):
        raise ValueError('Update CHANGELOG.md for this version before packaging')
    shutil.copy2(ROOT/'CHANGELOG.md',dest/'app'/'CHANGELOG.md')
    shutil.copy2(ROOT/'HELP.md',dest/'app'/'HELP.md')
    plain='\n'.join(line.lstrip('# ').replace('**','') for line in notes.splitlines())
    (dest/'更新日志.txt').write_text(plain+'\n',encoding='utf-8-sig')
    shutil.copy2(ROOT/'tools'/'diagnose.cmd',dest/'启动诊断.cmd')
    shutil.copy2(ROOT/'LICENSE',dest/'LICENSE-YuiSub.txt')
    shutil.copy2(ROOT/'THIRD_PARTY.md',dest/'THIRD_PARTY.md')
    (dest/'python312._pth').write_text('Lib\nDLLs\nLib/site-packages\napp\nimport site\n',encoding='ascii')
    icon(dest/'YuiSub.ico')
    (dest/'launcher.rc').write_text(launcher_resources(),encoding='ascii')
    subprocess.run(['windres','launcher.rc','-O','coff','-o','launcher.res'],cwd=dest,check=True)
    subprocess.run(['gcc','-mwindows','-municode','-static-libgcc','-finput-charset=UTF-8',str(ROOT/'tools'/'launcher.c'),'launcher.res','-o','YuiSub.exe'],cwd=dest,check=True)
    (dest/'launcher.rc').unlink();(dest/'launcher.res').unlink()
    (dest/'README.txt').write_text(
        f'YuiSub {VERSION}  |  Windows x64 免安装版\n\n'
        '请先将 ZIP 全部解压到本地目录，例如 D:\\YuiSub。双击 YuiSub.exe 即可启动。\n'
        '不需要单独安装 Python 或 FFmpeg，不需要联网。请保留整个文件夹，勿单独移动 EXE。\n'
        '启动异常时请解压到新的短路径目录重试，仍有问题请双击“启动诊断.cmd”查看错误。\n\n'
        '启动后直接进入编辑器。已有工程请选择“文件 → 打开工程”或“文件 → 最近项目”。\n'
        '从“帮助 → 使用指南与快捷键”查看离线说明，按 Ctrl+F 搜索。\n'
        '导入文件时按类型记住上次目录。按集存放时，字幕可跟随视频目录，译文可跟随原字幕目录。\n'
        '可通过“文件 → 保存工程”保留双语文本、时间轴及校对标注。\n'
        '“编辑 → 字幕样式”设置外观，“帮助 → 字幕标记语法”查看示例。\n'
        '视频下方可切换字幕预览、无预览、输出预览。双击字幕行可跳转到该句查看效果。\n'
        '输出预览中拖动字幕可调整位置。右键视频设置画幅，横竖屏转换可补黑边或居中裁切。\n'
        '选中字幕后按 Ctrl+Shift+P 调整位置，可单独移动一句或设置全局位置。\n'
        '点击列表下方的“批量选择”按范围或校对状态选中字幕，一键统一状态或位置。\n'
        '选中多句后按 Ctrl+Shift+M 可预览并批量应用或移除 Markdown 格式，Ctrl+Z 整批撤销。\n'
        '中日文常规体与粗体直接从 app\\assets\\fonts 加载，无需单独安装。\n'
        '“文件 → 烧录字幕到视频”可选择分辨率、帧率、码率，预览后输出新 MP4。\n'
        '最近项目只保存在本机，清空记录不会删除工程。\n'
        '若有未保存的快照，可在开始编辑前选择“文件 → 最近项目 → 恢复上次未保存的编辑”。\n'
        '可在“帮助 → 更新日志”查看版本变化，也可直接打开“更新日志.txt”。\n'
        '查看开发者信息及链接，请打开“帮助 → 关于 YuiSub 与作者”。\n',encoding='utf-8-sig')
    archive=dest.parent/f'{dest.name}.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as bundle:
        for file in dest.rglob('*'):
            if file.is_file():bundle.write(file,file.relative_to(dest.parent))
    print('Built',dest)
    print('Size MB',round(sum(p.stat().st_size for p in dest.rglob('*') if p.is_file())/1048576,1))
    print('Archive',archive.name,round(archive.stat().st_size/1048576,1),'MB')
    with archive.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n',encoding='ascii')
    print('Archive SHA256',digest)


if __name__=='__main__':main()
