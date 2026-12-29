from pathlib import Path
import codecs, json, os, re, shutil, time
from uuid import uuid4
from dataclasses import asdict
from charset_normalizer import from_bytes
from .model import Cue, clock, milliseconds
from .styling import ass_plain, plain_cue, formatted, styled, styled_ass, validate_info, position, position_tag

SUBS=('.srt','.vtt','.ass','.ssa','.txt')
MEDIA=('.mp4','.mkv','.ts','.m2ts','.webm','.mov','.flv','.avi','.mp3','.aac','.wav','.flac','.m4a','.ogg','.m4v','.mts')
ENC=['UTF-8','UTF-8-SIG','GB18030','Shift_JIS','CP932','UTF-16']
MODES=['仅原文','仅译文','原文在上','译文在上']
def decode(data,encoding=None):
    if encoding:return data.decode(encoding),encoding
    for bom,enc in [(codecs.BOM_UTF8,'UTF-8-SIG'),(codecs.BOM_UTF16_LE,'UTF-16'),(codecs.BOM_UTF16_BE,'UTF-16')]:
        if data.startswith(bom):return data.decode(enc),enc
    try:return data.decode('utf8'),'UTF-8'
    except UnicodeError:
        best=from_bytes(data[:100000],cp_isolation=['cp932','gb18030','shift_jis','big5','cp1252']).best()
        if best:return data.decode(best.encoding),best.encoding
        raise ValueError('编码识别失败，请指定编码重新打开')

def parse(data,ext,enc=None):
    text,enc=decode(data,enc)
    info={'ext':ext,'enc':enc,'newline':'\r\n' if '\r\n' in text else '\n'}
    lines=text.replace('\r\n','\n').replace('\r','\n')
    rows=[];queue=[]
    if ext=='.txt':
        queue=[s for s in lines.splitlines() if s.strip()]
    elif ext in ('.ass','.ssa'):
        template=[];events=False
        for line in lines.split('\n'):
            if line.startswith('['):events=line.strip().lower()=='[events]'
            if events and line.lower().startswith('dialogue:'):
                parts=line.split(':',1)[1].split(',',9)
                if len(parts)!=10:raise ValueError('ASS 对白字段不完整')
                a,b=map(milliseconds,parts[1:3])
                rows.append(Cue(a,b,re.sub(r'\\[Nn]','\n',parts[9]),style=parts[3],actor=parts[4],ass=','.join(parts[:9])))
                template.append(None)
            else:template.append(line)
        info['template']=template
    else:
        extra=[]
        for block in re.split(r'\n[ \t]*\n+',lines.strip('\n')):
            ls=block.split('\n')
            k=next((i for i,l in enumerate(ls[:2]) if '-->' in l),-1)
            if k<0:
                if ext=='.vtt':extra.append(block);continue
                if not block.strip():continue
                raise ValueError('无法解析字幕段 '+block[:60])
            a,b=ls[k].split('-->',1)
            rows.append(Cue(milliseconds(a),milliseconds(b.split()[0]),'\n'.join(ls[k+1:]),raw=ls[k]))
        if ext=='.vtt':info['extra']=extra
    if ext!='.txt' and not rows and lines.strip():raise ValueError('没有可读取的对白')
    return tuple(rows),info,tuple(queue)

def read(path,enc=None):
    path=Path(path);data=path.read_bytes()
    if path.suffix.lower()=='.yuisub':
        d=json.loads(data)
        if d.get('format')!=1:raise ValueError('不支持的工程版本')
        validate_info(d.get('info',{}))
        d['rows']=tuple(Cue(**r) for r in d['rows'])
        if len({r.uid for r in d['rows']})!=len(d['rows']):raise ValueError('字幕标识重复')
        return d
    rows,info,queue=parse(data,path.suffix.lower(),enc)
    return dict(rows=rows,info=info,queue=queue,source=str(path))

def header(ssa=False):
    style='[V4 Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, TertiaryColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, AlphaLevel, Encoding\nStyle: Default,Noto Sans CJK SC,54,16777215,65535,0,0,0,0,1,2,1,2,40,40,45,0,1' if ssa else '[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,Noto Sans CJK SC,54,&H00FFFFFF,&H0000FFFF,&H00101010,&H80000000,0,0,0,0,100,100,0,0,1,2,1,2,40,40,45,1'
    return '[Script Info]\nScriptType: '+('v4.00' if ssa else 'v4.00+')+'\nPlayResX: 1920\nPlayResY: 1080\n\n'+style+'\n\n[Events]\nFormat: '+('Marked' if ssa else 'Layer')+', Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text'

def ass_clock(ms):
    cs=max(0,ms)//10
    h,cs=divmod(cs,360000)
    m,cs=divmod(cs,6000)
    s,cs=divmod(cs,100)
    return f'{h}:{m:02}:{s:02}.{cs:02}'

def native_ass(rows,info):
    return info.get('ext')=='.ass' and bool(info.get('template')) and not any(styled(r,info) for r in rows)


