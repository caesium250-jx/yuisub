"""FFmpeg runs in a private working directory with a fixed, filter-safe ASS name."""
import os
import re
import subprocess as sp
import tempfile
import time
from contextlib import contextmanager
from fractions import Fraction
from pathlib import Path
from uuid import uuid4

from .audio import FF, FLAGS, Control
from .fonts import ass_filter
from .styling import styled_ass, channels, position_tag
from .storage import render, native_ass, ass_clock

QUALITY=('高画质','均衡','小体积')
CODECS=('H.264','H.265')
ENGINES=('自动检测','CPU','NVIDIA','Intel','AMD')
PREFIX=[FF,'-hide_banner','-nostdin','-loglevel','error']
RESOLUTIONS={480:854,540:960,720:1280,1080:1920,1440:2560,2160:3840}
ASPECTS={'source':'原片比例','16:9':'横屏 16:9','3:2':'横屏 3:2','4:3':'横屏 4:3',
         '1:1':'方形 1:1','4:5':'竖屏 4:5','3:4':'竖屏 3:4','9:16':'竖屏 9:16'}
FITS={'pad':'完整画面 · 补黑边','crop':'居中裁切 · 铺满'}
RATES=('24000/1001','24','25','30000/1001','30','48','50','60000/1001','60')


def canvas_size(aspect,resolution):
    if aspect not in ASPECTS or aspect=='source':raise ValueError('无效的输出画幅')
    short=resolution or 1080
    if short not in RESOLUTIONS:raise ValueError('无效的分辨率')
    x,y=map(int,aspect.split(':'))
    long=2*round(short*max(x,y)/min(x,y)/2)
    return (long,short) if x>=y else (short,long)


def fitted_size(width,height,resolution,aspect='source'):
    """Fit inside a portrait or landscape preset, preserving the picture."""
    if aspect!='source':return canvas_size(aspect,resolution)
    if not resolution:return width+width%2,height+height%2
    wide=RESOLUTIONS[resolution]
    w,h=(wide,resolution) if width>=height else (resolution,wide)
    scale=min(w/width,h/height)
    return tuple(max(2,int(x*scale/2+.5)*2) for x in (width,height))


def recommended_kbps(size,fps,codec,quality):
    # Balanced 1080p30 AVC starts at 8 Mbps. Scale sublinearly with frame rate.
    pixels=size[0]*size[1]
    rate=8000*(pixels/(1920*1080))**.94*(max(12,min(120,fps))/30)**.6
    rate*= (.72 if codec else 1) * (1.5,1,.625)[quality]
    return min(200000,max(300,round(rate/100)*100))


