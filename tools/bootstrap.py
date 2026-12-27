"""Run with the installed Python 3.12 when building offline."""
from pathlib import Path
import shutil,sys
src=Path(sys.base_prefix)/"Lib/site-packages"
dest=Path(".venv/Lib/site-packages")
assert dest.is_dir() and dest.resolve()!=src.resolve()
for name in ('av','av.libs','numpy','numpy.libs','charset_normalizer','imageio_ffmpeg','shiboken6'):
    shutil.copytree(src/name,dest/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','tests','*.lib','*.pyi'))
for pat in ('av-*.dist-info','numpy-*.dist-info','charset_normalizer-*.dist-info','imageio_ffmpeg-*.dist-info','shiboken6-*.dist-info','pyside6*-*.dist-info'):
    for path in src.glob(pat):shutil.copytree(path,dest/path.name,dirs_exist_ok=True)
q=src/'PySide6'
for pat in ['*.py','*.abi3.dll','*140*.dll','av*.dll','sw*.dll','plugins/platforms/qwindows.dll','plugins/platforms/qoffscreen.dll','plugins/multimedia/ffmpeg*.dll','plugins/imageformats/qico.dll','plugins/imageformats/qjpeg.dll','plugins/imageformats/qsvg.dll','plugins/styles/*.dll','translations/qt*_zh_CN.qm','*.txt']+[p for mod in ('Core','Gui','Widgets','Network','Multimedia','MultimediaWidgets','Svg','Test') for p in ('Qt6'+mod+'.dll','Qt'+mod+'.pyd')]:
    for path in q.glob(pat):
        target=dest/path.relative_to(src)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(path,target)
