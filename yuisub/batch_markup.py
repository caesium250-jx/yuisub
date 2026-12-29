"""Batch subtitle markup, with text and existing inline attributes preserved."""
import re

from .styling import COLOR, FONT, POS, parse_inline


FLAGS=('bold','italic','underline','strike')
FIELDS=(*FLAGS,'color','size','font')


def _wrap(text,marks):
    core=text.strip()
    if not core:return text
    pos=text.index(core)
    stars='*'*(2*bool(marks.get('bold'))+bool(marks.get('italic')))
    core=stars+core+stars
    for key,token in [('strike','~~'),('underline','++')]:
        if marks.get(key):core=token+core+token
    for key in ('color','size','font'):
        if key in marks:core=f'[{key}={marks[key]}]{core}[/{key}]'
    return text[:pos]+core+text[len(text.rstrip()):]


def _signature(runs):
    # Delimiters must sit inside outer whitespace. Compare the complete visible
    # text separately, then check every non-space character's effective marks.
    text=[]
    spans=[]
    for part,attrs in runs:
        text.append(part)
        count=len(part)-sum(c.isspace() for c in part)
        if not count:continue
        if spans and spans[-1][1]==attrs:spans[-1]=(spans[-1][0]+count,attrs)
        else:spans.append((count,attrs))
    return ''.join(text),spans


def format_inline(value,marks,remove=False):
    """Apply a set of attributes to a field or remove just those attributes."""
    if not marks or not value.strip():return value
    if not marks.keys()<=set(FIELDS):raise ValueError('未知的字幕标记')
    if not remove:
        if 'color' in marks and not COLOR.fullmatch(marks['color']):raise ValueError('颜色格式无效')
        if 'font' in marks and not FONT.fullmatch(marks['font']):raise ValueError('字体名无法写入字幕标记')
        if 'size' in marks and not 10<=marks['size']<=240:raise ValueError('字号范围为 10 至 240')
    runs,where=parse_inline(value)
    updated=[]
    for text,attrs in runs:
        merged={k:v for k,v in attrs.items() if k not in marks} if remove else {**attrs,**marks}
        if updated and updated[-1][1]==merged:updated[-1][0]+=text
        else:updated.append([text,merged])
    expected=_signature(updated)
    if not expected[1] or _signature(runs)==expected:return value

    def matches(candidate):
        result,anchor=parse_inline(candidate)
        return anchor==where and _signature(result)==expected

    # Keep the original spelling of escapes, explicit breaks and nested tags
    # whenever wrapping the whole field gives exactly the requested formatting.
    if not remove:
        additions={k:v for k,v in marks.items() if any(a.get(k)!=v for t,a in runs if t.strip())}
        if not any(additions.keys() & a.keys() for _,a in runs):
            candidate=_wrap(value,additions)
            if matches(candidate):return candidate

    # Partial and conflicting marks need re-grouping. Re-escape literal syntax
    # before writing the new runs, so clearing a style cannot activate literals.
    prefix=next((f'[{tag}]' for tag,align in POS.items() if align==where),'')
    for escape in (False,True):
        parts=[]
        for text,attrs in updated:
            if escape:text=re.sub(r'([\\*~+`\[\]])',r'\\\1',text)
            if '[br]' in value and '\n' not in value:text=text.replace('\n','[br]')
            parts.append(_wrap(text,attrs))
        candidate=prefix+''.join(parts)
        if matches(candidate):return candidate
        # Separate only star sequences that the parser joins into one token.
        separated=[]
        for part in parts:
            if separated and separated[-1].endswith('*') and part.startswith('*'):separated.append('[u][/u]')
            separated.append(part)
        if len(separated)!=len(parts):
            candidate=prefix+''.join(separated)
            if matches(candidate):return candidate
    raise ValueError('含有无法安全合并的标记，请单独检查。')


def format_cue(cue,targets,marks,remove=False):
    if cue.locked:return cue
    changes={}
    for key in targets:
        raw=getattr(cue,key)
        if raw.strip():
            result=format_inline(raw,marks,remove)
            if result!=raw:changes[key]=result
    return cue.changed(**changes) if changes else cue
