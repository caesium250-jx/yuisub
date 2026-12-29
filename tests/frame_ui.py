"""Windows-only regression test for native captions. No visible test windows."""
import ctypes
import os
import sys
import tempfile
from pathlib import Path
from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import QApplication, QDialog
import yuisub.app as ed

if sys.platform!='win32' or sys.getwindowsversion().build<22000:
    raise SystemExit('Requires Windows 11 with native caption colors')

app=QApplication([])
assert app.platformName()=='windows'
get_attr=ctypes.windll.dwmapi.DwmGetWindowAttribute
set_attr=ctypes.windll.dwmapi.DwmSetWindowAttribute
written={}

def record_attr(hwnd,key,value,size):
    result=set_attr(hwnd,key,value,size)
    written[hwnd.value,key]=(result,ctypes.cast(value,ctypes.POINTER(ctypes.c_uint32)).contents.value)
    return result

ctypes.windll.dwmapi.DwmSetWindowAttribute=record_attr

def check(widget):
    widget.setAttribute(Qt.WA_DontShowOnScreen,True)
    hwnd=ctypes.c_void_p(widget.winId())
    widget.show()
    app.processEvents()
    assert hwnd.value==widget.effectiveWinId()
    widget.setWindowTitle('YuiSub · 字幕校对.mp4')
    app.processEvents()
    hints=app.styleHints()
    high=hints.accessibility().contrastPreference()==Qt.ContrastPreference.HighContrast
    for key,expected in ((20,int(not high)),(34,0x3B3734),(35,0x211F1D),(36,0xEBEAE8)):
        if high and key!=20:expected=0xFFFFFFFF
        assert written.get((hwnd.value,key))==(0,expected),(key,written)
        actual=ctypes.c_uint32()
        status=get_attr(hwnd,key,ctypes.byref(actual),ctypes.sizeof(actual))
        # Build 22000 accepts all three colors but only exposes the dark flag for reading.
        if key!=20 and status==-2147024809:continue
        assert status==0,(key,status)
        assert actual.value==expected,(key,hex(actual.value))
    print(type(widget).__name__,'native dark flag verified, caption, text and border accepted')

with tempfile.TemporaryDirectory() as tmp:
    os.environ['LOCALAPPDATA']=tmp
    ed.QSettings=lambda *_:QSettings(str(Path(tmp)/'frame.ini'),QSettings.IniFormat)
    w=ed.Window()
    for d in (ed.StartDialog(w.settings,w.recovery),w,QDialog(w),ed.ChangelogDialog(w)):
        check(d)
        if d is not w:d.close()
    w.close()
print('PASS: Windows native frames')
