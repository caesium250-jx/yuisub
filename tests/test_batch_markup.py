import unittest

from yuisub.batch_markup import FIELDS,format_cue,format_inline
from yuisub.model import Cue
from yuisub.styling import parse_inline,plain
from yuisub.storage import render


class BatchMarkupTests(unittest.TestCase):
    def test_combine_repeat_and_replace(self):
        marks=dict(bold=True,italic=True,underline=True,strike=True,color='#FFBB00',size=50,font='Noto Sans CJK JP')
        value='  [top]**あ**[br]*い* [color=#abcdef]红[/color]  '
        result=format_inline(value,marks)
        self.assertEqual(plain(result),plain(value))
        runs,align=parse_inline(result)
        self.assertEqual(align,8)
        self.assertTrue(all(attrs==marks for s,attrs in runs if s.strip()))
        self.assertEqual(format_inline(result,marks),result)
        removed=format_inline(result,dict(italic=True,color=True),remove=True)
        for s,attrs in parse_inline(removed)[0]:
            if s.strip():
                self.assertEqual(attrs,{k:v for k,v in marks.items() if k not in ('italic','color')})
        self.assertEqual(format_inline(removed,dict.fromkeys(FIELDS,True),True),'[top]  あ[br]い 红  ')
        self.assertEqual(format_inline('**1+1=2**',dict(bold=True),True),'1+1=2')

    def test_literal_and_partial(self):
        for value in [r'星号\*和\+\+，\\', '失配**星号', '  5 * 4  ', '`**字**`++下划线++',
                      '[left][u]A[/u]**B**', '*斜体*普通', '**粗体**普通', '***粗斜***后面']:
            with self.subTest(value=value):
                applied=format_inline(value,dict(bold=True))
                self.assertEqual(plain(value),plain(applied))
                self.assertEqual(parse_inline(value)[1],parse_inline(applied)[1])
                self.assertTrue(all(a.get('bold') for s,a in parse_inline(applied)[0] if s.strip()))
                removed=format_inline(applied,dict(bold=True),True)
                self.assertEqual(plain(removed),plain(value))
                self.assertFalse(any(a.get('bold') for _,a in parse_inline(removed)[0]))
        self.assertEqual(format_inline('**你好**',dict(bold=True,color='#FF0000')),'[color=#FF0000]**你好**[/color]')
        self.assertEqual(format_inline('**甲**乙',dict(bold=True)),'**甲乙**')

    def test_targets_and_exports(self):
        cue=Cue(100,2100,'日本語','中文',note='已校对')
        styled=format_cue(cue,('dst',),dict(bold=True))
        self.assertEqual(styled,cue.changed(dst='**中文**'))
        self.assertEqual(format_cue(styled,('src','dst'),dict(bold=True)),styled.changed(src='**日本語**'))
        for r in [cue.changed(locked=True),cue.changed(dst='  '),styled]:
            self.assertIs(format_cue(r,('dst',),dict(bold=True)),r)
        self.assertIn(r'\b1',render([styled],{},'.ass',2).decode())
        self.assertEqual(render([styled],{},'.srt',2),render([cue],{},'.srt',2))
