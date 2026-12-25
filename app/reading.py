"""Choose text blocks in physical reading order and reflow related fragments together."""
from collections import defaultdict,Counter
import re
from statistics import median
import pymupdf as pdf
from journal import text,mid,largest,clean,joinbox,gutter,isolated,CAP,head
from scientific import scientific_line,atomic_tokens,safe_boundaries,numbers

def join(a,b):
    if not a:return b
    if not b:return a
    if a.endswith('-') and re.match(r'^(?:and|or|to)\b',b):return a+' '+b
    if re.search(r'\b(?:half|semi|whole)-$',a,re.I) and re.match('[a-z]',b):return a+b
    if re.search(r'[a-z]{3}-$',a) and re.match('[a-z]',b) and not re.search(r'\b(?:non|cross|well|three|four|five|site|state|drug|self|end|real|anti|dose|wild|blood|low|high|large|double|data|single|structure|protein|two|long|short|small|gene|cell|time|multi|pre|post|red|first|next|one|binding|full|co|off|all|deep|in|re)-$',a,re.I):
        return a[:-1]+b
    if a.endswith(('-','‐','‑','/','(')) or b.startswith((',',')',';',':','.','%')):return a+b
    return a+' '+b

def inline_split(a,b):
    """A fixed-width identifier broken at an original line boundary."""
    left=a['spans'][-1];right=b['spans'][0]
    if not (left['flags']&8 and right['flags']&8 and left['font']==right['font']):return False
    return bool(re.search(r'[A-Za-z_]\w*[._]?$' ,left['text']) and re.match(r'^[a-z_]\w*',right['text']))

def prose(ls,vocabulary=None):
    out='';x=None
    for l in ls:
        v=scientific_line(l)
        if x and abs(mid(l).y-mid(x).y)<3.4:
            if l['bbox'][0]<x['bbox'][2]-4 or l['bbox'][0]-x['bbox'][2]>13:return ''
            out+=(' ' if l['bbox'][0]-x['bbox'][2]>1 else '')+v
        elif (x and inline_split(x,l) and out.split() and v.split()
              and (out.endswith(('.','_')) or (vocabulary and out.split()[-1]+v.split()[0] in vocabulary))):
            out+=v
        else:out=join(out,v)
        x=l
    return out

def formula_regions(p,ls,g,blocked):
    """Select display equations with a right-hand tag and mathematical glyphs.
    Exclude surrounding prose. Inline math remains with the layout engine."""
    def run():
        for l in ls:
            # The parenthesis glyphs in some older Type 1 symbol fonts have a
            # WinAnsi Latin mapping. Require an equation in the same band.
            if not re.fullmatch(r'(?:\(\d{1,3}[a-z]?\)|ð\d{1,3}Þ)',text(l)):continue
            x=mid(l).x;y=mid(l).y
            if not (p.rect.height*.08<y<p.rect.height*.92 and x>p.rect.width*.36):continue
            a,b=(0,g) if g and x<g else (g or 0,p.rect.width)
            if b-x>.19*(b-a):continue
            col=[v for v in ls if a<=mid(v).x<b and y-45<mid(v).y<y+54]
            def normal(v):
                if (re.search('[=∫∑∈≈±θ∆×≤≥∇ˆ]',text(v)) and
                        len(re.findall(r'\b[a-zA-Z]{4,}\b',text(v)))<2):return False
                return (len(re.findall(r'\b[a-zA-Z]{3,}\b',text(v)))>=3 or CAP.match(text(v))
                        or re.fullmatch(r'(?i)(?:as|where|then|by|is|and|given by|in which|we have)[:.,]?',text(v)))
            top=max((v['bbox'][3]+.22 for v in col if normal(v) and mid(v).y<y),default=y-26)
            bot=min((v['bbox'][1]-.22 for v in col if normal(v) and mid(v).y>y),default=y+21)
            if (bot==y+21 and sum(1 for v in col if y+15<mid(v).y<y+51 and not normal(v))>=6
                    and not any(re.fullmatch(r'\(\d{1,3}[a-z]?\)',text(v)) and mid(v).y>y+5 for v in col)):
                bot=y+51
            part=[v for v in col if top<mid(v).y<bot and not normal(v)]
            if len(part)<2 or not (any(re.search('[=∫∑→∈≈±θ∆×≤≥∇ˆ]',text(v)) for v in part) or
                (text(l).startswith('ð') and len(part)>=4 and sum(len(text(v))<16 for v in part)>=3)):continue
            r=joinbox(v['bbox'] for v in part)+(-3,-.55,1,.55)
            r.y0=max(top,r.y0);r.y1=min(bot,r.y1)
            if r.height>80 or not r.contains(mid(l)) or any(r.intersects(z) for z in blocked):continue
            r=isolated(r,ls,{id(v) for v in part})
            if r is None or any(normal(v) and pdf.Rect(v['bbox']).intersects(r) for v in ls):continue
            yield r
    result=[]
    for r in run():
        for other in result:
            if r.intersects(other):other.include_rect(r);break
        else:result.append(r)
    return result

