"""Independent geometry check for double-column PDFs.

Only edit isolated text in intact source columns. Protect figures, other
columns and bibliographies even when the caption spans several columns.
"""
import re
from collections import defaultdict
import pymupdf as pdf
from structure import line_text,joinlines
from reflow import read_line,protect,restore,exponent_hints,numbers_match

def rows(page):
    return [l for z in page.get_text('dict',flags=0)['blocks'] for l in z.get('lines',())
            if l['dir'][0]>.995 and line_text(l)]

def collision(lines):
    glyphs=[]
    for l in lines:
        for s in l['spans']:
            if s['size']<4:continue
            for c in s.get('chars',()):
                if c['c'].isalnum() and c['bbox'][2]-c['bbox'][0]>.45:
                    glyphs.append((c['origin'][1],c['bbox'][0],c['bbox'][2],s['size']))
    glyphs.sort()
    marks=[]
    for i,(y,x,x1,size) in enumerate(glyphs):
        for j in range(i+1,len(glyphs)):
            by,bx,end,bs=glyphs[j]
            if by-y>=.67*size:break
            if by-y<.67*bs and min(x1,end)-max(x,bx)>.34*min(x1-x,end-bx):
                if marks and y-marks[-1][0]<6:return True
                marks.append((y,x))
    return False

def centre(l):
    a,b,c,d=l['bbox']
    return pdf.Point((a+c)/2,(b+d)/2)

def title_size(ls,r):
    if len(ls)<2:return False
    h=line_text(ls[0])
    x,y,right,_=ls[0]['bbox']
    u,v,*_=ls[1]['bbox']
    return (3<=len(h)<=88 and re.match('[A-Z]',h) and
            not h.endswith(('.',',',':',';','-')) and
            r.x1-right>10 and abs(x-u)<6 and 5<v-y<20)

def part(r,lines,bold=False):
    text=joinlines(list(map(read_line,lines)))
    s,tokens=protect(text)
    size=min(9,max(7,lines[0]['spans'][0]['size']))
    return dict(rect=r,kind='reflow',size=size if bold else min(8.55,size),bold=bold,
                color=0x181818,text=s,tokens=tokens,exponents=exponent_hints(lines))

def entry(i,r,ls):
    boxes=[]
    if title_size(ls,r) and r.height>=25:
        header=part(pdf.Rect(r.x0,r.y0,r.x1,r.y0+10.7),ls[:1],True)
        # A smaller body may shrink further when several names are present.
        # Keep the ascenders from touching the heading above it.
        if ls[1]['spans'][0]['size']<header['size']*.86:header['size']*=.9
        boxes.append(header)
        boxes.append(part(r+(0,10.7,0,0),ls[1:]))
    else:boxes.append(part(r,ls))
    return dict(page=i,rect=r,boxes=boxes,erase=r+(-3.4,.65,8,-3.5),lines=ls)

