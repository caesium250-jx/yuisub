"""Shared subtitle profiles, inline grammar and ASS projection."""
import re
from functools import lru_cache
from .fonts import JP, SC

FACE = dict(font=SC, size=56, bold=True, italic=False, underline=False,
            strike=False, color='#FFFFFF', opacity=100, spacing=0, outline=3,
            edge='#10131B', edge_opacity=100, shadow='#000000', shadow_opacity=60,
            dx=2, dy=3)
ORIGINAL = dict(FACE, font=JP)
DEFAULT = dict(src=dict(ORIGINAL, size=48, bold=False), dst=dict(FACE,bold=False), align=2, margin=52,
               gap=6, box=False, background='#101820', box_opacity=70)
PRESETS = {
    '经典双语': DEFAULT,
    '综艺亮黄': dict(DEFAULT, src=dict(ORIGINAL, size=54, outline=5),
                   dst=dict(FACE, size=66, color='#FFE361', outline=6, edge='#231735', dx=4, dy=5)),
    '电影白字': dict(DEFAULT, src=dict(ORIGINAL, size=44, bold=False, outline=2),
                   dst=dict(FACE, size=50, bold=False, outline=2), margin=72, gap=3),
    '深色底框': dict(DEFAULT, box=True, src=dict(ORIGINAL, size=48, outline=0),
                   dst=dict(FACE, outline=0, color='#99F3E6')),
    '旁白 · 左上': dict(DEFAULT, align=7, src=dict(ORIGINAL, size=46),
                      dst=dict(FACE, size=50, color='#BDE9FF')),
}
LIMITS = dict(size=(10,240), spacing=(-5,30), outline=(0,24), dx=(-40,40),
              dy=(-40,40), align=(1,9), margin=(0,450), gap=(0,100))
COLOR = re.compile(r'#[a-fA-F0-9]{6}')
FONT = re.compile(r'[^,{}\\\[\]\x00-\x1f]{1,100}')


def validate(data, defaults=DEFAULT):
    if not isinstance(data,dict):
        raise ValueError('样式格式不正确')
    result={}
    for key, default in defaults.items():
        value=data.get(key,default)
        if type(value) is not type(default):
            raise ValueError('样式参数类型错误：'+key)
        if isinstance(default,dict):
            value=validate(value,default)
        elif type(default) is int:
            low,high=LIMITS.get(key,(0,100))
            if not low<=value<=high:
                raise ValueError('样式参数超出范围：'+key)
        elif isinstance(default,str):
            if not (FONT if key=='font' else COLOR).fullmatch(value) or not value.strip():
                raise ValueError('字体或颜色无效：'+value[:30])
        result[key]=value
    return result


def validate_info(info):
    if 'positions' in info:
        cfg=info['positions']
        if not isinstance(cfg,dict) or not isinstance(cfg.get('overrides',{}),dict):
            raise ValueError('工程字幕位置损坏')
        if 'base' in cfg:check_position(cfg['base'])
        for point in cfg.get('overrides',{}).values():check_position(point)
    if 'presentation' not in info:return
    cfg=info['presentation']
    if not isinstance(cfg,dict) or not isinstance(cfg.get('overrides',{}),dict):
        raise ValueError('工程样式损坏')
    if 'base' in cfg:cfg['base']=validate(cfg['base'])
    cfg['overrides']={k:validate(v) for k,v in cfg.get('overrides',{}).items()}


def profile(info,uid=''):
    cfg=info.get('presentation',{})
    return cfg.get('overrides',{}).get(uid,cfg.get('base',DEFAULT))


def check_position(point):
    if not (isinstance(point,(tuple,list)) and len(point)==2 and
            all(type(v) is int and 0<=v<=1000 for v in point)):
        raise ValueError('字幕位置必须在画面内')


def position(info,uid=''):
    """Center of the bilingual block, in thousandths of the video rectangle."""
    cfg=info.get('positions',{})
    return cfg.get('overrides',{}).get(uid,cfg.get('base'))


def apply_position(info,point,uids=None,replace_all=False):
    if point is not None:check_position(point)
    result=dict(info)
    cfg=dict(result.pop('positions',{}))
    overrides=dict(cfg.pop('overrides',{}))
    if uids is None:
        if replace_all:overrides.clear()
        if point is None:cfg.pop('base',None)
        else:cfg['base']=list(point)
    else:
        for uid in uids:
            if point is None:overrides.pop(uid,None)
            else:overrides[uid]=list(point)
    if overrides:cfg['overrides']=overrides
    if cfg:result['positions']=cfg
    return result


