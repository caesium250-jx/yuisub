import subprocess as sp, imageio_ffmpeg as ff
import sys
from pathlib import Path
root=Path('.lab/测试素材_字幕の編集')
root.mkdir(exist_ok=True,parents=True)
def video(name,fps=30,duration=10,opts=(),size='384x216'):
    sp.run([ff.get_ffmpeg_exe(),'-v','error','-y','-f','lavfi','-i',f'testsrc2=s={size}:r={fps}','-f','lavfi','-i','anullsrc=r=16000:cl=mono','-t',str(duration),'-c:v','libx264','-threads','3','-preset','ultrafast','-g','60','-c:a','aac',*opts,str(root/name)],check=True)
video('日本語30.mp4')
if '--quick' in sys.argv:raise SystemExit(0)
video('中文60.mp4',60)
video('可变.mkv',60,opts=['-vf',r"select=if(lt(t\,4)\,not(mod(n\,3))\,1)",'-fps_mode','vfr','-output_ts_offset','3'])
video('两小时以上.mp4',30,7260,[], '96x54')