def filters(resolution=None,fps=None,native=False,aspect='source',fit='pad'):
    chain=[]
    if fps:
        fps=str(fps)
        if fps not in RATES:raise ValueError('不支持的帧率')
        chain.append('fps='+fps)
    if aspect!='source':
        if fit not in FITS:raise ValueError('无效的画面适配方式')
        width,height=canvas_size(aspect,resolution)
        # dar includes the decoded pixel aspect, including anamorphic inputs.
        # Composite captions only after fitting to the final, square-pixel canvas.
        op='min' if fit=='pad' else 'max'
        w=f'max(2,2*round({op}({width},{height}*dar)/2))'
        h=f'max(2,2*round({op}({height},{width}/dar)/2))'
        chain.extend([f"scale=w='{w}':h='{h}':flags=lanczos",'setsar=1'])
        if fit=='pad':chain.append(f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black')
        else:chain.append(f'crop={width}:{height}:(iw-ow)/2:(ih-oh)/2')
    elif resolution:
        wide=RESOLUTIONS[resolution]
        # Use decoded display aspect (including auto-rotation and non-square pixels).
        w=f'if(gte(dar,1),min({wide},{resolution}*dar),min({resolution},{wide}*dar))'
        h=f'if(gte(dar,1),min({resolution},{wide}/dar),min({wide},{resolution}/dar))'
        chain.extend([f"scale=w='max(2,2*round(({w})/2))':h='max(2,2*round(({h})/2))':flags=lanczos",
                      'setsar=1'])
    chain.extend([ass_filter(native),'pad=ceil(iw/2)*2:ceil(ih/2)*2'])
    return ','.join(chain)


class Cancelled(Exception):
    pass


def release(action):
    # On Windows a just-terminated encoder can still hold its working directory.
    for delay in (0,.03,.08,.16,.32,.5):
        if delay:time.sleep(delay)
        try:
            action()
            return
        except PermissionError as exc:
            if getattr(exc,'winerror',None) not in (5,32,33):raise
    action()


@contextmanager
def workspace(prefix):
    directory=tempfile.TemporaryDirectory(prefix=prefix)
    try:yield directory.name
    finally:release(directory.cleanup)


def check(control):
    if control.cancel.is_set():raise Cancelled('已取消烧录')


POSITION=re.compile(r'^Dialogue: [^,]*,[^,]*,[^,]*,[^,]*,,0,0,0,,\{\\an5\\pos\(([\d.]+),([\d.]+)\)\}')


def fit_positions(text,aspect,control=None):
    """Measure actual wrapped glyphs on an explicit canvas before clamping centers.

    Only touch YuiSub's own static position tags in the temporary render script.
    The user's coordinates and original ASS event timings stay intact.
    """
    if aspect=='source' or r'\pos(' not in text:return text
    lines=text.splitlines(keepends=True)
    entries=[(i,m) for i,line in enumerate(lines) if (m:=POSITION.match(line))]
    if not entries:return text
    header=text[:text.index('Dialogue:')]
    width,height=canvas_size(aspect,720)
    if height>720:width,height=round(width*360/height)*2,720
    for start in range(0,len(entries),200):
        if control:check(control)
        batch=entries[start:start+200]
        probes=[]
        for j,(i,match) in enumerate(batch):
            fields=lines[i].split(',',9)
            fields[1:3]=[ass_clock(j*1000),ass_clock((j+1)*1000)]
            fields[9]=position_tag((500,500))+lines[i][match.end():]
            probes.append(','.join(fields))
        with workspace('YuiFit-') as tmp:
            (Path(tmp)/'sub.ass').write_text(header+''.join(probes),encoding='utf-8')
            cmd=PREFIX+['-f','lavfi','-i',f'color=black@0:s={width}x{height}:r=1:d={len(probes)},format=rgba',
                        '-vf',ass_filter()+':alpha=1,alphaextract,bbox=min_val=6,metadata=print:file=-',
                        '-f','null','-']
            result=sp.run(cmd,cwd=tmp,capture_output=True,timeout=40,creationflags=FLAGS)
            if result.returncode:raise ValueError('无法检测字幕边界。'+result.stderr.decode(errors='replace')[-300:])
        for item in result.stdout.decode('ascii').split('frame:')[1:]:
            j=int(item.split()[0])
            box=dict(re.findall(r'lavfi\.bbox\.(\w+)=(\d+)',item))
            if 'x1' not in box:continue
            i,match=batch[j]
            point=[]
            for axis,extent,value,base in [('x',width,match[1],1920),('y',height,match[2],1080)]:
                lo=(extent/2-int(box[axis+'1'])+3)/extent
                hi=(extent*1.5-int(box[axis+'2'])-4)/extent
                frac=min(hi,max(lo,float(value)/base)) if lo<=hi else .5
                point.append(round(frac*1000))
            lines[i]=lines[i][:lines[i].index('{')]+position_tag(point)+lines[i][match.end():]
    return ''.join(lines)


def script(rows,info,mode,aspect='source',control=None):
    if not any(channels(row,mode) for row in rows):
        raise ValueError('所选字幕内容为空，请检查原文和译文。')
    if native_ass(rows,info):
        return render(rows,info,'.ass',mode)
    return fit_positions(styled_ass(rows,info,mode),aspect,control).encode('utf-8')


def image_bytes(ass,args,timeout=25):
    with workspace('YuiPreview-') as tmp:
        (Path(tmp)/'sub.ass').write_bytes(ass)
        result=sp.run(PREFIX+args,cwd=tmp,capture_output=True,timeout=timeout,creationflags=FLAGS)
        if result.returncode or not result.stdout:
            raise ValueError(result.stderr.decode(errors='replace')[-600:] or '没有可用的视频帧，请调整播放位置。')
        return result.stdout


def overlay(script_text,width,height,native=False,aspect='source'):
    if not native:script_text=fit_positions(script_text,aspect)
    return image_bytes(script_text.encode('utf-8'),[
        '-f','lavfi','-i',f'color=black@0:s={width}x{height}:r=1:d=1,format=rgba',
        '-vf',ass_filter(native)+':alpha=1','-frames:v','1','-pix_fmt','rgba','-f','rawvideo','pipe:1'])


def frame(media,rows,info,mode,ms,resolution=None,fps=None,*,aspect='source',fit='pad'):
    # Keep the previous input frame available for the fps filter. Seeking
    # directly to the desired output time can select the next source frame.
    seconds=Fraction(max(0,int(ms)),1000)
    seek=max(0.,float(seconds)-.5)
    chain=[f'setpts=PTS+round({seek:.6f}/TB)']
    if fps:
        if str(fps) not in RATES:raise ValueError('不支持的帧率')
        rate=Fraction(str(fps))
        chain.extend(['fps='+str(fps),f'trim=start_pts={round(seconds*rate)}'])
    else:
        chain.append(f'trim=start={max(0.,float(seconds)-.0005):.6f}')
    chain.extend([filters(resolution,native=native_ass(rows,info),aspect=aspect,fit=fit),'setpts=PTS-STARTPTS'])
    return image_bytes(script(rows,info,mode,aspect),[
        '-ss',f'{seek:.6f}','-i',str(Path(media).resolve()),'-map','0:V:0',
        '-vf',','.join(chain),
        '-frames:v','1','-c:v','png','-f','image2pipe','pipe:1'])


def codec_args(codec,engine,quality,bitrate=None):
    base='hevc' if codec else 'h264'
    if bitrate is not None:
        if type(bitrate) is not int or not 100<=bitrate<=200000:
            raise ValueError('目标码率应在 100 至 200000 kbps 之间。')
        encoder={1:'libx265' if codec else 'libx264',2:base+'_nvenc',
                 3:base+'_qsv',4:base+'_amf'}[engine]
        opts=['-c:v',encoder]
        if engine==2:opts+=['-preset','p4','-rc','vbr']
        if engine==4:opts+=['-rc','vbr_peak']
        if engine==1 and codec:opts+=['-x265-params','log-level=error']
        return opts+['-b:v',f'{bitrate}k','-maxrate',f'{bitrate*3//2}k','-bufsize',f'{bitrate*2}k']
    q=str((17,21,26)[quality])
    if engine==1:
        options=['-c:v','libx265' if codec else 'libx264','-preset','medium','-crf',q]
        if codec:options+=['-x265-params','log-level=error']
    elif engine==2:
        options=['-c:v',base+'_nvenc','-preset','p4','-rc','vbr','-cq',q,'-b:v','0']
    elif engine==3:
        options=['-c:v',base+'_qsv','-global_quality',q]
    else:
        options=['-c:v',base+'_amf','-rc','cqp','-qp_i',q,'-qp_p',q]
    return options


def available(codec,engine,quality,control,bitrate=None):
    check(control)
    cmd=PREFIX+['-f','lavfi','-i','color=s=640x360:r=25','-frames:v','2']
    cmd+=codec_args(codec,engine,quality,bitrate)+['-f','null','-']
    try:
        with sp.Popen(cmd,stdout=sp.DEVNULL,stderr=sp.DEVNULL,creationflags=FLAGS) as proc:
            control.proc=proc
            if control.cancel.is_set():proc.kill()
            try:return proc.wait(timeout=7)==0
            except sp.TimeoutExpired:
                proc.kill()
                return False
    finally:control.proc=None


def encode(cmd,tmp,control,duration,progress,engine):
    with tempfile.TemporaryFile(dir=tmp) as log:
        with sp.Popen(cmd,cwd=tmp,stdout=sp.PIPE,stderr=log,creationflags=FLAGS) as proc:
            control.proc=proc
            started=time.monotonic()
            try:
                if control.cancel.is_set():proc.kill()
                for line in proc.stdout:
                    check(control)
                    if line.startswith(b'out_time_us='):
                        raw=line.partition(b'=')[2].strip()
                        if not raw.isdigit():continue
                        ratio=min(.999,int(raw)/(1000*max(1,duration)))
                        eta=int((time.monotonic()-started)*(1-ratio)/ratio) if ratio>.001 else None
                        progress(int(ratio*100),ENGINES[engine],eta)
                code=proc.wait()
            finally:
                if proc.poll() is None:proc.kill()
                control.proc=None
        check(control)
        if code:
            log.seek(0)
            raise RuntimeError(log.read().decode(errors='replace')[-800:] or '视频编码失败')


def burn(media,target,rows,info,mode,duration,codec=0,quality=1,engine=0,control=None,progress=None,
         *,resolution=None,fps=None,bitrate=None,aspect='source',fit='pad'):
    control=control or Control()
    progress=progress or (lambda *args:None)
    check(control)
    media=Path(media).resolve(strict=True)
    target=Path(target).absolute()
    if target.suffix.lower()!='.mp4' or not target.parent.is_dir():
        raise ValueError('请选择已有文件夹中的 MP4 文件。')
    if target.exists() or target.is_symlink() or target.resolve()==media:
        raise FileExistsError('目标文件已存在，请换一个文件名。不会覆盖原视频。')
    temp=target.with_name('.yuisub-'+uuid4().hex+'.mp4')
    try:
        with workspace('YuiBurn-') as tmp:
            (Path(tmp)/'sub.ass').write_bytes(script(rows,info,mode,aspect,control))
            selected=engine
            if not engine:
                progress(0,'检测硬件编码',None)
                selected=next((k for k in (2,3,4) if available(codec,k,quality,control,bitrate)),1)
            for current in ([selected,1] if not engine and selected!=1 else [selected]):
                check(control)
                progress(0,ENGINES[current],None)
                cmd=PREFIX+['-n','-progress','pipe:1','-nostats','-i',str(media),'-map','0:V:0','-map','0:a:0?',
                            '-vf',filters(resolution,fps,native_ass(rows,info),aspect,fit),'-pix_fmt','yuv420p',
                            '-fps_mode','cfr' if fps else 'passthrough',*codec_args(codec,current,quality,bitrate),
                            '-c:a','aac','-b:a','192k','-movflags','+faststart']
                if codec:cmd+=['-tag:v','hvc1']
                try:
                    encode(cmd+[str(temp)],tmp,control,duration,progress,current)
                    break
                except RuntimeError:
                    if engine or current==1:raise
                    release(lambda:temp.unlink(missing_ok=True))
                    progress(0,'硬件不可用，改用 CPU',None)
            check(control)
            if not temp.is_file() or temp.stat().st_size==0:raise RuntimeError('未生成视频')
        # Windows rename refuses to replace a file created during encoding.
        check(control)
        if os.name=='nt':temp.rename(target)
        else:os.link(temp,target)
        return str(target)
    finally:
        release(lambda:temp.unlink(missing_ok=True))

