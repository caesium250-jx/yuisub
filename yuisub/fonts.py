"""Application-private fonts. No system installation or font downloads at runtime."""
from pathlib import Path

FONT_DIR = Path(__file__).resolve().parent.parent / 'assets' / 'fonts'
JP = 'Noto Sans CJK JP'
SC = 'Noto Sans CJK SC'
MINCHO = 'Noto Serif JP'
SONG = 'Noto Serif SC'
FAMILIES = {JP:'日文 · 角黑体',MINCHO:'日文 · 明朝体',SC:'中文 · 黑体',SONG:'中文 · 宋体'}
FONT_FILES = tuple(FONT_DIR / f'{family}-{weight}.otf'
                   for family in ('NotoSansCJKsc','NotoSansCJKjp','NotoSerifSC','NotoSerifJP')
                   for weight in ('Regular','Bold'))


def register_fonts():
    from PySide6.QtGui import QFontDatabase, QGuiApplication
    app = QGuiApplication.instance()
    if app is None:
        raise RuntimeError('A Qt application is required to register fonts')
    if not hasattr(app, '_yuisub_fonts'):
        names = set()
        for path in FONT_FILES:
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id >= 0:
                names.update(QFontDatabase.applicationFontFamilies(font_id))
        app._yuisub_fonts = names
    return app._yuisub_fonts


def subtitle_families():
    """Keep non-Latin writing systems, listing Chinese/Japanese families first."""
    from PySide6.QtGui import QFontDatabase as DB
    register_fonts()
    ws=DB.WritingSystem
    latin={ws.Latin,ws.Vietnamese}
    cjk={ws.Japanese,ws.SimplifiedChinese,ws.TraditionalChinese}
    east,other=[],[]
    for name in DB.families():
        if name in FAMILIES:continue
        systems=set(DB.writingSystems(name))
        if systems and systems<=latin:continue
        (east if systems & cjk else other).append(name)
    return {**{key:label+' · '+key for key,label in FAMILIES.items()},
            **{name:name for name in east+other}}


def ass_filter(native=False):
    # Escape option separators first, then filtergraph metacharacters (no shell).
    path = FONT_DIR.as_posix().replace(':', r'\:').replace("'", r"\'")
    escaped = ''.join(('\\' if ch in "\\'[],;" else '') + ch for ch in path)
    # The ass filter only wraps at spaces. Enable Unicode line breaks for
    # generated CJK subtitles, leaving external ASS typesetting untouched.
    reader = 'ass=sub.ass' if native else 'subtitles=sub.ass:wrap_unicode=1'
    return reader + ':fontsdir=' + escaped

