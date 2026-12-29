"""Measure framing, a square marker, and subtitle coordinates in actual output files."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import av
import numpy as np
from PySide6.QtGui import QImage

if not sys.flags.isolated:
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from yuisub.audio import FF,FLAGS
from yuisub.model import Cue
from yuisub.burn import burn,frame,canvas_size
from yuisub.styling import apply_position,apply_style,PRESETS
from yuisub.fonts import MINCHO,SONG

cases=[
    ('640x360','9:16',480,'pad'),('640x360','9:16',720,'crop'),
    ('640x360','4:5',1080,'pad'),('640x360','3:4',540,'crop'),
    ('640x360','1:1',720,'pad'),('640x360','1:1',720,'crop'),
    ('360x640','16:9',720,'pad'),('360x640','16:9',1080,'crop'),
    ('360x640','4:3',480,'crop'),('360x640','3:2',540,'pad'),
    ('640x360','9:16',1440,'pad'),('640x360','9:16',2160,'crop')]

rows=(Cue(0,500,'[font='+MINCHO+']夏の海[/font]','[font='+SONG+']**夏天的海**[/font]'),)
info=apply_position(apply_style({},PRESETS['经典双语']),[500,820])


def whitebox(image):
    y,x=np.nonzero(image.min(axis=2)>145)
    return np.array([x.min(),x.max(),y.min(),y.max()])


with TemporaryDirectory() as tmp:
    for i,(source,aspect,short,fit) in enumerate(cases):
        src=Path(tmp)/(source+'.mp4')
        dest=Path(tmp)/(str(i)+'.mp4')
        if not src.exists():
            subprocess.run([FF,'-v','error','-f','lavfi','-i',f'color=blue:s={source}:r=24:d=0.75',
                            '-vf','drawbox=x=(iw-60)/2:y=(ih-60)/2:w=60:h=60:color=lime:t=fill',
                            '-c:v','libx264','-crf','12',str(src)],check=True,creationflags=FLAGS)
        w,h=canvas_size(aspect,short)
        kw=dict(aspect=aspect,fit=fit,resolution=short)
        burn(src,dest,rows,info,2,750,engine=1 if short<=1080 else 0,**kw)
        with av.open(str(dest)) as media:
            v=media.streams.video[0]
            assert (v.width,v.height)==(w,h) and not media.streams.audio
            frames=[f.to_ndarray(format='rgb24') for k,f in enumerate(media.decode(video=0)) if k in (6,15)]
        image,plain=frames
        y,x=np.nonzero(plain[:,:,1]>170)
        assert abs(np.ptp(x)/np.ptp(y)-1)<.06
        assert (plain[5,5,2]<30)==(fit=='pad')
        assert plain.min(axis=2).max()<100
        bounds=whitebox(image)
        x0,x1,y0,y1=bounds
        assert abs((x0+x1)/2/w-.5)<.04 and abs((y0+y1)/2/h-.82)<.025,bounds
        img=QImage.fromData(frame(src,rows,info,2,250,**kw)).convertToFormat(QImage.Format_RGBA8888)
        assert (img.width(),img.height())==(w,h)
        view=np.frombuffer(img.constBits(),np.uint8).reshape(h,w,4)[:,:,:3]
        assert abs(whitebox(view)-bounds).max()<=3
        print('PASS',source,aspect,fit,w,h,bounds.tolist(),flush=True)