def audit(src,raw,items,zones,whole,regions):
    tight=defaultdict(list)
    additions=[]
    stream=[]
    pending=[]
    with pdf.open(src) as orig,pdf.open(raw) as zh:
        import font_guard
        font_guard.repair(orig,{})
        k=0
        for i,p in enumerate(orig):
            if i in whole:continue
            q=zh[k]
            k+=1
            if p.rotation or p.rect!=q.rect:continue
            protected=list(zones.get(i,()))+[pdf.Rect(o['rect']) for o in items.get(i,())]
            protected+=[pdf.Rect(im['bbox']) for im in p.get_image_info() if pdf.Rect(im['bbox']).get_area()>1800]
            already=[r for r,boxes in regions.get(i,())]
            translated=rows(q)
            chars=[l for z in q.get_text('rawdict',flags=0)['blocks'] for l in z.get('lines',()) if l['dir'][0]>.995]
            blocks=p.get_text('dict',flags=0)['blocks']
            cols=[[],[]]
            # Also handle a short heading above a wide single column or in a
            # sidebar. Such blocks must not join the two-column stream.
            for z in blocks:
                ls=z.get('lines',())
                r=pdf.Rect(z['bbox'])
                if (len(ls)<2 or r.width<90 or r.y0<40 or
                    not title_size(ls,r) or not ls[0]['spans'][0]['flags']&16 or
                    any(r.intersects(v) for v in protected+already)):continue
                near=sorted((l for l in translated if centre(l) in r),
                            key=lambda l:(l['spans'][0]['origin'][1],l['bbox'][0]))
                if len(near)<2:continue
                first,second=near[:2]
                val=line_text(first)
                if not (re.fullmatch(r'[\u3400-\u9fff]{2,22}',val) and
                    abs(first['bbox'][0]-r.x0)<6 and abs(second['bbox'][0]-r.x0)<16):continue
                sz=first['spans'][0]['size']
                base=second['spans'][0]['origin'][1]
                if not 3<base-first['spans'][0]['origin'][1]<sz*1.04:continue
                size=min(sz,ls[0]['spans'][0]['size'])
                above=max((v.y1 for v in protected+already if v.y1<base and
                    r.x0<v.x1 and r.x1>v.x0),default=0)
                size=min(size,(base-above-.25)/2.13)
                if size<.78*sz:continue
                y=base-max(size*1.14,second['spans'][0]['size']*1.23)
                box=pdf.Rect(r.x0,y-.94*size,r.x1,y+.23*size)
                cut=pdf.Rect(r.x0-1,first['bbox'][1]+.6,first['bbox'][2]+.4,second['bbox'][1]-.65)
                if cut.height<.36 or any(box.intersects(v) or cut.intersects(v) for v in protected+already):continue
                if any(l is not first and (pdf.Rect(l['bbox']).intersects(cut) or
                    centre(l).y<centre(first).y and pdf.Rect(l['bbox']).intersects(box)) for l in translated):continue
                tight[i].append((cut,[dict(kind='reflow',rect=box,size=size,bold=True,
                                     color=first['spans'][0]['color'],value=val)]))
            for z in blocks:
                ls=z.get('lines',())
                r=pdf.Rect(z['bbox'])
                if (not ls or not .335*p.rect.width<r.width<.478*p.rect.width or r.y0<46
                    or r.y1>p.rect.height-41 or any(l['dir'][0]<.995 for l in ls)
                    or any(r.intersects(v) for v in protected)):continue
                # A vector icon indents the first two lines of an open access
                # statement. Its outlines do not occur in get_image_info().
                if (len(ls)>4 and line_text(ls[0]).startswith('Open Access ')
                        and min(l['bbox'][0] for l in ls[:2])-r.x0>28
                        and r.height>70):
                    icon=pdf.Rect(r.x0-1,r.y0-1,ls[0]['bbox'][0]-2,ls[2]['bbox'][1])
                    if (any(d['rect'].intersects(icon) for d in p.get_drawings()) and
                        any(pdf.Rect(l['bbox']).intersects(icon) for l in translated)):
                        rec=entry(i,r,ls)
                        rec['boxes']=[part(r+(0,icon.height+1,0,0),ls)]
                        rec['reason']='icon'
                        additions.append(rec)
                    continue
                if ls[0]['spans'][0]['size']<7.9 or len(line_text(ls[0]))<3:continue
                rec=entry(i,r,ls)
                erase=rec['erase']
                if any(erase.intersects(v) for v in protected):continue
                if any((erase & pdf.Rect(other['bbox'])).get_area()>16 for other in blocks if other is not z):
                    continue
                side=int(r.x0>p.rect.width*.44)
                if r.x0<.03*p.rect.width or side==0 and r.x1>p.rect.width*.53:continue
                cols[side].append(rec)
                rec['prior']=any(erase.intersects(v) for v in already)
                near=r+(-2,-1,6,0)
                within=[l for l in translated if centre(l) in near]
                if not within:continue
                within.sort(key=lambda l:(l['spans'][0]['origin'][1],l['bbox'][0]))
                rec['zh']=''.join(line_text(l) for l in within)
                if rec['prior'] or len(ls)<2:continue
                hit=collision([l for l in chars if centre(l) in near])
                first=within[0]
                top=first['spans'][0]['origin'][1]
                head=[l for l in within if abs(l['spans'][0]['origin'][1]-top)<1.6]
                ts=''.join(line_text(l) for l in head)
                title=title_size(ls,r)
                fragment=(title and len(head)>1 and re.search(r'(?<![A-Za-z])[a-z]{1,4}(?![A-Za-z])',ts)
                          and re.search('[\u3400-\u9fff]',ts))
                if hit or fragment:
                    rec['reason']='collision' if hit else 'fragment'
                    additions.append(rec)
                    continue
                if not title or len(head)!=1 or len(within)<2 or len(ts)>32 or any(r.intersects(e) for e,_ in tight[i]):continue
                # A narrow cut through the title alone avoids erasing the first body row.
                second=within[1]
                gap=second['spans'][0]['origin'][1]-top
                size=first['spans'][0]['size']
                if not 3<gap<size*1.04 or not re.search('[\u3400-\u9fff]',ts):continue
                if abs(first['bbox'][0]-r.x0)>6:continue
                base=second['spans'][0]['origin'][1]-max(10.4,size*1.22)
                line=pdf.Rect(r.x0-1,base-size*.94,r.x1,base+size*.2)
                cut=pdf.Rect(r.x0-1,first['bbox'][1]+.5,first['bbox'][2]+.4,second['bbox'][1]-.65)
                if cut.height<.35 or any(line.intersects(v) for v in protected):continue
                if any(l is not first and pdf.Rect(l['bbox']).intersects(cut) for l in translated):continue
                if any(l is not first and l['bbox'][3]<top and l['bbox'][3]>line.y0 and
                       pdf.Rect(l['bbox']).intersects(line) for l in translated):continue
                tight[i].append((cut,[dict(kind='reflow',rect=line,size=size,bold=True,
                                              color=0x171717,value=ts)]))
            if not all(cols):continue
            for col in cols:
                col.sort(key=lambda d:d['rect'].y0)
                # Adjacent fragments at the foot of a page often form one short paragraph.
                if len(col)>1:
                    prev,last=col[-2:]
                    if (prev['rect'].height<31 and last['rect'].height<31 and
                            0<=last['rect'].y0-prev['rect'].y1<2 and
                            not title_size(last['lines'],last['rect']) and
                            not prev['prior'] and not last['prior'] and
                            abs(prev['rect'].x0-last['rect'].x0)<2):
                        merged=entry(i,prev['rect']|last['rect'],prev['lines']+last['lines'])
                        merged.update(prior=False,zh=prev.get('zh','')+last.get('zh',''))
                        col[-2:]=[merged]
                stream.append(col)
    # Use the printed reading order, skipping intervening full-page illustrations.
    for left,right in zip(stream,stream[1:]):
        u,v=left[-1],right[0]
        if v['page']-u['page']>4 or not u.get('zh') or not v.get('zh'):continue
        end=u['boxes'][-1]['text']
        begin=v['boxes'][0]['text']
        if (not re.search(r'[a-z,-]$',end) or not re.match('[a-z]',begin)
            or re.search(r'^(?:fig|table|panel)\b',begin,re.I)):continue
        z1,z2=u['zh'],v['zh']
        why=None
        if end.endswith(' such') and begin.startswith('as ') and z1.endswith('例如') and z2.startswith('例如'):
            why='duplicate'
        elif re.match(r'^(?:…|⋯|\.{3})',z2) or end.endswith('-') or re.search(
            r'\b(?:to|the|to be|was|were|but markedly|to disrupt|would|might|should)$',end):
            why='continuation'
        if why:
            pending.append((u,v,why))
    return tight,additions,pending