def plot_regions(p,ls,blocked):
    """Retain compact vector plots as a unit, excluding their external captions."""
    paths=p.get_cdrawings()
    if not 25<=len(paths)<=12000:return
    if sum(1 for l in ls if re.fullmatch(r'[−-]?\d+(?:\.\d+)?',text(l)))<12:return
    for r in p.cluster_drawings(x_tolerance=3,y_tolerance=3):
        if r.width<p.rect.width*.23 or r.height<55 or r.height>.73*p.rect.height:continue
        if r.width*r.height>p.rect.get_area()*.5 or any(r.intersects(z) for z in blocked):continue
        inside=[l for l in ls if mid(l) in r]
        if len(inside)<16 or any(CAP.match(text(l)) or len(text(l))>45 for l in inside):continue
        ticks=[l for l in inside if re.fullmatch(r'[−-]?\d+(?:\.\d+)?',text(l))]
        if len(ticks)<12 or len(ticks)<.4*len(inside):continue
        # Unlike a table, tick labels are concentrated at the chart edge.
        if sum(abs(mid(l).y-r.y1)<max(15,r.height*.22) for l in ticks)<len(ticks)*.3:continue
        caption=any(0<mid(l).y-r.y1<32 and r.x0-3<mid(l).x<r.x1+3 and
                    re.match(r'(?i)^fig(?:ure)?\.?\s+\d+',text(l)) for l in ls)
        if len(paths)<40 and not caption:continue
        if not any(largest(l)['size']<(9.0 if caption else 7.7) and re.search(r'[A-Za-z]{3}',text(l)) for l in inside):continue
        rect=isolated((r|joinbox([l['bbox'] for l in inside]))+(-.45,-.55,.45,.55),ls,{id(l) for l in inside})
        if rect and rect.contains(r) and not any(rect.intersects(z) for z in blocked):yield rect

def code_regions(p,ls,blocked):
    """Multi-line code listings, with no neighboring prose in the rectangle."""
    rows=sorted((l for l in ls if all(s['flags']&8 for s in l['spans'] if s['text'].strip())),
                key=lambda l:mid(l).y)
    groups=[]
    for l in rows:
        if not groups or mid(l).y-mid(groups[-1][-1]).y>1.7*largest(l)['size']:groups.append([])
        groups[-1].append(l)
    for group in groups:
        if len(group)<3 or sum(bool(re.search(r'^(?:import |from |def )|\w+\(|\w+\s*=',text(l))) for l in group)<2:continue
        area=joinbox(l['bbox'] for l in group)+(-.3,-.25,.3,.25)
        if any(area.intersects(b) for b in blocked):continue
        if any(mid(l) in area and l not in group for l in ls):continue
        yield area

def algorithm_regions(p,ls):
    import table_cells
    for a,b,ys in table_cells._rules(p):
        for l in ls:
            if not re.match(r'^Algorithm\s+\d+\b',text(l)) or abs(a-l['bbox'][0])>8:continue
            for j in range(len(ys)-2):
                if ys[j]<mid(l).y<ys[j+1] and ys[j+1]-ys[j]<26 and ys[j+2]-ys[j+1]>35:
                    body=pdf.Rect(a-1,ys[j+1]+.16,b+1,ys[j+2]-.16)
                    if sum(1 for z in ls if mid(z) in body and re.match(r'^\d+:',text(z)))>=3:yield body

