import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from yuisub.history import History
from yuisub.model import Cue, Index, milliseconds
from yuisub.storage import parse, render, project, read, export
from yuisub.translation import load as load_translation, plan as plan_translation


class CoreTests(unittest.TestCase):
    def test_denied_save_fails_once_and_preserves_original(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'工程.yuisub'
            path.write_bytes(b'original')
            for operation in ('open','replace'):
                with patch('yuisub.storage.os.'+operation,side_effect=PermissionError) as denied:
                    with self.assertRaisesRegex(PermissionError,'写入权限|只读'):
                        project(path,dict(rows=()),True)
                    denied.assert_called_once()
                self.assertEqual(path.read_bytes(),b'original')
                self.assertFalse(list(path.parent.glob('.yui-*')))

    def test_srt_preserves_original_time_line(self):
        raw=b'1\r\n00:00:01,234 --> 00:00:03,456\r\nhello\r\n\r\n'
        rows,info,_=parse(raw,'.srt')
        self.assertEqual((rows[0].start,rows[0].end),(1234,3456))
        self.assertIn(b'00:00:01,234 --> 00:00:03,456',render(rows,info,'.srt'))
        changed=(rows[0].changed(dst='中文'),)
        self.assertIn('中文',render(changed,info,'.srt',1).decode())
        self.assertIn(b'00:00:01,234 --> 00:00:03,456',render(changed,info,'.srt',1))

    def test_ass_time_and_preserved_header(self):
        source='[Script Info]\nTitle: sample\n[V4+ Styles]\nStyle: Other,Arial\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\nComment: 0,0:00:00.00,0:00:01.00,Other,,0,0,0,,note\nDialogue: 0,0:00:01.23,0:00:04.56,Other,A,0,0,0,,hi'
        rows,info,_=parse(source.encode(),'.ass')
        output=render((rows[0].changed(src='edited'),),info,'.ass').decode()
        self.assertIn('Title: sample',output)
        self.assertIn('Comment:',output)
        self.assertIn('Dialogue: 0,0:00:01.23,0:00:04.56',output)

    def test_project_roundtrip_and_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'工程.yuisub'
            state=dict(rows=(Cue(0,1000,'日本語','中文'),),info={'ext':'.srt'},queue=(),source='',media='')
            project(path,state)
            self.assertEqual(read(path)['rows'],state['rows'])
            project(path,state,True)
            self.assertEqual(len(list(path.parent.glob('*.bak'))),1)

    def test_index_overlap_and_history(self):
        rows=(Cue(100,300),Cue(150,400),Cue(500,700))
        self.assertEqual(Index(rows).between(rows,200,201),[0,1])
        history=History();history.push((rows,1))
        self.assertEqual(history.take(((rows[0],),0)),(rows,1))
        self.assertEqual(history.take((rows,1),True),((rows[0],),0))

    def test_time_validation(self):
        self.assertEqual(milliseconds('01:02:03,456'),3723456)
        with self.assertRaises(ValueError):milliseconds('00:99:00,000')

    def test_single_track_bounds_and_legacy_overlaps(self):
        middle=Cue(300,500)
        rows=(Cue(600,800),middle,Cue(50,250))
        index=Index(rows)
        self.assertEqual(index.limit_timing(middle,middle.changed(start=0)),middle.changed(start=250))
        self.assertEqual(index.limit_timing(middle,middle.changed(end=1000)),middle.changed(end=600))
        for delta,expected in [(-300,250),(900,400),(100,400),(-25,275)]:
            moved=index.limit_timing(middle,middle.changed(start=300+delta,end=500+delta))
            self.assertEqual((moved.start,moved.end),(expected,expected+200))
        self.assertEqual(index.overlaps(),[])
        legacy=Index((Cue(0,350),Cue(10,100),middle,Cue(450,700)))
        self.assertEqual(legacy.overlaps(),[1,2,3])
        self.assertEqual(legacy.limit_timing(middle,middle.changed(start=200)),middle)
        self.assertEqual(legacy.limit_timing(middle,middle.changed(end=600)),middle)
        trimmed=middle.changed(start=350,end=450)
        self.assertEqual(legacy.limit_timing(middle,trimmed),trimmed)

    def test_ass_precision_must_not_create_overlap(self):
        rows=(Cue(1000,1003,'a'),Cue(1003,2000,'b'))
        with self.assertRaisesRegex(ValueError,'重叠'):render(rows,{},'.ass')
        self.assertIn(b'00:00:01,003',render(rows,{},'.srt'))

    def test_translation_alignment_preserves_source_timing(self):
        base=(Cue(1000,2000,'原文一'),Cue(3000,4000,'原文二'))
        draft=(Cue(1000,2000,'译文一'),Cue(3100,4100,'译文二'))
        mapping,mismatch=plan_translation(base,tuple(r.src for r in draft),draft,'order')
        self.assertEqual(mismatch,1)
        changed=tuple(r.changed(dst=mapping[i]) for i,r in enumerate(base))
        self.assertEqual([(r.start,r.end,r.src) for r in changed],[(r.start,r.end,r.src) for r in base])
        self.assertEqual([r.dst for r in changed],['译文一','译文二'])
        aligned,_=plan_translation(base,tuple(r.src for r in draft),draft,'time')
        self.assertEqual(aligned,mapping)

    def test_txt_translation_keeps_internal_empty_line(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'译文.txt'
            path.write_text('第一句\n\n第三句\n',encoding='utf-8')
            texts,rows,encoding=load_translation(path)
            self.assertEqual(texts,('第一句','','第三句'))
            self.assertIsNone(rows)


if __name__=='__main__':unittest.main()