def cache_key(rec):
    return ['#column-reviewed-v2',*[b['text'] for b in rec['boxes']]]

def region_id(rec):
    r=rec['rect']
    return [rec['page']+1,round(r.x0),round(r.y0)]

def caption_repair(src,raw,zones,whole,items,redo):
    """Repair clipped English prefixes left before translated figure labels.
    A full local replacement requires an isolated caption and matching IDs.
    Ambiguous cases stay unmodified and will be reported by the final audit.
    """
    from scientific import numbers,unit_values
    changes=[]
    with pdf.open(src) as orig,pdf.open(raw) as zh:
        k=0
        for i,p in enumerate(orig):
            if i in whole:continue
            q=zh[k];k+=1
            if p.rotation or p.rect!=q.rect:continue
            printed=rows(q)
            blocks=p.get_text('dict',flags=0)['blocks']
            protected=list(zones.get(i,()))+[pdf.Rect(o['rect']) for o in items.get(i,())]
            for z in blocks:
                ls=z.get('lines',())
                if not ls or len(ls)>30 or any(l['dir'][0]<.995 for l in ls):continue
                r=pdf.Rect(z['bbox'])
                match=re.match(r'^(Figure|Fig\.?|Table|Scheme|Chart)\s*([A-Z]?\d+[a-z]?)([.:| ]|$)',line_text(ls[0]),re.I)
                if not match or r.width<.17*p.rect.width:continue
                if len(ls)>1 and (ls[0]['bbox'][2]<r.x1-20 and line_text(ls[1]).startswith('(')):
                    r=pdf.Rect(ls[0]['bbox']);ls=ls[:1]
                elif len(ls)>12:continue
                if any(r.intersects(v) for v in protected) or any(r.intersects(e) for e,_ in redo[i]):continue
                lines=sorted((l for l in printed if centre(l) in r),key=lambda l:(round(centre(l).y,1),l['bbox'][0]))
                if not lines:continue
                if len(ls)==1 and len(lines)==2:
                    tail=line_text(lines[-1])
                    if (re.fullmatch(r'[a-z]{1,4}[.:]?',tail) and line_text(ls[0]).endswith(tail)
                        and abs(lines[-1]['bbox'][2]-r.x1)<2):lines=lines[:1]
                if any(abs(l['bbox'][0]-r.x0)>9 for l in lines):continue
                vals=[''.join(s['text'] for s in l['spans']).strip() for l in lines]
                m=re.match(r'^([A-Za-z.]{1,7})\s*([表图]|图式|方案)\s*([A-Z]?\d+[a-z]?)(?!\d)',vals[0])
                if not m or m[3]!=match[2] or not match[1].lower().startswith(m[1].lower()):continue
                en=joinlines(list(map(line_text,ls)))
                vals[0]=re.sub(r'^[。.:：|]\s*','',vals[0][m.end():])
                val=m[2]+' '+m[3]+'　'+joinlines(vals)
                if numbers(en)!=numbers(val) or unit_values(en)!=unit_values(val):continue
                erase=pdf.Rect(r)
                for l in lines:erase|=pdf.Rect(l['bbox'])
                cut=erase+(0,1,0,-1)
                if len(ls)==1:
                    following=[l['bbox'][1] for l in printed if l not in lines and
                               centre(l).y>r.y1 and l['bbox'][0]<r.x1 and l['bbox'][2]>r.x0]
                    if following:cut.y1=min(cut.y1,min(following)-.15)
                    if cut.height<1:continue
                if any(cut.intersects(v) for v in protected) or any(
                    l not in lines and pdf.Rect(l['bbox']).intersects(cut) and not (
                    len(ls)==1 and re.fullmatch(r'[a-z]{1,4}[.:]?',line_text(l)) and
                    line_text(ls[0]).endswith(line_text(l)) and abs(l['bbox'][2]-r.x1)<2)
                    for l in printed):continue
                redo[i].append((cut,[dict(kind='reflow',rect=r,size=min(9,ls[0]['spans'][0]['size']),
                                         bold=False,color=ls[0]['spans'][0]['color'],value=val)]))
                changes.append([i+1,match[1],match[2]])
    return changes

