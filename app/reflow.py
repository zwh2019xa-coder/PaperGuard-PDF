"""Repair isolated, mis-segmented paragraphs in text-only columns.
Keep table and reference overlays separate. Use the source, never OCR the translation.
"""
import re
from collections import Counter, defaultdict
import pymupdf as pdf
from structure import norm, line_text, joinlines

WORD_NUMBERS={'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,
              'eight':8,'nine':9,'ten':10,'twice':2,'thrice':3,'triplicate':3,'duplicate':2}

def numbers_match(source,target):
    def digits(s):
        from scientific import numbers
        return numbers(s)
    a,b=digits(source),digits(target)
    if a==b:return True
    if a-b:return False
    # Never excuse a dropped digit. Only additional standalone counts with
    # an explicit English equivalent and a Chinese measure word are allowed.
    words=Counter(str(WORD_NUMBERS[w]) for w in re.findall(r'\b[a-z]+\b',source.lower())
                  if w in WORD_NUMBERS)
    counts=Counter(re.findall(r'(?<![a-zA-Z0-9.])(\d+)\s*(?=[次个种名例组份项只天周年月小时条对台张轮])',target))
    extra=b-a
    return not (extra-words or extra-counts)

def exponent_hints(lines):
    # NFKC would otherwise turn a publisher's Unicode 10⁶ into 106.
    original=' '.join(''.join(sp['text'] for sp in l['spans']) for l in lines)
    return [norm(v) for v in re.findall(r'(?<!\d)10([⁰¹²³⁴⁵⁶⁷⁸⁹]+)',original)]

def read_line(line):
    out=''
    for sp in line['spans']:
        text=sp['text']
        if sp['flags']&1 and text.strip():
            if re.fullmatch(r'[−+-]?\d+',text) and (out.endswith('10') or out.endswith(('mm','μm','cm'))):
                text='^'+text
            elif re.fullmatch(r'\d{2,3}',text):
                text='['+text+']'
        out+=text
    return norm(out)

def heading(lines,r):
    h=line_text(lines[0])
    x,y,right,_=lines[0]['bbox']
    left,top,*_=lines[1]['bbox']
    return (7<len(h)<65 and right<r.x1-24 and not h.isupper() and
            not h.endswith(('.',',',':',';','-')) and top>y+5 and abs(left-x)<6)

def protect(text):
    saved={}
    def token(m):
        name='{v%d}'%(len(saved)+1)
        saved[name]=m.group(0)
        return name
    text=re.sub(r'(?<=/)\s+(?=[a-z])','',text)
    text=re.sub(r'Δ[\w]+\s*=\s*[^()]{1,42}(?=\))|[−±+-]?\d+\.\d+%?|\[\d+(?:[–,]\d+)*\]|\b10\^[−+-]?\d+',token,text)
    return text,saved

def plan_regions(src,raw,items,zones,whole):
    regions=defaultdict(list)
    with pdf.open(src) as orig,pdf.open(raw) as translated:
        import font_guard
        font_guard.repair(orig,{})
        if len(translated)+len(whole)!=len(orig):raise ValueError('排版校验页数异常。')
        k=0
        for i,p in enumerate(orig):
            if i in whole:continue
            zh=translated[k]
            k+=1
            if p.rotation or p.rect!=zh.rect:continue
            exclude=[pdf.Rect(o['rect']) for o in items.get(i,[])]+list(zones.get(i,[]))
            blocks=p.get_text('dict',flags=0)['blocks']
            qlines=[line for b in zh.get_text('dict',flags=0)['blocks'] for line in b['lines']]
            seen=set()
            for j,block in enumerate(blocks):
                lines=list(block['lines'])
                r=pdf.Rect(block['bbox'])
                if (j in seen or len(lines)<3 or not 160<=r.width<=p.rect.width*.5
                    or r.height<26 or r.y0<47 or any(l['dir']!=(1.,0.) for l in lines)):continue
                short=heading(lines,r)
                count=sum(1 for l in qlines if r.x0-1<(l['bbox'][0]+l['bbox'][2])/2<r.x1+1
                          and r.y0+3<=l['bbox'][1]<r.y0+16.5 and line_text(l).strip('，, '))
                # A compound number followed by a period and a superscript
                # citation is not a decimal (e.g. "27." + raised "51").
                en=' '.join(map(read_line,lines))
                if not (short and count>=2):
                    numbers=re.findall(r'(?<!\d)\d+\.\d+\b',en)
                    if not numbers:continue
                    actual=zh.get_text(clip=r+(-4,-4,7,1))
                    if all(n in actual for n in numbers):continue
                if short and not re.search(r'[.!?:][\d,–]*$',line_text(lines[-1])) and j+1<len(blocks):
                    nxt=blocks[j+1]
                    ext=pdf.Rect(nxt['bbox'])
                    if (-1<=ext.y0-r.y1<=3 and abs(r.x0-ext.x0)<5 and abs(r.x1-ext.x1)<5
                        and len(nxt['lines'])>1 and not heading(nxt['lines'],ext)):
                        r|=ext
                        lines+=nxt['lines']
                        seen.add(j+1)
                # No erasure at the edge of a different column, caption, table or bibliography.
                erase=r+(-4,.55,6,-3.5)
                if any(erase.intersects(v) for v in exclude):continue
                if any((erase & pdf.Rect(other['bbox'])).get_area()>6 for idx,other in enumerate(blocks)
                       if idx!=j and idx not in seen):continue
                parts=[]
                if short:
                    parts.append((pdf.Rect(r.x0,r.y0,r.x1,r.y0+10),True,read_line(lines.pop(0))))
                body=joinlines([read_line(l) for l in lines])
                parts.append((r+(0,10 if short else 0,0,0),False,body))
                boxes=[]
                for rect,bold,text in parts:
                    prompt,tokens=protect(text)
                    boxes.append(dict(rect=rect,kind='reflow',size=8.9 if bold else 8.55,bold=bold,
                                      exponents=[] if bold else exponent_hints(lines),
                                      color=0x181818,text=prompt,tokens=tokens))
                regions[i].append((erase,boxes))
                exclude.append(erase)
    return regions

