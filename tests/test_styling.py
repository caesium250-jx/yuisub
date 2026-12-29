import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from yuisub.model import Cue
from yuisub.storage import render, project, read, parse
from yuisub.styling import (DEFAULT, PRESETS, apply_style, plain, parse_inline, profile,
                            apply_position, position, styled_ass, validate, validate_info)


class Styling(unittest.TestCase):
    def test_placement(self):
        first,second=Cue(0,900,'[top]**原文**','译文'),Cue(1000,2000,'第二句')
        base=apply_position({},[500,800])
        local=apply_position(base,[250,300],[first.uid])
        self.assertEqual(position(base,first.uid),[500,800])
        self.assertEqual(position(local,first.uid),[250,300])
        self.assertEqual(position(local,second.uid),[500,800])
        self.assertEqual(apply_position(local,None,[first.uid]),base)
        self.assertEqual(apply_position(local,None,replace_all=True),{})
        for mode in range(4):
            text=render([first,second],local,'.ass',mode).decode()
            self.assertIn(r'{\an5\pos(480,324)}',text)
            if mode!=1:self.assertIn(r'{\an5\pos(960,864)}',text)
            self.assertNotIn(r'\an8',text)
        self.assertEqual(render([first,second],local,'.srt',2),render([first,second],{},'.srt',2))
        for point in ([-1,2],[1001,2],[1],None,[True,0]):
            with self.assertRaises(ValueError):validate_info({'positions':{'base':point}})

    def test_native_ass_placement(self):
        from yuisub.storage import header
        text=header().replace('1920','1280').replace('1080','720')
        text+='\n'+r'Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{\move(10,20,20,30)\an8\b1}字幕'
        text+='\n'+r'Dialogue: 0,0:00:01.00,0:00:02.00,Default,,0,0,0,,{\pos(20,40)\i1}原位置'
        rows,info,_=parse(text.encode(),'.ass')
        target=apply_position(info,[250,500],[rows[0].uid])
        out=render(rows,target,'.ass').decode()
        self.assertIn(r'{\an5\pos(320,360)}{\b1}字幕',out)
        self.assertIn(r'{\pos(20,40)\i1}原位置',out)
        self.assertNotIn(r'\move',out)
        self.assertIn(r'\move',render(rows,info,'.ass').decode())

    def test_markdown(self):
        self.assertEqual(plain('**一** *二* ***三*** ~~四~~ ++五++ [u]六[/u]'),'一 二 三 四 五 六')
        value='[top]日本語[br][color=#FF88AA][size=72]**译文**[/size][/color]'
        self.assertEqual(plain(value),'日本語\n译文')
        runs,align=parse_inline(value)
        self.assertEqual(align,8)
        self.assertEqual(runs[-1],('译文',dict(bold=True,color='#FF88AA',size=72)))
        self.assertEqual(plain(value,False),value)
        self.assertEqual(plain('**未闭合'),'**未闭合')
        self.assertEqual(plain('5 * 6 * 7'),'5 * 6 * 7')
        self.assertEqual(plain(r'\*原样\*'),'*原样*')
        self.assertEqual(plain('[size=999]超大[/size]'),'[size=999]超大[/size]')

    def test_bilingual_order_and_formats(self):
        row=Cue(10,2040,'[top]これは**テスト**','[color=#FF8800]说明[/color]')
        rows=(row,Cue(2090,3020,'最後','结尾'))
        info=apply_style({'ext':'.srt'},DEFAULT)
        expected=('これはテスト','说明','これはテスト\n说明','说明\nこれはテスト')
        for mode in range(4):
            text=render(rows,info,'.srt',mode)
            output=parse(text,'.srt')[0]
            self.assertEqual(output[0].src,expected[mode])
            self.assertEqual((output[-1].start,output[-1].end),(2090,3020))
        script=render(rows,info,'.ass',2).decode()
        self.assertIn(r'\1c&H0088FF&',script)
        self.assertIn(r'\an8',script)
        self.assertIn(r'\b1',script)
        self.assertEqual(script.count('\nDialogue:'),2)
        self.assertNotIn('**',script)
        parsed,ass_info,_=parse(script.encode(),'.ass')
        self.assertEqual([r.start for r in parsed],[10,2090])
        self.assertEqual(parse(render(parsed,ass_info,'.srt'),'.srt')[0][0].src,expected[2])
        self.assertIn('**',render(rows,dict(info,markdown=False),'.srt').decode())

    def test_scoped_profile_roundtrip(self):
        rows=(Cue(0,1000,'甲'),Cue(1200,2400,'乙'))
        base=apply_style({},DEFAULT)
        selected=apply_style(base,PRESETS['综艺亮黄'],[rows[1].uid])
        self.assertEqual(profile(base,rows[1].uid),DEFAULT)
        self.assertEqual(profile(selected,rows[0].uid),DEFAULT)
        self.assertEqual(profile(selected,rows[1].uid),PRESETS['综艺亮黄'])
        reset=apply_style(selected,None,[rows[1].uid])
        self.assertEqual(profile(reset,rows[1].uid),DEFAULT)
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'双语工程.yuisub'
            project(p,dict(info=selected,rows=rows))
            self.assertEqual(read(p)['info'],selected)
            self.assertEqual(read(p)['rows'],rows)

    def test_bad_data_and_boundary(self):
        for face in (dict(font='invalid,field'),dict(size=-1),dict(color='invalid')):
            with self.assertRaises(ValueError):validate(dict(DEFAULT,src=face))
        with self.assertRaisesRegex(ValueError,'重叠'):
            styled_ass([Cue(0,1,'a'),Cue(1,200,'b')],{},0)
        with self.assertRaises(ValueError):styled_ass([Cue(0,10,'empty')],{},1)
        self.assertNotIn(r'{\pos(1,2)}',styled_ass([Cue(0,500,r'{\pos(1,2)}')],{},0))