def captions(src,raw,zones,whole,items,redo):
    changes=[]
    with pdf.open(src) as orig,pdf.open(raw) as zh:
        k=0
        for i,p in enumerate(orig):
            if i in whole:continue
            q=zh[k]
            k+=1
            if p.rotation or p.rect!=q.rect:continue
            blocks=p.get_text('dict',flags=0)['blocks']
            for z in blocks:
                r=pdf.Rect(z['bbox'])
                ls=z.get('lines',[])
                if (len(ls)<3 or r.width<.64*p.rect.width or not re.match(
                        r'^(?:Fig\.?|Figure)\s*\d',line_text(ls[0]),re.I)):continue
                if any(r.intersects(v) for v in zones.get(i,())) or any(
                        r.intersects(pdf.Rect(o['rect'])) for o in items.get(i,())):continue
                if any(r.intersects(pdf.Rect(other['bbox'])) for other in blocks if other is not z):continue
                lines=sorted((l for l in rows(q) if centre(l) in r),key=lambda l:l['bbox'][1])
                if len(lines)<2 or any(abs(l['bbox'][0]-r.x0)>6 for l in lines):continue
                parts=[''.join(s['text'] for s in l['spans']).strip() for l in lines]
                if not any(re.search(r'\d+\.$',a) and re.match(r'\d+',b) for a,b in zip(parts,parts[1:])):continue
                value=''
                for text in parts:
                    if re.search(r'[a-zA-Z0-9]$',value) and re.match(r'[a-zA-Z0-9]',text):value+=' '
                    value+=text
                if not numbers_match(' '.join(map(line_text,ls)),value):continue
                if any(r.intersects(e) for e,_ in redo[i]):continue
                box=dict(kind='reflow',rect=r,size=8.1,bold=False,value=value,color=0x171717)
                redo[i].append((r+(-1,1,2,-2),[box]))
                changes.append(i+1)
    return changes