def drop_caps(p,ls,blocks,blocked):
    """Rejoin a large decorative initial and its word before extraction.
    Check for a real indent over two or more lines and a return to the margin.
    Exclude panels, equation labels, abstracts and unrelated nearby text.
    """
    if p.number>2:return
    for l in ls:
        if not re.fullmatch('[A-Z]',text(l)) or largest(l)['size']<19:continue
        r=pdf.Rect(l['bbox'])
        for b in blocks:
            row=b.get('lines',[])
            if len(row)<4 or not re.match(r'^[a-z]{2,}\s+',text(row[0])):continue
            size=largest(row[0])['size']
            if not (7<=size<=13 and r.height>=size*1.8 and
                    -size*.5<row[0]['bbox'][1]-r.y0<size and
                    all(-1<=v['bbox'][0]-r.x1<size for v in row[:2]) and
                    any(abs(v['bbox'][0]-r.x0)<3 for v in row[2:6])):continue
            if any(v['dir'][0]<.995 for v in row):continue
            area=r|pdf.Rect(b['bbox'])
            own={tuple(v['bbox']) for v in row+[l]}
            safe=isolated(area,ls,{id(v) for v in ls if tuple(v['bbox']) in own})
            if safe is None or safe.height<area.height-4 or any(safe.intersects(v) for v in blocked):continue
            value=text(l)+prose(row)
            if len(value)<100 or '�' in value:continue
            yield dict(rect=safe,kind='body',size=min(9.65,size),color=0x141414,text=value)
            break

def legacy_labels(p,ls,blocks,blocked):
    # A legacy subset may draw a minus sign with the code for "2".
    # Ordinary PDF callback placeholders cannot represent the start of
    # that number reliably. Use the corrected glyph map for entire captions.
    for b in blocks:
        lines=b.get('lines',[])
        if not lines or any(l['dir'][0]<.995 for l in lines):continue
        if not re.match(r'^(?:Figure|Fig\.?|Scheme)\s+\d+\s*[|.:]',text(lines[0]),re.I):continue
        value=prose(lines)
        if not re.search('[α-ωΑ-Ω−π×Å∼]',value) or len(value)<50 or '�' in value:continue
        if any(v is not lines[0] and re.match(r'^(?:Table|Figure)\s+\d+\s*[|.:]',text(v)) for v in lines):continue
        area=pdf.Rect(b['bbox'])
        marked={tuple(v['bbox']) for v in lines}
        safe=isolated(area,ls,{id(l) for l in ls if tuple(l['bbox']) in marked})
        if safe is None or safe.height<area.height-4 or any(safe.intersects(v) for v in blocked):continue
        if any((pdf.Rect(im['bbox'])&safe).get_area()>20 for im in p.get_image_info()):continue
        yield dict(rect=safe,kind='body',size=min(9.,largest(lines[0])['size']),color=0x141414,text=value)