def position_tag(point,size=(1920,1080)):
    x,y=(f'{v*s/1000:.3f}'.rstrip('0').rstrip('.') for v,s in zip(point,size))
    return rf'{{\an5\pos({x},{y})}}'


def markdown(info):
    return info.get('markdown',info.get('ext') not in ('.ass','.ssa'))


def apply_style(info,style,uids=None):
    """Copy on write so undo snapshots and in-flight exports remain immutable."""
    cfg=dict(info.get('presentation',{}))
    overrides=dict(cfg.get('overrides',{}))
    if uids is None:
        cfg={'base':validate(style),'overrides':{}}
    else:
        selection=validate(style) if style is not None else None
        for uid in uids:
            if style is None:overrides.pop(uid,None)
            else:overrides[uid]=selection
        cfg['overrides']=overrides
    result=dict(info,presentation=cfg)
    if not cfg.get('overrides') and not cfg.get('base'):
        result.pop('presentation')
    return result


FLAGS={'***':('bold','italic'),'**':('bold',),'*':('italic',),'~~':('strike',),'++':('underline',)}
POS={'top':8,'middle':5,'bottom':2,'left':1,'right':3,'center':2}
TOKEN=re.compile(r'\\[\\*~+\x60\[\]]|\x60[^\x60\n]+\x60|\*{1,3}|~~|\+\+|'
                 r'\[(?:br|top|middle|bottom|left|right|center|/?u|'
                 r'/(?:color|size|font)|color=#[\da-fA-F]{6}|size=\d{1,3}|font=[^\\,{}\[\]\x00-\x1f]{1,100})\]')


@lru_cache(maxsize=1024)
def parse_inline(value,enabled=True):
    """Return styled runs. Keep unpaired delimiters literal."""
    if not enabled:return ((value,{}),),None
    parts=[]
    stack=[]
    attrs={}
    position=None
    def add(text):
        if text:parts.append((text,attrs))
    cursor=0
    for match in TOKEN.finditer(value):
        add(value[cursor:match.start()])
        cursor=match.end()
        token=match.group()
        if token.startswith('\\'):
            add(token[1:])
            continue
        if token.startswith(chr(96)):
            add(token[1:-1])
            continue
        if token=='[br]':
            add('\n')
            continue
        body=token[1:-1]
        if body in POS:
            position=POS[body]
            continue
        if token in FLAGS:
            key=token
            change={k:True for k in FLAGS[key]}
            closing=bool(stack and stack[-1][0]==key)
            if not closing and (cursor==len(value) or value[cursor].isspace()):
                add(token)
                continue
        else:
            key,_,arg=body.lstrip('/').partition('=')
            closing=body.startswith('/')
            change={'underline':True} if key=='u' else {key:arg}
            if not closing and key=='size':
                if not 10<=int(arg)<=240:
                    add(token)
                    continue
                change={'size':int(arg)}
        if closing:
            if stack and stack[-1][0]==key:
                _,index,attrs=stack.pop()
                parts[index]=('',{})
            else:add(token)
        else:
            stack.append((key,len(parts),attrs))
            add(token)
            attrs={**attrs,**change}
    add(value[cursor:])
    if stack:
        index=stack[0][1]
        parts[index:]=[(s,{}) for s,_ in parts[index:]]
    return tuple((s,a) for s,a in parts if s),position


def plain(value,enabled=True):
    return ''.join(t for t,_ in parse_inline(value,enabled)[0])


def ass_plain(value):
    # Remove the invisible spacer before stripping the formatting it depends on.
    value=re.sub(r'\n\{\\fs\d+\\bord0\\shad0\\alpha&HFF&\}\\h\n','\n',value)
    value=re.sub(r'\{\\[^}]*\}','',value)
    return (value.replace(r'\h','\u00a0').replace(r'\{','{')
            .replace(r'\}','}').replace('\\\u200b','\\'))


def plain_cue(row,mode,info):
    if not markdown(info):return row.text(mode)
    return '\n'.join(plain(s) for _,s in channels(row,mode,keep_spaces=True))


def formatted(row,info):
    return position(info,row.uid) is not None or styled(row,info)