def restore(box,value):
    text=box['text']
    # A short heading can legitimately contract to two CJK characters.
    if not value.strip() or (len(value)<.14*len(text) and not
        (len(text)<=32 and len(re.findall(r'[\u3400-\u9fff]',value))>=2)):return None
    if re.search('…|⋯|[.]{3}',value) and not re.search('…|⋯|[.]{3}',text):return None
    if Counter(re.findall(r'\{v\d+\}',value))!=Counter(box['tokens'].keys()):return None
    for key,raw in box['tokens'].items():
        value=value.replace(key,raw)
        text=text.replace(key,raw)
    if not numbers_match(text,value):return None
    from scientific import lost_sign,comparisons
    if lost_sign(text,value) or comparisons(text)!=comparisons(value):return None
    for exp,count in Counter(box.get('exponents',())).items():
        pattern=r'(?<!\d)10'+exp+r'(?!\d)'
        if len(re.findall(pattern,text))!=count or len(re.findall(pattern,value))!=count:return None
        value=re.sub(pattern,'10^'+exp,value)
    # Keep full-width punctuation for line breaking and preserve unit exponents.
    value=re.sub(r'(?<=[μmc]m)\^2\b','²',value)
    return re.sub(r'\s+',' ',value.strip())

def resolve(regions,invoke,cache,read_cache,info,record,status,offline=False):
    segments=list(dict.fromkeys(box['text'] for row in regions.values() for _,boxes in row for box in boxes))
    if not segments:return {}
    import parallel
    parts=[segments] if len(segments)<=90 and sum(map(len,segments))<=21000 else parallel.plan(segments)
    status(f'局部修复 {sum(map(len,regions.values()))} 处小标题碎片或小数错位')
    values={}
    for n,part in enumerate(parts,1):
        key=['#column-v1',*part]
        vals=cache.get(key) if read_cache else None
        fetched=False
        if not vals or len(vals)!=len(part):
            if read_cache:
                for text in part:
                    v=cache.get(['#layout-fragment-v1',text])
                    if isinstance(v,str):values[text]=v
            part=[t for t in part if t not in values]
            if offline or not part:continue
            key=['#column-v1',*part]
            m=dict(batch='layout-'+str(n),attempt=1,segments=len(part))
            info['calls'].append(m)
            try:
                vals=invoke(part,m)
                if not vals or len(vals)!=len(part) or not all(isinstance(v,str) for v in vals):
                    raise parallel.InvalidSegments('局部排版返回的片段不完整')
                cache.save(key,vals)
                fetched=True
                m['status']='ok'
            except (parallel.SlowDown,parallel.InvalidSegments,RuntimeError):
                m['status']='review'
                continue
            finally:record()
        values.update(zip(part,vals))
        if fetched:
            for t,v in zip(part,vals):
                if isinstance(v,str):cache.save(['#layout-fragment-v1',t],v)
    accepted=defaultdict(list)
    skipped=[]
    for i,row in regions.items():
        for erase,boxes in row:
            for box in boxes:
                box['value']=restore(box,values.get(box['text'],''))
                if not box['value'] and read_cache:
                    other=cache.get(['#layout-fragment-v1',box['text']])
                    if isinstance(other,str):box['value']=restore(box,other)
            if all(b['value'] for b in boxes):
                accepted[i].append((erase,boxes))
            else:skipped.append([i+1,round(erase.y0),round(erase.x0)])
    info['reflow_review']=skipped
    info['reflow_regions']={i+1:len(row) for i,row in accepted.items()}
    return accepted
