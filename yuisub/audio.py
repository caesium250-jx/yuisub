import hashlib, subprocess as sp, os, sys
from pathlib import Path
import av, imageio_ffmpeg, numpy as np

def _ffmpeg():
    # An unrelated IMAGEIO_FFMPEG_EXE on another PC must not override the portable runtime.
    if (Path(sys.prefix)/'python312._pth').is_file():
        binaries=Path(imageio_ffmpeg.__file__).parent/'binaries'
        paths=list(binaries.glob('ffmpeg-win-x86_64-*.exe'))
        if len(paths)!=1:
            raise RuntimeError('免安装包内的 FFmpeg 缺失或重复，请重新完整解压到新文件夹。')
        return str(paths[0])
    return imageio_ffmpeg.get_ffmpeg_exe()

FF=_ffmpeg()
FLAGS=getattr(sp,'CREATE_NO_WINDOW',0)
def key(path):
    p=Path(path);s=p.stat()
    return hashlib.sha256(f'v3:{p.resolve()}:{s.st_mtime_ns}:{s.st_size}'.encode()).hexdigest()[:32]

def probe(path,cache,cancel):
    dest=cache/(key(path)+'.pts.npy')
    with av.open(path) as c:
        subs=[(s.index,s.codec_context.name,s.metadata.get('language','')) for s in c.streams.subtitles if s.codec_context.name in ('ass','ssa','subrip','webvtt','text','mov_text')]
        duration=(c.duration or 0)//1000
        if not c.streams.video:return np.array([],dtype='i8'),'纯音频',subs,duration
        v=c.streams.video[0]
        desc=f'{v.width} × {v.height}   ·   {float(v.average_rate or 0):.3f} fps'
        if dest.exists():pts=np.load(dest,mmap_mode='r')
        else:
            origin=c.start_time or 0
            tb=v.time_base
            packets=[]
            for p in c.demux(v):
                if cancel.is_set():return
                if p.pts is not None and p.size:packets.append(p.pts)
            pts=np.array(packets,dtype='i8')
            pts.sort()
            pts=(pts*tb.numerator*1000000//tb.denominator-origin+500)//1000
            pts=pts[pts>=0]
            save_array(dest,pts)
        if len(pts)>2 and np.ptp(np.diff(pts))>1:desc+='   VFR'
        return pts,desc,subs,duration

def save_array(path,data):
    temp=path.with_suffix('.'+str(os.getpid())+'.tmp')
    try:
        with open(temp,'wb') as f:np.save(f,data)
        os.replace(temp,path)
    except OSError:
        temp.unlink(missing_ok=True)

def pcm(path,track,cancel,control):
    cmd=[FF,'-nostdin','-loglevel','error','-copyts','-start_at_zero','-i',path,'-map',f'0:a:{track}','-vn','-ac','1','-af','aresample=8000:async=1:first_pts=0','-f','s16le','pipe:1']
    with sp.Popen(cmd,stdout=sp.PIPE,stderr=sp.DEVNULL,creationflags=FLAGS) as p:
        control.proc=p
        try:
            while not cancel.is_set():
                data=p.stdout.read(256000)
                if not data:break
                yield np.frombuffer(data,dtype='<i2')
            if not cancel.is_set() and p.wait():raise ValueError('该音轨不可解码或没有音频')
        finally:
            if p.poll() is None:p.kill()
            control.proc=None

class Control:
    def __init__(self):
        from threading import Event
        self.cancel=Event();self.proc=None
    def stop(self):
        self.cancel.set()
        if self.proc:
            try:self.proc.kill()
            except (OSError,AttributeError):pass

def extract(path,index,fmt):
    ext='.ass' if fmt in ('ass','ssa') else '.srt'
    raw=sp.check_output([FF,'-nostdin','-v','error','-i',path,'-map',f'0:{index}','-f',ext[1:],'-'],creationflags=FLAGS,stderr=sp.PIPE)
    from .storage import parse
    rows,info,queue=parse(raw,ext)
    return dict(rows=rows,info=info,queue=queue,source='')
