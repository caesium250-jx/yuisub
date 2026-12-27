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
    if not SITE.is_dir():raise SystemExit('Missing project .venv')
    if DEST.resolve().parent != (ROOT/'dist').resolve():
        raise SystemExit('Refusing to replace a directory outside this project dist folder')
    if DEST.exists():shutil.rmtree(DEST)
    DEST.mkdir(parents=True)
    for filename in ('python.exe','pythonw.exe','python3.dll','python312.dll','vcruntime140.dll','vcruntime140_1.dll','LICENSE.txt'):
        shutil.copy2(BASE/filename,DEST/filename)
    copytree(BASE/'DLLs',DEST/'DLLs',lambda directory,names:{name for name in names if name=='__pycache__'})
    excluded={'site-packages','test','__pycache__','ensurepip','idlelib','tkinter','turtledemo','venv','lib2to3'}
    def skip(directory,names):
        if Path(directory)==BASE/'Lib':return {name for name in names if name in excluded or name.endswith('.pyc')}
        return {name for name in names if name=='__pycache__' or name.endswith('.pyc')}
    copytree(BASE/'Lib',DEST/'Lib',skip)
    def skip_site(directory,names):
        return {name for name in names if name in {'pip','pip-25.0.1.dist-info','__pycache__'} or name.endswith('.pyc')}
    copytree(SITE,DEST/'Lib'/'site-packages',skip_site)
    copytree(ROOT/'yuisub',DEST/'app'/'yuisub',lambda directory,names:{name for name in names if name=='__pycache__' or name.endswith('.pyc')})
    copytree(ROOT/'assets',DEST/'app'/'assets')
    shutil.copy2(ROOT/'run.py',DEST/'app'/'run.py')
    shutil.copy2(ROOT/'LICENSE',DEST/'LICENSE-YuiSub.txt')
    shutil.copy2(ROOT/'THIRD_PARTY.md',DEST/'THIRD_PARTY.md')
    (DEST/'python312._pth').write_text('Lib\nDLLs\nLib/site-packages\napp\nimport site\n',encoding='ascii')
    icon(DEST/'YuiSub.ico')
    (DEST/'launcher.rc').write_text(launcher_resources(),encoding='ascii')
    subprocess.run(['windres','launcher.rc','-O','coff','-o','launcher.res'],cwd=DEST,check=True)
    subprocess.run(['gcc','-mwindows','-municode','-static-libgcc',str(ROOT/'tools'/'launcher.c'),'launcher.res','-o','YuiSub.exe'],cwd=DEST,check=True)
    (DEST/'launcher.rc').unlink();(DEST/'launcher.res').unlink()
    (DEST/'README.txt').write_text(
        f'YuiSub {VERSION}\n\n请完整解压后双击 YuiSub.exe，移动时请保留整个文件夹。\n'
        '已有工程请选择“打开项目”，第一次制作字幕可选择“进入编辑器”。\n'
        '可通过“文件 → 保存工程”保留双语文本、时间轴及校对标注。\n'
        '最近项目只保存在本机，清空记录不会删除工程。\n'
        '查看开发者信息及链接，请打开“帮助 → 关于 YuiSub 与作者”。\n',encoding='utf-8-sig')
    archive=ROOT/'dist'/f'YuiSub-{VERSION}-portable.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as bundle:
        for file in DEST.rglob('*'):
            if file.is_file():bundle.write(file,file.relative_to(DEST.parent))
    print('Built',DEST)
    print('Size MB',round(sum(p.stat().st_size for p in DEST.rglob('*') if p.is_file())/1048576,1))
    print('Archive',archive.name,round(archive.stat().st_size/1048576,1),'MB')
    with archive.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
    archive.with_suffix('.zip.sha256').write_text(f'{digest}  {archive.name}\n',encoding='ascii')
    print('Archive SHA256',digest)


if __name__=='__main__':main()