_date_repeat=re.compile(r'((?:19|20)\d\d)年(\d{1,2})月(\d{1,2})日\s*\1(?=\s*(?:[|｜,，;；。]|$))')
_double_limit=re.compile(r'(?:不低于|不高于|不大于|不小于|低于|高于|小于|大于|超过|至多|至少)\s*[<>≥≤≦≧]')

def resolve_literal(text,original):
    """Resolve redundant visible text only after masked glyphs reappear."""
    import datetime
    def date(m):
        try:d=datetime.date(*map(int,m.groups()))
        except ValueError:return m[0]
        label='January February March April May June July August September October November December'.split()[d.month-1]
        source=r'(?i)\b(?:0?%d\s+%s|%s\s+0?%d),?\s+%s\b'%(d.day,label,label,d.day,d.year)
        return m[1]+'年'+m[2]+'月'+m[3]+'日' if re.search(source,original) else m[0]
    if re.search(r'\b(?:Received|Accepted|Revised|Published)\b',original,re.I) and re.search(
            '收稿|接收|修订|接受|发表|出版|录用',text):
        text=_date_repeat.sub(date,text)
    def bound(m):
        adj,verb,sign,num,unit=m.groups()
        if (verb,sign) not in {('低于','≤'),('小于','≤'),('高于','≥'),('大于','≥')}:return m[0]
        # A contradictory direction is never fixed by assumption.
        if ('低' in adj)!=(sign=='≤'):return m[0]
        anchor=re.escape(sign)+r'\s*'+re.escape(num)+r'\s*'+re.escape(unit)
        if len(re.findall(anchor+r'(?![A-Za-z0-9])',original))!=1:return m[0]
        return adj+'（'+sign+num+' '+unit+'）'
    text=re.sub(r'(极低|极高|很低|很高|非常低|非常高)[、，,](低于|小于|高于|大于)\s*([≤≥])\s*(\d+(?:\.\d+)?)\s*([a-zA-Zμ%]{1,9})(?![A-Za-z0-9])',bound,text)
    return text