def math_prose(p,ls,blocked,g):
    """Rejoin body lines split horizontally inside inline math. Only used
    after the bracket font was identified. Preserve scripts with ^ and _.
    The surrounding prose remains a single, translatable paragraph."""
    import journal
    images=[pdf.Rect(im['bbox']) for im in p.get_image_info()]
    width=p.rect.width
    for side in range(1+bool(g)):
        a,b=(0,g) if g and not side else (g or 0,width)
        col=[l for l in ls if a<mid(l).x<b and l['bbox'][0]>=a and l['bbox'][2]<=b
             and p.rect.height*.055<mid(l).y<p.rect.height*.951 and
             not any(mid(l) in r for r in blocked)]
        if not any('][' in text(l) for l in col):continue
        def baseline(l):
            spans=l['spans'];size=max(s['size'] for s in spans)
            pos=[s['origin'][1] for s in spans if s['size']>size*.9]
            return median(pos)
        runs=[]
        for l in sorted(col,key=baseline):
            if not runs or baseline(l)-runs[-1][0]>1.5:runs.append((baseline(l),[]))
            runs[-1][1].append(l)
        seq=[]
        for base,row in runs:
            row.sort(key=lambda x:x['bbox'][0])
            r=joinbox(l['bbox'] for l in row)
            if ((r.width<(b-a)*.55 and not (r.width>(b-a)*.12 and re.search(r'[.!?]$',text(row[-1])))) or
                any(v['bbox'][0]-u['bbox'][2]>15 for u,v in zip(row,row[1:]))):continue
            size=max(largest(l)['size'] for l in row)
            if not 7.5<size<11.5:continue
            value=''
            for l in row:
                low=False;high=False
                for s in l['spans']:
                    v=s['text']
                    if not v.strip():
                        value+=' ';low=high=False;continue
                    dy=s['origin'][1]-base
                    if s['size']<size*.84 and dy<-.21*size:
                        if not high:value+='^'
                        high=True;low=False
                    elif s['size']<size*.84 and dy>.17*size and len(v)>1 and re.fullmatch('[A-Za-z]+',v):
                        if not low:value+='_'
                        low=True;high=False
                    else:high=low=False
                    value+=v
            if '�' in value or not re.search('[a-zA-Z]{3,}|[a-zA-Z]{2,}.*[.!?]$',value):continue
            seq.append((base,row,clean(value),size,r))
        seen=set()
        for j,x in enumerate(seq):
            if j in seen or '][' not in x[2] or len(x[1])<2:continue
            start=end=j
            def adjacent(y,z):
                return (z[0]-y[0]<1.73*y[3] and abs(y[3]-z[3])<.8 and
                    abs(y[4].x0-z[4].x0)<6 and (not re.search(r'[.?!]$',y[2]) or
                       re.search(r'\b(?:Fig|Eq|Ref|Dr|Mr|vs)\.$',y[2])))
            while start>0 and j-start<7 and adjacent(seq[start-1],seq[start]):start-=1
            while end+1<len(seq) and end-j<26 and adjacent(seq[end],seq[end+1]):end+=1
            chosen=seq[start:end+1]
            if len(chosen)<2:continue
            area=joinbox(x[4] for x in chosen)
            own={id(l)for x in chosen for l in x[1]}
            safe=isolated(area,ls,own)
            if safe is None or safe.height<area.height-5 or any(safe.intersects(q) for q in blocked+images):continue
            v=''
            for x in chosen:v=join(v,x[2])
            if re.search(r'(?:,\s*|[A-Za-z]-)$',v) and end+1<len(seq):continue
            if v.count('[')!=v.count(']') or not re.search(r'\^[A-Za-zα-ω]_[a-z]+\[',v):continue
            seen.update(range(start,end+1))
            yield dict(page=p.number,rect=safe,text=v,size=x[3],side=side,lines=len(chosen),
                       kind='body',caption=False,math_line=True,color=0x141414,first=chosen[0][2],
                       last=chosen[-1][2],start=safe.x0,y=safe.y0,end=safe.y1)

