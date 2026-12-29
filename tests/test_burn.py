import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import av
import numpy as np
from PySide6.QtGui import QImage

from yuisub.audio import FF, FLAGS, Control
from yuisub.burn import burn, frame, Cancelled, recommended_kbps, fitted_size, codec_args
from yuisub.model import Cue
from yuisub.styling import apply_position, apply_style, PRESETS


class BurnTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=TemporaryDirectory(prefix="中日 & 字幕 ' ")
        cls.folder=Path(cls.temp.name)
        cls.video=cls.folder/'原始 文件.mp4'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','color=black:s=640x360:r=24',
                        '-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','3','-c:v','libx264',
                        '-c:a','aac',str(cls.video)],creationflags=FLAGS,check=True)
        cls.rows=(Cue(0,800,'[top]**日本語**','[size=82]第一句[/size]'),
                  Cue(2000,2900,'最後','[color=#00FF00]最后一句[/color]'))
        cls.info=apply_style({},PRESETS['综艺亮黄'])

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_burn_pixels(self):
        out=self.folder/'烧录结果.mp4'
        report=[]
        burn(self.video,out,self.rows,self.info,2,3000,engine=1,progress=lambda *args:report.append(args))
        self.assertTrue(report)
        with av.open(str(out)) as c:
            self.assertEqual(c.streams.video[0].codec_context.name,'h264')
            self.assertTrue(c.streams.audio)
            self.assertFalse(c.streams.subtitles)
            samples={i:f.to_ndarray(format='rgb24') for i,f in enumerate(c.decode(video=0)) if i in (8,36,60)}
        self.assertGreater(samples[8][:150].max(),185)
        self.assertLess(samples[8][180:].max(),20)
        self.assertLess(samples[36].max(),20)
        self.assertGreater(samples[60][180:,:,1].max(),180)
        png=frame(self.video,self.rows,self.info,2,2500)
        image=QImage.fromData(png).convertToFormat(QImage.Format_RGB888)
        preview=np.frombuffer(image.constBits(),np.uint8).reshape(360,640,3)
        self.assertGreater(preview.max(),180)
        self.assertLess(np.mean(np.abs(preview.astype(float)-samples[60])),2)

    def test_hevc_fallback(self):
        out=self.folder/'HEVC.mp4'
        with patch('yuisub.burn.available',return_value=False):
            burn(self.video,out,self.rows,self.info,1,3000,codec=1,quality=2)
        with av.open(str(out)) as c:self.assertEqual(c.streams.video[0].codec_context.name,'hevc')

    def test_rate_options(self):
        self.assertEqual(fitted_size(360,640,1080),(1080,1920))
        self.assertEqual(fitted_size(1280,544,1080),(1920,816))
        size=(1920,1080)
        self.assertEqual(recommended_kbps(size,30,0,1),8000)
        self.assertGreater(recommended_kbps(size,60,0,1),8000)
        self.assertLess(recommended_kbps(size,30,1,1),8000)
        for codec in (0,1):
            for engine in range(1,5):
                opts=codec_args(codec,engine,1,1700)
                self.assertEqual(opts[opts.index('-b:v')+1],'1700k')
                self.assertFalse({'-cq','-crf','-global_quality','-qp_i'}.intersection(opts))
        with self.assertRaises(ValueError):codec_args(0,1,1,0)

    def test_positions(self):
        info=apply_position(self.info,[650,760])
        info=apply_position(info,[320,230],[self.rows[0].uid])
        out=self.folder/'定位.mp4'
        burn(self.video,out,self.rows,info,2,3000,engine=1,resolution=720,fps='30')
        with av.open(str(out)) as video:
            for i,f in enumerate(video.decode(video=0)):
                if i not in (12,75):continue
                x,y=(.32,.23) if i==12 else (.65,.76)
                yy,xx=np.nonzero(f.to_ndarray(format='yuv420p')[:720]>100)
                self.assertAlmostEqual((xx.min()+xx.max())/2560,x,delta=.025)
                self.assertAlmostEqual((yy.min()+yy.max())/1440,y,delta=.025)
                png=frame(self.video,self.rows,info,2,round(f.time*1000),720,'30')
                image=QImage.fromData(png).convertToFormat(QImage.Format_Grayscale8)
                a,b=np.nonzero(np.frombuffer(image.constBits(),np.uint8).reshape(720,1280)>100)
                self.assertLessEqual(max(abs(a.min()-yy.min()),abs(b.max()-xx.max())),3)

    def test_portrait_reflow(self):
        cues=[Cue(0,900,'今日もよろしくお願いします。'*2,'今天也请大家多多关照。'*2),
              Cue(1000,2000,'字幕','另一句')]
        info=apply_position(self.info,[160,950])
        out=self.folder/'portrait.mp4'
        burn(self.video,out,cues,info,2,3000,engine=1,aspect='9:16',resolution=540)
        with av.open(str(out)) as c:
            for i,f in enumerate(c.decode(video=0)):
                if i not in (10,35):continue
                self.assertEqual((f.width,f.height),(540,960))
                yy,xx=np.nonzero(f.to_ndarray(format='yuv420p')[:960]>100)
                self.assertGreater(xx.min(),0)
                self.assertLess(xx.max(),539)
                self.assertLess(yy.max(),959)
                if i==10:self.assertGreater(np.ptp(yy),150)
        self.assertEqual(info['positions']['base'],[160,950])

    def test_frame_before_transition(self):
        rows=[Cue(0,1000,'[top]前一句'),Cue(1000,2000,'[bottom]下一句')]
        for ms,top in [(983,True),(1000,False)]:
            img=QImage.fromData(frame(self.video,rows,{},0,ms,480,'60')).convertToFormat(QImage.Format_Grayscale8)
            self.assertEqual((img.width(),img.height()),(854,480))
            pix=np.frombuffer(img.constBits(),np.uint8).reshape(480,img.bytesPerLine())[:,:854]
            self.assertEqual(pix[:240].max()>100,top)
            self.assertEqual(pix[240:].max()>100,not top)

    def test_cancel_and_overwrite(self):
        with self.assertRaises(FileExistsError):
            burn(self.video,self.video,self.rows,self.info,2,3000)
        out=self.folder/'cancel.mp4'
        ctrl=Control()
        def cancel(*args):
            if ctrl.proc:ctrl.stop()
        with self.assertRaises(Cancelled):
            burn(self.video,out,self.rows,self.info,2,3000,control=ctrl,engine=1,progress=cancel)
        self.assertFalse(out.exists())
        self.assertFalse(list(self.folder.glob('.yuisub-*.mp4')))

