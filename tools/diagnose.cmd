@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || goto fail
set "QT_PLUGIN_PATH="
set "QT_QPA_PLATFORM_PLUGIN_PATH="
set "QT_QPA_PLATFORM=windows"
set "QT_MEDIA_BACKEND=ffmpeg"
echo YuiSub 启动诊断 - 使用包内运行环境
if not exist ".\python312._pth" goto fail
if not exist ".\app\run.py" goto fail
".\python.exe" -B -c "import sys,subprocess;print('Python',sys.version);from yuisub.audio import FF;print('FFmpeg',FF);subprocess.run([FF,'-version'],stdout=subprocess.DEVNULL,check=True);from yuisub.app import VERSION;print('YuiSub',VERSION)" || goto fail
echo 依赖检查通过，正在启动编辑器。
".\python.exe" -B ".\app\run.py" || goto fail
exit /b 0
:fail
echo 启动失败。请确认已将免安装 ZIP 完整解压到新目录。反馈错误时请遮挡个人路径。
pause
exit /b 1