def literals(p,q,exclude,redo,info):
    import journal,quality
    txt=q.get_text()
    if not (_date_repeat.search(journal.clean(txt)) or _double_limit.search(txt)):return
    original=journal.clean(p.get_text())
    ls=quality.visible(q)
    for l in ls:
        s=''.join(v['text'] for v in l['spans']).replace('年','年').replace('\xa0',' ')
        if not (_date_repeat.search(s) or _double_limit.search(s)):continue
        r=pdf.Rect(l['bbox'])
        if any(r.intersects(z) for z in exclude):continue
        t=resolve_literal(s,original)
        if t!=s:t=re.sub(r'） +时','）时',t)
        if s==t or len(s)>145 or len(t)>len(s)+3:continue
        cut=r+(-.12,.25*r.height,.12,-.24*r.height)
        if any(v is not l and cut.intersects(pdf.Rect(v['bbox'])) for v in ls):continue
        dom=journal.largest(l)
        if not 5<=dom['size']<=14:continue
        redo[p.number].append((cut,[dict(kind='line',value=t.strip(),rect=r,size=dom['size'],color=dom['color'])]))
        exclude.append(cut)
        info.setdefault('literal_repairs',[]).append([p.number+1,'date' if _date_repeat.search(s) else 'limit'])

def preserved_products(src,raw,zones,whole,items,redo,info):
    """Remove only a detached original multiplication sign whose factors
    have already been typeset together in a translated caption."""
    import journal,quality
    found=[]
    with pdf.open(src) as a,pdf.open(raw) as b:
        k=0
        for i,p in enumerate(a):
            if i in whole:continue
            q=b[k];k+=1
            if p.rotation or p.rect!=q.rect:continue
            text=p.get_text()
            if re.search(r'[≤≥]|\b(?:Received|Accepted|Revised|Published)\b',text,re.I):
                exclude=list(zones.get(i,()))+[pdf.Rect(o['rect']) for o in items.get(i,())]+[e for e,_ in redo[i]]
                literals(p,q,exclude,redo,info)
            if '×' not in text:continue
            ls=quality.visible(q)
            candidates=[l for l in ls if line_text(l)=='×']
            if not candidates:continue
            exclude=list(zones.get(i,()))+[pdf.Rect(o['rect']) for o in items.get(i,())]+[e for e,_ in redo[i]]
            for l in candidates:
                r=pdf.Rect(l['bbox'])
                if any(r.intersects(z) for z in exclude):continue
                original=next((v for v in journal.lines(p) if centre(l) in pdf.Rect(v['bbox']) and '×' in line_text(v)),None)
                if not original:continue
                parts=re.search(r'(?<![\d.])(\d{1,3})\s*×\s*(\d+(?:\.\d+)?)\s+([A-Za-zμ]{1,5})\b',line_text(original))
                if not parts:continue
                product=re.escape(parts[1])+r'(?:×|次[，,、]?每次)'+re.escape(parts[2]+parts[3])
                if not any(abs(v['bbox'][3]-r.y1)<2 and v['bbox'][2]<r.x0-6 and
                        re.match(r'^(?:表|图)\s*\d+',line_text(v)) and
                        re.search(product,re.sub(r'\s+','',line_text(v))) for v in ls):continue
                cut=r+(.2,r.height*.3,-.2,-r.height*.3)
                if cut.is_empty or any(v is not l and cut.intersects(pdf.Rect(v['bbox'])) for v in ls):continue
                redo[i].append((cut,[]));found.append([i+1,round(r.y0)])
    info['duplicate_products']=found