def block_records(p,ls,blocked,g):
    vocabulary=set(re.findall(r'[A-Za-z_][A-Za-z0-9_]+',' '.join(text(l) for l in ls)))
    w,h=p.rect.width,p.rect.height
    images=[pdf.Rect(im['bbox']) for im in p.get_image_info() if pdf.Rect(im['bbox']).get_area()>1500]
    records=[]
    for b in p.get_text('dict',flags=0)['blocks']:
        rows=b.get('lines',[])
        if not rows or any(l['dir'][0]<.995 for l in rows):continue
        # A large square bullet is often assigned to the preceding text
        # block. Take only the body rows before that new heading.
        for k,l in enumerate(rows):
            if l['spans'][0]['size']>18 and len(text(l))<46:
                rows=rows[:k];break
        if not rows:continue
        header=None
        if (len(rows) in (3,4,5) and rows[-1]['bbox'][3]>.81*h and
              re.fullmatch(r'(?i)(?:results|introduction|discussion|conclusions?|materials and methods)',text(rows[0]))
              and not re.search(r'[.?!:;]$',text(rows[-1])) and rows[0]['bbox'][2]+60<rows[1]['bbox'][2]
              and rows[1]['bbox'][1]-rows[0]['bbox'][3]>.35):
            header=rows[0]
            rows=rows[1:]
        r=joinbox(l['bbox'] for l in rows)
        if r.width<.24*w or r.y1>h*.956 or r.y0<h*.052:continue
        if any((r&z).get_area()>3.5 for z in blocked+images):continue
        size=median(largest(l)['size'] for l in rows)
        if not 7.25<=size<=12 or r.height<size*.86:continue
        v=prose(rows,vocabulary)
        if len(v)<40 or not re.search(r'[a-zA-Z]{4}',v) or '�' in v:continue
        if re.search(r'^(?:(?:Fig(?:ure)?\.?|Table|Scheme|Box|Chart|Algorithm)\s*[A-Za-z]?\d+\s*[.:|]|(?:Received|Published|Submitted|Accepted|Abstract|ABSTRACT|Correspondence)\b)',v):continue
        if re.search(r'@|(?:[Ee]-?mail|[Cc]orresponding author)\b',v) or re.match(r'^(?:\*?Equal contribut|Proceedings of|Example:)',v,re.I):continue
        if any(re.match(r'^(?:[■◆▪]|[a-z]Reagents\b)',text(l)) for l in rows):continue
        if re.search(r'[\u3400-\u9fff]{6,}',v) or re.search(r'[∫∑∈∇ˆ]|www\.',v):continue
        if len(rows)>1 and max((mid(y).y-mid(x).y for x,y in zip(rows,rows[1:])),default=0)>size*2.6:continue
        if len(rows)>1 and len(text(rows[0]))<27 and (text(rows[0]).isupper() or largest(rows[0])['flags']&16):continue
        if len(rows)>2 and r.height<size*1.6:continue
        if g and r.x0<g-4 and r.x1>g+4:side=2
        else:side=int(bool(g and mid(rows[0]).x>g))
        if g and side!=2 and r.width>.52*w:continue
        if side==2 and r.width<.58*w:continue
        if any(mid(l) not in r for l in rows):continue
        safe=isolated(r,ls)
        # Slight ascender and superscript overlap is common. A cut inset
        # into the own text removes it without touching adjacent baselines.
        if safe is None:continue
        if safe.height<r.height-6:continue
        if any(safe.intersects(z) for z in blocked):continue
        inline=any(inline_split(a,b) for a,b in zip(rows,rows[1:]))
        records.append(dict(page=p.number,rect=safe,inline=inline,text=v,size=size,side=side,lines=len(rows),kind='body',caption=bool(CAP.match(v)),below_header=bool(header),
                            color=0x141414,first=text(rows[0]),last=text(rows[-1]),start=rows[0]['bbox'][0],
                            y=r.y0,end=r.y1))
    return records

def continuation(a,b):
    s=a['text'];v=b['text']
    if a is b or len(s)<60 or len(v)<26:return False
    if CAP.match(v) or re.match(r'(?:abstract|introduction|method|discussion|results|conclusions?|references|acknowledg|supporting)\b',v,re.I):return False
    if re.search(r'[.?!:;](?:\s*\[\d+(?:[-,–]\d+)*\])?$',s):return False
    if re.search(r'[(][SRZE][)]-$',s) and re.match(r'\d+',v):return True
    if re.search(r'[a-zA-Z]$',s) and re.match(r'^\((?:Supporting|Supplementary|Extended Data|Fig(?:ure)?\.|Table)\s',v):return True
    if re.search(r'[A-Za-z]-$',s) and re.match(r'[a-z]',v):return True
    if re.search(r'\b(?:the|and|or|whereas|of|into|from|with|for|between|to|at|by|via|is|are|was|were|in|a|an|as|such|on|that|two|their|its|this|these|one|other|which|can|may|have|has|be)$',s,re.I):
        return bool(re.match(r'[A-Za-z0-9α-ω(]',v))
    return bool(re.search(r'[a-zA-Z,)]$',s) and re.match(r'[a-z]',v) and
                not re.match(r'(?:doi|http|downloaded|corresponding|orcid|a(?:Values|Reagents))',v))
def _link_error(a,b):
    return (a['page']>b['page'] or b['page']-a['page']>3 or abs(a['size']-b['size'])>1.1 or
           a['first'].startswith('[') and b['first'].startswith('['))
