
"""Offline regression test using only the runtime inside a fresh Windows ZIP."""
import hashlib
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check_package(archive):
    with archive.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    assert archive.with_suffix('.zip.sha256').read_text().split()[0] == digest
    with tempfile.TemporaryDirectory(prefix="YuiSub 测试 & 日本語 ' [A,B] ") as folder:
        profile = Path(folder).resolve()
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(profile)
        package = profile / archive.stem
        for name in ('YuiSub.exe', '启动诊断.cmd', '更新日志.txt', 'pythonw.exe', 'python312._pth',
                     'Lib/site-packages/PySide6/plugins/platforms/qwindows.dll'):
            assert (package / name).is_file(), name
        system = Path(os.environ['SystemRoot'])
        env = {k: v for k,v in os.environ.items() if k.upper() in {
            'SYSTEMROOT','WINDIR','SYSTEMDRIVE','COMSPEC','OS','PROCESSOR_ARCHITECTURE',
            'NUMBER_OF_PROCESSORS','PROGRAMDATA','PROGRAMFILES'}}
        env.update(PATH=str(system / 'System32'), QT_QPA_PLATFORM='offscreen',
                   IMAGEIO_FFMPEG_EXE=str(profile / 'missing.exe'),
                   PYTHONHOME=str(profile / 'missing'), PYTHONPATH=str(ROOT))
        for key in ('APPDATA','LOCALAPPDATA','USERPROFILE','TEMP','TMP'):
            env[key] = str(profile)
        subprocess.run([str(package / 'python.exe'), '-B', str(Path(__file__).resolve()),
                        '--child', str(package)], check=True, cwd=profile, env=env, timeout=60)


def exercise(package):
    import shutil
    assert not shutil.which('python') and not shutil.which('ffmpeg')
    assert sys.flags.isolated and all(Path(p).resolve().is_relative_to(package) for p in sys.path), ascii(sys.path)
    from PySide6.QtCore import QSettings, QTimer
    from PySide6.QtWidgets import QApplication, QPushButton
    import yuisub.app as editor
    from yuisub.audio import FF
    from yuisub.storage import read
    assert Path(FF).is_relative_to(package) and Path(FF).is_file()
    sample = Path.cwd() / '试片 日本語.mp4'
    subprocess.run([FF, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=s=320x180:r=25',
                    '-f', 'lavfi', '-i', 'anullsrc=r=16000:cl=mono', '-t', '3',
                    '-c:v', 'libx264', '-c:a', 'aac', str(sample)], check=True)
    app = QApplication([])
    from yuisub.fonts import FONT_FILES, JP, SC, SONG, MINCHO, ass_filter, register_fonts
    from yuisub.styling import styled_ass
    from yuisub.model import Cue
    assert {JP, SC, SONG, MINCHO} <= register_fonts()
    assert (package/'app/assets/NotoSerif-OFL.txt').is_file()
    assert (package/'app/assets/NotoSansCJK-OFL.txt').is_file()
    assert all(p.is_relative_to(package) and p.is_file() for p in FONT_FILES)
    text=Cue(0,500,f'日文 **太字** [font={MINCHO}]和文 **日本**[/font]',
             f'中文 **加粗** [font={SONG}]宋体 **中文**[/font]')
    (Path.cwd()/'sub.ass').write_text(styled_ass([text],{},2),encoding='utf-8')
    result = subprocess.run([FF, '-hide_banner','-f','lavfi','-i','color=black:s=640x360:r=1:d=1',
                             '-vf',ass_filter(),'-frames:v','1','-f','null','-'],
                             capture_output=True,check=True)
    for font in FONT_FILES:
        assert b'-> '+font.stem.encode() in result.stderr and font.name.encode() in result.stderr, result.stderr[-2000:]
    assert package.name == f'YuiSub-{editor.VERSION}'
    notes = (package / '更新日志.txt').read_text(encoding='utf-8-sig')
    log = editor.ChangelogDialog()
    assert notes.startswith(f'YuiSub {editor.VERSION}\n')
    assert log.text.toPlainText().startswith(f'YuiSub {editor.VERSION}')
    assert '启动诊断.cmd' in notes and '启动诊断.cmd' in log.text.toPlainText()
    log.close()
    guide=editor.GuideDialog()
    assert 'Ctrl+Alt+S' in guide.text.toPlainText()
    guide.search.setText('烧录')
    assert len(guide.matches)>1
    guide.close()
    syntax=editor.SyntaxDialog()
    assert '**加粗**' in syntax.text.toPlainText()
    syntax.close()
    editor.QSettings = lambda *_: QSettings('test.ini', QSettings.IniFormat)
    window = editor.Window()
    def enter():
        buttons = app.activeModalWidget().findChildren(QPushButton)
        next(b for b in buttons if b.text().startswith('进入编辑器')).click()
    QTimer.singleShot(0, enter)
    assert window.start() and window.isVisible()
    if window.screen().availableGeometry().height() < 900:
        assert window.isMaximized()
    window.open_media(str(sample))
    window.audio.setMuted(True)
    window.player.play()
    timer = QTimer()
    def ready():
        if window.timeline.wave is not None and not window.video.image.isNull():
            app.quit()
    timer.timeout.connect(ready)
    timer.start(40)
    QTimer.singleShot(15000, app.quit)
    app.exec()
    timer.stop()
    assert window.timeline.wave is not None and len(window.pts) == 75
    assert Path(window.settings.value('imports/media')) == sample.parent
    assert not window.video.image.isNull()
    window.player.pause()
    window.add_cue(500, 2200)
    window.src.setPlainText('こんにちは')
    window.dst.setPlainText('你好')
    window.select(0)
    assert '你好' in window.subtitle_preview.text()
    assert window.table_model.index(0,6).data() == '未校对'
    window.cycle_mark(0)
    window.project_path = str(Path.cwd() / '我的工程.yuisub')
    assert window.save_project()
    assert read(window.project_path)['rows'] == window.rows
    output = Path.cwd() / '双语.srt'
    assert window._export(str(output), 2, 'UTF-8')
    cue = read(output)['rows'][0]
    assert (cue.start, cue.end, cue.src) == (500, 2200, 'こんにちは\n你好')
    from yuisub.burn import burn, frame
    from yuisub.styling import apply_style, apply_position, PRESETS
    info = apply_style(window.info, PRESETS['综艺亮黄'])
    info = apply_position(info,[370,250],[window.rows[0].uid])
    from yuisub.batch_markup import format_cue
    styled = (format_cue(window.rows[0],('dst',),dict(bold=True)),)
    assert styled[0].dst == '**你好**'
    assert frame(sample, styled, info, 2, 800).startswith(b'\x89PNG')
    target = Path.cwd() / '带字幕.mp4'
    burn(sample, target, styled, info, 2, 3000, engine=1,resolution=480,fps='30000/1001',bitrate=1500)
    assert target.is_file() and target.stat().st_size > 1000
    window.close()
    print('PASS: isolated runtime, startup, video, waveform, project, SRT, styled preview and MP4')


if __name__ == '__main__':
    if sys.argv[1:2] == ['--child']:
        exercise(Path(sys.argv[2]))
    else:
        check_package(Path(sys.argv[1]).resolve())