def clipped_words(src,raw,zones,whole,items,redo,info):
    """Remove a detached original word ending only with a matching glyph
    position, a stem in the source and a translated line on the same baseline.
    Do not interfere with plots, equations, units or preserved regions.
    """
    import quality,journal
    changes=[];unsure=set()
    with pdf.open(src) as a,pdf.open(raw) as b:
        k=0
        for i,p in enumerate(a):
            if i in whole:continue
            q=b[k];k+=1
            if p.rotation or p.rect!=q.rect:continue
            lines=quality.visible(q)
            candidates=[l for l in lines if re.fullmatch(r'[a-z]{1,3}[.:;]?',line_text(l)) and
                        journal.largest(l)['size']>=7 and 42<centre(l).y<q.rect.height-40]
            if not candidates:continue
            original=quality.visible(p)
            exclude=list(zones.get(i,()))+[pdf.Rect(o['rect']) for o in items.get(i,())]
            exclude.extend(pdf.Rect(im['bbox']) for im in p.get_image_info() if pdf.Rect(im['bbox']).get_area()>900)
            exclude.extend(e for e,boxes in redo[i])
            for l in candidates:
                t=line_text(l)
                r=pdf.Rect(l['bbox'])
                if any(r.intersects(z) for z in exclude):continue
                srcrow=next((v for v in original if abs(v['bbox'][2]-r.x1)<1.4 and abs(v['bbox'][3]-r.y1)<1.6
                        and re.search(r'\b[A-Za-z]{3,}'+re.escape(t)+r'$',line_text(v)) and
                        len(re.findall(r'\b[A-Za-z]{3,}\b',line_text(v)))>=3),None)
                if not srcrow:continue
                before=[v for v in lines if abs(v['bbox'][3]-r.y1)<2.5 and v['bbox'][2]<r.x0-4 and
                        v['bbox'][0]>=srcrow['bbox'][0]-2 and len(re.findall('[\u3400-\u9fff]',line_text(v)))>=4]
                if not before:continue
                tail=max(before,key=lambda v:v['bbox'][2])
                size=journal.largest(tail)['size']
                cut=r+(.12,r.height*.31,-.12,-r.height*.3)
                if cut.is_empty or any(v is not l and pdf.Rect(v['bbox']).intersects(cut) for v in lines):
                    unsure.add(i+1);continue
                boxes=[]
                if t[-1] in ':.;' and not re.search('[。！？:：；;，,.]$',line_text(tail)):
                    end=tail['bbox'][2]
                    base=journal.largest(tail)['origin'][1]
                    rr=pdf.Rect(end+.14,base-size*.94,end+size*1.21,base+size*.21)
                    if (rr.x1>=r.x0 or any(rr.intersects(z) for z in exclude) or
                        any(v is not tail and abs(v['bbox'][3]-r.y1)<3 and pdf.Rect(v['bbox']).intersects(rr) for v in lines)):
                        unsure.add(i+1);continue
                    boxes.append(dict(kind='reflow',rect=rr,size=size,color=journal.largest(tail)['color'],
                                      value={':':'：','.':'。',';':'；'}[t[-1]]))
                redo[i].append((cut,boxes));exclude.append(cut)
                changes.append([i+1,round(r.y0),t])
    info.update(clipped_endings=changes,unresolved_edges=sorted(unsure))