def plan(doc,all_records,columns,blocked):
    groups=[];active=[]
    def finish():
        if len(active)>=2:groups.append(active.copy())
        active.clear()
    def pair(a,b,kind):
        if _link_error(a,b) or not continuation(a,b):return
        if a.get('next') or b.get('prev'):return
        a['next']=b;b['prev']=True;a['link']=kind
    # Continued boxes may span a full width on one page and sit above two
    # columns on the next. Require printed continuation cues on both sides.
    from journal import lines as page_lines
    for j in range(len(doc)-1):
        p=doc[j];h=p.rect.height
        tails=[l for l in page_lines(p) if mid(l).y>h*.67 and
               re.search(r'(?i)\bcontinued\s+(?:on|to)\s+(?:the )?next page\b',text(l))]
        if not tails:continue
        for tag in tails:
            candidates=[r for r in all_records[j] if r['rect'].width>p.rect.width*.55 and
                        -1<=tag['bbox'][1]-r['end']<42 and not r['caption']]
            if not candidates:continue
            q=doc[j+1]
            heads=[l for l in page_lines(q) if mid(l).y<q.rect.height*.27 and re.fullmatch(
                r'(?i)(?:(?:box|panel|inset|note)\s*[A-Z]?\d+[.: ]+)?\(?continued\)?\.?',text(l))]
            for head_line in heads:
                candidates2=[r for r in all_records[j+1] if r['rect'].width>q.rect.width*.55
                             and -3<r['y']-head_line['bbox'][3]<24 and not r['caption']]
                if candidates2:
                    pair(max(candidates,key=lambda x:x['end']),min(candidates2,key=lambda x:x['y']),'continued')
    prev=None
    for i,p in enumerate(doc):
        page=[r for r in all_records[i] if not r['caption'] and (columns[i] or r['rect'].width>=.48*p.rect.width)
              and not (r['y']<p.rect.height*.08 and r['lines']<=3 and
                       re.search(r'(?i)\b(?:[A-Z]+ et al\.|Vol\.?\s*\d|available online|https?://|OPEN ACCESS)',r['text']))]
        g=columns[i]
        # A full-page vector panel contains running prose inside its diagram.
        # Only skip it if there is no body-sized block and the final caption
        # reaches the bottom margin. Preserve ordinary text below a plot.
        if (prev and not g and page and prev['end']>doc[prev['page']].rect.height*.75
              and all(r['size']<prev['size']*.937 for r in page)
              and any(r['caption'] and r['y']>max(z['end'] for z in page)
                    and r['end']>p.rect.height*.8 and r['rect'].width>.65*p.rect.width
                    for r in all_records[i])):continue
        cols=[sorted([r for r in page if r['side']==k],key=lambda z:z['y']) for k in range(1+bool(g))]
        full=[r for r in page if r['side']==2]
        if not any(cols):
            if (not g and not full and not any(z.contains(p.rect) for z in blocked[i])
                and not any(not r['caption'] and len(r['text'])>95 and r['size']>=8 and
                    r['rect'].width>.31*p.rect.width for r in all_records[i])):continue
            prev=None;continue
        if not g and all(r['rect'].width<.6*p.rect.width or r['size']<8 for r in page):
            if any(len(r['text'])>150 and r['size']>=8 for r in page):prev=None
            continue
        for col in cols:
            if not col:continue
            # Same column across a diagram, inset, or isolated text-box gap.
            for a,b in zip(col,col[1:]):
                gap=b['y']-a['end']
                if gap>38 and (re.search(r'[(][SRZE][)]-$|[a-z]-$',a['text']) or
                      any(z.y0>=a['end']-1 and z.y1<=b['y']+1 and z.x1>a['rect'].x0 and z.x0<a['rect'].x1 for z in blocked[i])):
                    if re.search(r'[A-Za-z]-$|\([RSZE]\)-$',a['text']):pair(a,b,'inset')
            first=col[0]
            if prev:
                a=prev;b=first
                endok=a['end']>doc[a['page']].rect.height*.734 or any(z.y0>a['end'] and z.width>p.rect.width*.29 for z in blocked[a['page']])
                startok=b['y']<p.rect.height*.33 or a['page']==i or min(q['y'] for q in page)>=p.rect.height*.34
                if (not startok and g and b['side']==0 and a.get('below_header') and
                    a['page']==i-1 and b['y']<p.rect.height*.59):
                    raw=__import__('journal').lines(p)
                    above=[l for l in raw if mid(l).x<g and 45<mid(l).y<b['y']-2]
                    caption=[q for q in above if re.match(r'^(?:Fig(?:ure)?\.?|Table)\s*\d+\s*[|.:]',text(q))]
                    if (len(caption)==1 and not any(largest(q)['size']>=b['size']-.35
                         and len(text(q))>35 for q in above)):startok=True
                if a['page']==i and b['y']>p.rect.height*.61 and b['y']-a['y']<80:
                    # A rejected earlier block in this column must not silently
                    # link the previous column to a later paragraph.
                    first_above=[l for l in __import__('journal').lines(p) if g and l['bbox'][0]>=g
                                and 55<mid(l).y<b['y']-3 and len(text(l))>37 and largest(l)['size']>=b['size']-.3]
                    if len(first_above)>=3:startok=False
                if a['page']!=i and not startok and not g and any(r['caption'] and r['end']<b['y'] for r in all_records[i]):startok=True
                if a['page']!=i and not startok and not g and b['rect'].width>.62*p.rect.width:
                    # A caption may have a detached figure number that was
                    # excluded by block_records. Check the original block.
                    startok=any(0<b['y']-v['bbox'][3]<36 and v['bbox'][2]-v['bbox'][0]>.55*p.rect.width
                                and CAP.match(' '.join(map(text,v['lines'][:2])))
                                for v in p.get_text('dict',flags=0)['blocks'])
                if endok and startok and not (a['page']==i and any(a['end']<r['y']<b['y'] for r in full)):
                    pair(a,b,'column' if a['page']==i else 'page')
            prev=col[-1]
    for i,recs in all_records.items():
        for rec in recs:
            if rec.get('prev') or not rec.get('next'):continue
            ptr=rec
            while ptr:
                active.append(ptr)
                ptr=ptr.get('next')
            finish()
    return groups

