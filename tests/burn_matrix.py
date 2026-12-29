"""End-to-end resolution, layout and timing checks with the bundled encoder."""
import subprocess
import sys
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import av
import numpy as np
from PySide6.QtGui import QImage

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yuisub.audio import FF, FLAGS
from yuisub.burn import burn, frame, recommended_kbps
from yuisub.model import Cue
from yuisub.styling import apply_style, apply_position, PRESETS

# Input geometry, preset, output frame rate, expected raster, codec
cases = [
    ('640x360', None, None, (640,360), 0),
    ('1920x1080', 480, '24000/1001', (854,480), 0),
    ('1280x720', 540, '25', (960,540), 1),
    ('1920x1080', 720, '30000/1001', (1280,720), 0),
    ('960x540', 1080, '60', (1920,1080), 0),
    ('1280x720', 1440, '24', (2560,1440), 1),
    ('1280x720', 2160, '30', (3840,2160), 0),
    ('360x640', 1080, '30', (1080,1920), 0),
    ('1080x1920', 720, '50', (720,1280), 1),
    ('720x540', 720, '48', (960,720), 0),
    ('640x640', 720, '60000/1001', (720,720), 0),
    ('1280x544', 1080, '25', (1920,816), 0),
]
rows = (Cue(100,700,'今日もよろしくお願いします。'*2,'今天也请大家多多关照。'*2),
        Cue(900,1400,'[top]**日本語**','[color=#00FF00]顶部字幕[/color]'))
info = apply_style({},PRESETS['综艺亮黄'])
positioned = '--position' in sys.argv
if positioned:
    info = apply_position(info,[500,800])
    info = apply_position(info,[350,240],[rows[1].uid])


def box(luma):
    y,x = np.nonzero(luma > 100)
    assert len(x), 'no visible text'
    return np.array([x.min(),y.min(),x.max(),y.max()],dtype=int)


def check(folder, index, case):
    source, preset, rate, size, codec = case
    src = folder / f'原片{source}.mp4'
    if not src.exists():
        subprocess.run([FF,'-v','error','-f','lavfi','-i',f'color=black:s={source}:r=24',
                        '-f','lavfi','-i','anullsrc=r=48000:cl=mono','-t','1.5',
                        '-c:v','libx264','-preset','ultrafast','-c:a','aac',str(src)],
                       creationflags=FLAGS,check=True)
    out = folder / f'output{index}.mp4'
    fps = Fraction(rate or '24')
    target = recommended_kbps(size,float(fps),codec,1)
    steps = []
    burn(src,out,rows,info,2,1500,codec=codec,engine=1 if index<4 else 0,
         progress=lambda *args:steps.append(args),resolution=preset,fps=rate,bitrate=target)
    w,h = size
    samples = {}
    with av.open(str(out)) as media:
        v = media.streams.video[0]
        assert (v.width,v.height)==size and v.average_rate==fps, (v.width,v.height,v.average_rate)
        assert v.codec_context.name==('hevc' if codec else 'h264')
        assert media.streams.audio and not media.streams.subtitles
        assert abs(v.frames / float(fps) - 1.5) < 1 / float(fps)
        for i,f in enumerate(media.decode(video=0)):
            luma = f.to_ndarray(format='yuv420p')[:h]
            ms = round(f.time*1000)
            active = any(r.start<=ms<r.end for r in rows)
            assert (luma.max()>100)==active, (i,ms,luma.max(),active)
            for point in (400,1100):
                if i==round(point*fps/1000):
                    samples[point] = box(luma)
    assert set(samples)=={400,1100}
    for point,bounds in samples.items():
        left,top,right,bottom = bounds
        assert 0<left<right<w-1 and 0<top<bottom<h-1, bounds
        assert (top>h*.5 if point==400 else bottom<h*.35), bounds
        if positioned:
            x,y=(.50,.80) if point==400 else (.35,.24)
            assert abs((left+right)/2/w-x)<.045 and abs((top+bottom)/2/h-y)<.03, bounds
        if w<h and point==400:
            assert (bottom-top)>h*.18, 'portrait lines did not wrap'
        img = QImage.fromData(frame(src,rows,info,2,point,preset,rate)).convertToFormat(QImage.Format_Grayscale8)
        assert (img.width(),img.height())==size
        preview = np.frombuffer(img.constBits(),np.uint8).reshape(h,img.bytesPerLine())[:,:w]
        delta = abs(box(preview)-bounds).max()
        assert delta<=3, (bounds,box(preview))
    print('PASS',source,'->',size,rate or 'original',('HEVC' if codec else 'AVC'),
          steps[-1][1],target,'kbps',samples[400].tolist(),flush=True)


if __name__=='__main__':
    with TemporaryDirectory(prefix='YuiSub 分辨率 & 日本語 ') as tmp:
        for i,case in enumerate(cases):
            check(Path(tmp),i,case)