def styled(row,info):
    cfg=info.get('presentation',{})
    if 'base' in cfg or row.uid in cfg.get('overrides',{}):return True
    return markdown(info) and any(plain(s)!=s for s in (row.src,row.dst))


def channels(row,mode,keep_spaces=False):
    order=(('src',),('dst',),('src','dst'),('dst','src'))[mode]
    return [(key,getattr(row,key)) for key in order if getattr(row,key) and (keep_spaces or getattr(row,key).strip())]


def bgr(color):
    return color[5:7]+color[3:5]+color[1:3]


def ass_color(color,opacity):
    return f'&H{round(255*(100-opacity)/100):02X}'+bgr(color)


def style_line(name,face,style):
    box=style['box']
    back=ass_color(style['background'],style['box_opacity']) if box else ass_color(face['shadow'],face['shadow_opacity'])
    fields=[name,face['font'],face['size'],ass_color(face['color'],face['opacity']),
            '&H000000FF',ass_color(face['edge'],face['edge_opacity']),back,
            *(-int(face[k]) for k in ('bold','italic','underline','strike')),
            100,100,face['spacing'],0,4 if box else 1,face['outline'],8 if box else 0,
            style['align'],48,48,style['margin'],1]
    return 'Style: '+','.join(map(str,fields))


def escape_ass(text):
    return (text.replace('\\','\\\u200b').replace('{','\\{').replace('}','\\}')
            .replace('\r','').replace('\n',r'\N'))


def event_text(row,mode,style,names,enabled,native=False,point=None):
    lines=[]
    align=style['align']
    for key,value in channels(row,mode):
        if native:value=ass_plain(value)
        runs,position=parse_inline(value,enabled)
        if position:align=position
        face=style[key]
        line=[]
        for text,marks in runs:
            tags=r'\r'+names[key]
            if not style['box']:
                tags+=rf"\xshad{face['dx']}\yshad{face['dy']}"
            for prop,tag in [('bold','b'),('italic','i'),('strike','s'),('underline','u')]:
                if marks.get(prop):tags+='\\'+tag+'1'
            if 'color' in marks:tags+=r'\1c&H'+bgr(marks['color'])+'&'
            if 'size' in marks:tags+=r'\fs'+str(marks['size'])
            if 'font' in marks:tags+=r'\fn'+marks['font']
            line.append('{'+tags+'}'+escape_ass(text))
        if line:lines.append(''.join(line))
    if not lines:return ''
    gap=style['gap']
    join=rf'\N{{\fs{gap}\bord0\shad0\alpha&HFF&}}\h\N' if gap else r'\N'
    anchor=position_tag(point) if point is not None else rf'{{\an{align}}}'
    return anchor+join.join(lines)


def styled_ass(rows,info,mode,scale=1.0):
    from .storage import header,ass_clock
    title=header().split('Style: Default')[0].replace('[V4+ Styles]', 'ScaledBorderAndShadow: yes\nWrapStyle: 0\n\n[V4+ Styles]')
    styles=[]
    names_by_style={}
    events=[]
    for i,row in enumerate(rows):
        used=channels(row,mode)
        if not used:continue
        if row.start//10==row.end//10 and any(row.end<=r.start<(row.start//10+1)*10 for r in rows):
            raise ValueError(f'第 {i+1} 条字幕导出为 ASS 后会与下一条重叠，请先调整时间。')
        style=profile(info,row.uid)
        ident=(tuple(style['src'].items()),tuple(style['dst'].items()),
               tuple((k,v) for k,v in style.items() if k not in ('src','dst')))
        if ident not in names_by_style:
            names={}
            for key in ('src','dst'):
                name=f'Yui{len(styles)+1}_{key}'
                face=style[key]
                if scale!=1:face=dict(face,size=round(face['size']*scale))
                styles.append(style_line(name,face,style))
                names[key]=name
            names_by_style[ident]=names
        names=names_by_style[ident]
        text=event_text(row,mode,style,names,markdown(info),info.get('ext') in ('.ass','.ssa'),position(info,row.uid))
        if not text:continue
        begin=ass_clock(row.start)
        end=ass_clock(max(row.end,row.start+10))
        events.append(f'Dialogue: 0,{begin},{end},{names[used[0][0]]},,0,0,0,,{text}')
    if not events:raise ValueError('所选字幕内容为空，请检查原文和译文。')
    return title+'\n'.join(styles)+'\n\n[Events]\n'+header().split('[Events]\n')[1]+'\n'+'\n'.join(events)+'\n'