def script_size(template):
    dims={}
    for line in template:
        if line is None or line.strip().lower()=='[events]':break
        m=re.match(r'\s*PlayRes([XY])\s*:\s*(\d+)',line,re.I)
        if m:dims[m[1].upper()]=int(m[2])
    x,y=dims.get('X'),dims.get('Y')
    if x and y:return x,y
    if x:return x,1024 if x==1280 else round(x*.75)
    if y:return (1280 if y==1024 else round(y*4/3)),y
    return 384,288


def placed_ass(text,point,size):
    # Only replace positioning tags in override blocks of the affected event.
    def clean(m):
        tags=re.sub(r'\\(?:(?:pos|move)\s*\([^)]*\)|an?\d+)', '',m[1])
        return '{'+tags+'}' if tags else ''
    return position_tag(point,size)+re.sub(r'\{(\\[^}]*)\}',clean,text)


def render(rows,info,ext,mode=0,enc='UTF-8'):
    same=ext==info.get('ext')
    native=ext=='.ass' and native_ass(rows,info)
    if ext=='.ass' and not native and any(formatted(r,info) for r in rows):
        return styled_ass(rows,info,mode).replace('\n',info.get('newline','\n')).encode(enc)
    out=[]
    if ext in ('.ass','.ssa'):
        events=[]
        if native:size=script_size(info['template'])
        # ASS needs at least one centisecond. Do not extend a short cue into the next.
        for i,r in enumerate(rows):
            if r.start//10==r.end//10 and any(r.end<=other.start<(r.start//10+1)*10 for other in rows):
                raise ValueError(f'第 {i+1} 条字幕导出为 ASS/SSA 后会与下一条重叠。请调整时间或选择 SRT/VTT。')
            fields=r.ass.split(',') if r.ass and same else [' Marked=0' if ext=='.ssa' else ' 0','','','','','0','0','0','']
            if any(x in r.style+r.actor for x in [',','\n']):raise ValueError('ASS 样式和说话人不能包含逗号或换行')
            fields[1:5]=[ass_clock(v) for v in (r.start,max(r.start+10,r.end))]+[r.style,r.actor]
            value=plain_cue(r,mode,info)
            if native and value and position(info,r.uid) is not None:
                value=placed_ass(value,position(info,r.uid),size)
            events.append('Dialogue:'+','.join(fields)+','+value.replace('\n',r'\N'))
        if same and info.get('template'):
            tpl=info['template'];last=max((i for i,x in enumerate(tpl) if x is None),default=-1)
            it=iter(events)
            for i,line in enumerate(tpl):
                if line is not None:out.append(line)
                else:
                    v=next(it,None)
                    if v is not None:out.append(v)
                if i==last:out.extend(it)
            if last<0:out.extend(it)
        else:out=[header(ext=='.ssa'),*events]
    else:
        if ext=='.vtt':out.extend([x+'\n' for x in info.get('extra',[]) if x] or ['WEBVTT\n'])
        for i,r in enumerate(rows,1):
            value=plain_cue(r,mode,info)
            if info.get('ext') in ('.ass','.ssa'):value=ass_plain(value)
            if ext=='.txt':out.append(value);continue
            sep=',' if ext=='.srt' else '.'
            stamp=clock(r.start,sep)+' --> '+clock(r.end,sep)
            if same and r.raw:
                a,b=r.raw.split('-->',1)
                if (milliseconds(a),milliseconds(b.split()[0]))==(r.start,r.end):stamp=r.raw
                elif ext=='.vtt' and len(b.split())>1:stamp+=' '+' '.join(b.split()[1:])
            if ext=='.srt':out.append(str(i))
            out.extend([stamp,value,''])
    return '\n'.join(out).replace('\n',info.get('newline','\r\n')).encode(enc)

def atomic(path,data,backup=False):
    path=Path(path)
    # On Windows mkstemp may keep retrying an ACL denial as a name collision.
    tmp=path.with_name('.yui-'+uuid4().hex)
    try:
        path.parent.mkdir(parents=True,exist_ok=True)
        fd=os.open(tmp,os.O_CREAT|os.O_EXCL|os.O_WRONLY|getattr(os,'O_BINARY',0),0o600)
    except PermissionError as exc:
        raise PermissionError(f'无法写入文件夹，请选择有写入权限的目录：{path.parent}') from exc
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        if backup and path.exists():
            shutil.copy2(path,path.with_name(path.name+'.'+str(time.time_ns())+'.bak'))
        os.replace(tmp,path)
    except PermissionError as exc:
        raise PermissionError(f'无法保存 {path.name}，请检查文件是否只读或被占用，或另存到其他文件夹。') from exc
    finally:tmp.unlink(missing_ok=True)

def project(path,state,backup=False):
    if Path(path).suffix.lower()!='.yuisub':raise ValueError('工程扩展名应为 .yuisub')
    atomic(path,json.dumps(dict(state,format=1,rows=[asdict(r) for r in state['rows']]),ensure_ascii=False).encode(),backup)

def export(path,rows,info,mode,enc):
    ext=Path(path).suffix.lower()
    if ext not in SUBS:raise ValueError('请指定正确的字幕扩展名')
    atomic(path,render(rows,info,ext,mode,enc),True)