def select(doc,candidates,columns,blocked,items,info):
    groups=plan(doc,candidates,columns,blocked)
    selected=set();links=[]
    # Split long chains at sentence boundaries in the model request, not
    # at PDF column boundaries. Physical regions keep their own coordinates.
    seen=Counter(r['text'] for rs in candidates.values() for r in rs)
    used={v['text'] for row in items.values() for v in row}
    def safe(r):return (seen[r['text']]==1 and r['text'] not in used and
                       not any(z.intersects(r['rect']) for z in blocked[r['page']]))
    def add(r):
        obj={k:r[k] for k in ('rect','text','size','kind','color')}
        obj['size']=min(9.7,r['size']*.955)
        items[r['page']].append(obj);blocked[r['page']].append(r['rect'])
        used.add(r['text']);selected.add(id(r))
    for chain in groups:
        if not all(safe(r) for r in chain):continue
        if any(a['rect'].intersects(b['rect']) and a['page']==b['page'] for j,a in enumerate(chain) for b in chain[j+1:]):continue
        # Re-establish a split token such as (S)-4 **before** translation.
        for r in chain:add(r)
        links.append((tuple(r['text'] for r in chain),[r['page']+1 for r in chain],[r['link'] for r in chain[:-1]]))
    for i,recs in candidates.items():
        for r in recs:
            if id(r) in selected or not safe(r):continue
            val=r['text']
            # High density of numerical data, exponents or ambiguous glyphs
            # merits local controlled layout rather than word-level reflow.
            if (r.get('below_header') or r.get('inline') or r.get('math_line') or (r['page']+1 in info.get('legacy_pages',[]) and 'Å' in val)
                or len(re.findall(r'\d+\.\d+',val))>=5 or len(re.findall(r'\d+\s*(?:[μµ]M|mL|mg|nm|MHz|ppm|mmol)',val))>=5):
                add(r)
    info['controlled_blocks']=len(selected)
    info['reading_links']=[dict(pages=v,kinds=k) for _,v,k in links]
    return links

def distribute(orig,t):
    if len(orig)==1:return [t]
    cuts=safe_boundaries(t);pos=0;out=[];running=0
    for j,a in enumerate(orig[:-1]):
        running+=len(a)
        expected=len(t)*running/sum(map(len,orig))
        span=max(3,min(62,(expected-pos)*.30,(len(t)-expected)*.35))
        choices=[x for x in cuts if pos<x<len(t) and abs(x-expected)<=span]
        if not choices:choices=[x for x in cuts if pos<x<len(t)]
        if not choices:return list(orig)
        def score(x):
            c=t[x-1]
            return abs(x-expected)/span+(0 if c in '。！？' else .23 if c in '；，：、' else .82)+(2 if t[x] in '），；。！' else 0)
        end=min(choices,key=score)
        out.append(t[pos:end].strip());pos=end
    return out+[t[pos:].strip()]