def apply(src,raw,items,zones,whole,regions,old,cache,read_cache,invoke,info,record,status,offline):
    tight,extras,links=audit(src,raw,items,zones,whole,regions)
    redo=defaultdict(list,{i:row.copy() for i,row in old.items()})
    tasks={tuple(region_id(r)):r for r in extras}
    for u,v,_ in links:
        for rec in (u,v):tasks.setdefault(tuple(region_id(rec)),rec)
    review=[]
    accepted=[]
    missing=[]
    def add(rec,vals):
        if len(vals)!=len(rec['boxes']):return False
        for box,val in zip(rec['boxes'],vals):
            box['value']=restore(box,val)
            if not box['value']:return False
        i=rec['page']
        redo[i]=[(e,bs) for e,bs in redo[i] if not e.intersects(rec['erase'])]
        redo[i].append((rec['erase'],rec['boxes']))
        accepted.append(region_id(rec))
        return True
    for rec in tasks.values():
        vals=cache.get(cache_key(rec)) if read_cache else None
        if vals and add(rec,vals):continue
        missing.append(rec)
    # Send only damaged, unprotected paragraphs. Keep adjacent continuation
    # paragraphs together in a single ordered request with distinct JSON keys.
    if missing and not offline:
        import parallel
        pending=[]
        for rec in missing:
            if sum(len(b['text']) for r in pending+[rec] for b in r['boxes'])>16000:break
            pending.append(rec)
        pending.sort(key=lambda d:(d['page'],d['rect'].x0>d['rect'].width*.8,d['rect'].y0))
        texts=[b['text'] for r in pending for b in r['boxes']]
        if texts:
            status(f'检查 {len(pending)} 处栏间衔接或文字重叠')
            m=dict(batch='columns-1',segments=len(texts),attempt=1)
            info['calls'].append(m)
            try:
                results=invoke(texts,m)
                if not isinstance(results,list) or len(results)!=len(texts) or not all(isinstance(v,str) for v in results):
                    raise parallel.InvalidSegments('段落数量不符')
                j=0
                for rec in pending:
                    vals=results[j:j+len(rec['boxes'])]
                    j+=len(vals)
                    if add(rec,vals):cache.save(cache_key(rec),vals)
                m['status']='ok'
            except (parallel.InvalidSegments,parallel.SlowDown,RuntimeError):
                m['status']='review'
            finally:record()
    # Never publish one side of a newly translated continuation in isolation.
    partial={tuple(k) for k in tasks if list(k) not in accepted}
    for _ in links:
        count=len(partial)
        for u,v,_ in links:
            pair={tuple(region_id(u)),tuple(region_id(v))}
            if pair & partial:partial.update(pair)
        if len(partial)==count:break
    for loc,rec in tasks.items():
        if loc not in partial:continue
        review.append(list(loc))
        if list(loc) not in accepted:continue
        accepted.remove(list(loc))
        i=rec['page']
        redo[i]=[(e,bs) for e,bs in redo[i] if bs is not rec['boxes']]
        for e,bs in old.get(i,()):
            if e.intersects(rec['erase']) and not any(e.intersects(o) for o,_ in redo[i]):
                redo[i].append((e,bs))
    for i,entries in tight.items():
        for erase,boxes in entries:
            if not any(erase.intersects(e) for e,_ in redo[i]):redo[i].append((erase,boxes))
    info['column_corrections']=accepted
    info['column_review']=review
    info['column_links']=[[region_id(u),region_id(v),why] for u,v,why in links]
    info['heading_spacing']=sum(map(len,tight.values()))
    info['caption_decimals']=captions(src,raw,zones,whole,items,redo)
    info['caption_prefixes']=caption_repair(src,raw,zones,whole,items,redo)
    preserved_products(src,raw,zones,whole,items,redo,info)
    clipped_words(src,raw,zones,whole,items,redo,info)
    info['reflow_review']=[r for r in info.get('reflow_review',[]) if not any(
        r[0]==j and abs(r[1]-y)<3 and abs(r[2]-x)<6 for j,x,y in accepted)]
    return redo

def check_output(path,zones,items):
    pages=[]
    with pdf.open(path) as doc:
        for i,p in enumerate(doc):
            exclude=list(zones.get(i,()))+[pdf.Rect(o['rect']) for o in items.get(i,())]
            exclude.extend(pdf.Rect(im['bbox']) for im in p.get_image_info() if pdf.Rect(im['bbox']).get_area()>1000)
            lines=[l for z in p.get_text('rawdict',flags=pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES)['blocks'] for l in z.get('lines',())
                   if l['dir'][0]>.995 and 46<centre(l).y<p.rect.height-46 and
                   not any(centre(l) in r for r in exclude)]
            if collision(lines):pages.append(i+1)
    return pages

def byline(old,p):
    """Keep original names, affiliation superscripts and publisher ORCID icons together."""
    icons=[l['from'] for l in old.get_links() if 'orcid.org/' in (l.get('uri') or '').lower()]
    if not icons or p.rect!=old.rect:return None
    for block in old.get_text('dict',flags=0)['blocks']:
        r=pdf.Rect(block['bbox'])
        if not (r.width>.43*p.rect.width and r.height<80 and r.y1<.42*p.rect.height and
                any(r.intersects(icon) for icon in icons)):continue
        text=joinlines([line_text(l) for l in block['lines']])
        if text.count(',')<2 or len(text)>1500:continue
        band=r+(-2,-2.8,4,3)
        codes=[l for l in rows(p) if centre(l) in band]
        if not codes or any(re.search(r'[\u3400-\u9fff]',re.sub('[和及与]','',line_text(l))) for l in codes):continue
        for line in codes:band|=pdf.Rect(line['bbox'])
        if any(pdf.Rect(l['bbox']).intersects(band) and centre(l) not in band for l in rows(p)):continue
        return band
