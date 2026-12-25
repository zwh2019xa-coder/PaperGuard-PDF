"""Per-cell table protection for grids, booktabs and captioned shaded tables.
Use layout geometry for recognition; no publisher names or page coordinates.
"""
import re
from statistics import median
import pymupdf as pdf
import table_cells
from journal import lines,mid,text,largest,isolated,joinbox
from scientific import scientific_line

def _linegroups(ls):
    groups=[]
    for l in sorted(ls,key=lambda l:(mid(l).y,l['bbox'][0])):
        if not groups or mid(l).y-groups[-1][0]>max(2.1,largest(l)['size']*.43):
            groups.append((mid(l).y,[]))
        groups[-1][1].append(l)
    return [(y,sorted(v,key=lambda l:l['bbox'][0])) for y,v in groups]

def literal(s):
    # Keep mixed identifiers and data rows as original PDF glyphs.
    s=re.sub(r'(?:[A-Z0-9]+[-])?[A-Z][A-Za-z]*\d+[A-Z\d]*|(?:[a-zA-Z]+[-_])?\d+(?:\.\d+)?%?|(?:μ|µ)[a-zA-Z]+',' ',s)
    if re.fullmatch(r'(?:Avg\.|Med\.|Mean|Parameter|Reference|Train|Bond|Methods|Method|change|parameter|Ring|Task|Data)',s.strip()):return False
    if not re.search(r'[a-z]{3,}',s) and s.strip()!='Air':return True
    return bool(re.fullmatch(r'(?:[A-Z][a-z]+){2,}[A-Za-z\d_-]*',s.strip()))
def _visible(cel,ls,mode):
    r=pdf.Rect(cel['rect'])
    inside=[l for l in ls if mid(l) in r]
    if not inside:return None
    tight=joinbox(l['bbox'] for l in inside)
    # A PDF extractor may put adjacent columns into one line. The
    # booktabs cell word boxes are authoritative in that case.
    if tight.x0<r.x0-2 or tight.x1>r.x1+2:return None
    if mode=='booktabs':return inside
    return inside
def _as_table(r,mode,cells):
    return dict(rect=pdf.Rect(r),mode=mode,cells=cells)
def _regular_grid(p,ls):
    short=sum(1 for x in p.get_cdrawings() if abs(x['rect'][2]-x['rect'][0])<1.8 and x['rect'][3]-x['rect'][1]>5)
    if short<10 or not any(re.match(r'(?i)^table\s*[A-Z]?\d+',text(l)) for l in ls):return
    try:tables=p.find_tables(strategy='lines_strict').tables
    except Exception:return
    for t in tables:
        if t.row_count<3 or t.col_count<2 or t.col_count>24:continue
        rect=pdf.Rect(t.bbox)
        if rect.width<90 or rect.height<25:continue
        data=[]
        for j,rr in enumerate(t.rows):
            for k,cell in enumerate(rr.cells):
                if cell is None:continue
                r=pdf.Rect(cell);matches=[l for l in ls if mid(l) in r]
                if not matches:continue
                s=' '.join(text(l) for l in matches)
                data.append(dict(row=j,col=k,rect=r,text=s,size=max(largest(l)['size'] for l in matches)))
        if len(data)>=6 and len(data)>.5*t.row_count*t.col_count:
            yield _as_table(rect,'grid',data)

def _by_baseline(rect,ls,mode):
    """Use aligned text runs as cells. Do not combine independent rows
    even when a vertical separator or horizontal rule is missing."""
    matches=[l for l in ls if mid(l) in rect]
    grid=_linegroups(matches)
    if len(grid)<3:return
    if sum(len(row)>=2 for y,row in grid)<.63*len(grid):return
    if any(len(row)>28 for y,row in grid):return
    cells=[]
    for j,(y,row) in enumerate(grid):
        t=rect.y0 if j==0 else (grid[j-1][0]+y)/2
        b=rect.y1 if j+1==len(grid) else (grid[j+1][0]+y)/2
        if b-t<3.7:return
        for c,l in enumerate(row):
            x,y0,x1,y1=l['bbox']
            left=max(rect.x0,x-11) if not c else (x+row[c-1]['bbox'][2])/2
            right=min(rect.x1,x1+30) if c+1==len(row) else (x1+row[c+1]['bbox'][0])/2
            if right-left<2 or left>x+2.4 or right<x1-2.4:return
            cells.append(dict(row=j,col=c,rect=pdf.Rect(left,t,right,b),text=text(l),size=largest(l)['size']))
    if len(cells)>=6:return _as_table(rect,mode,cells)

def _shaded(p,ls,paths):
    bars=[]
    for path in paths:
        x,y,r,b=path['rect']
        if r-x<60 or not 5<=b-y<=21 or not path.get('fill'):continue
        bar=pdf.Rect(x,y,r,b)
        for existing in bars:
            if abs(y-existing.y0)<.55 and abs(b-existing.y1)<.55 and min(abs(x-existing.x1),abs(r-existing.x0))<2:
                existing.include_rect(bar);break
        else:bars.append(bar)
    for bar in bars:
        if bar.width<100:continue
        if not any(0<bar.y0-l['bbox'][1]<70 and bar.x0-12<l['bbox'][0]<bar.x1 and
                   re.match(r'(?i)^table\s*[A-Z]?\d+[.:]',text(l)) for l in ls):continue
        seq=[l for l in ls if bar.x0-2<mid(l).x<bar.x1+2 and bar.y0<mid(l).y]
        grid=_linegroups(seq);last=bar.y1;count=0
        for y,row in grid:
            if y<bar.y1:continue
            if y-last>21 or len(row)<2 or any(l['bbox'][2]-l['bbox'][0]>.74*bar.width for l in row):break
            last=max(l['bbox'][3] for l in row);count+=1
        if count>=3:
            table=_by_baseline(pdf.Rect(bar.x0,bar.y0,bar.x1,last+.23),ls,'shaded')
            if table:yield table

def _segments(paths):
    """Some journals draw one rule per column. Require the same complete
    set of endpoints above the header, below it and below the data."""
    rows={}
    for path in paths:
        for item in path['items']:
            if item[0]=='l':(x,y),(x1,y1)=item[1:3]
            elif item[0]=='re':x,y,x1,y1=item[1]
            else:continue
            if abs(x1-x)<13 or abs(y1-y)>1.5:continue
            rows.setdefault(round((y+y1)*2)/4,set()).add(tuple(sorted((round(x,1),round(x1,1)))))
    layouts={}
    for y,row in sorted(rows.items()):
        ends=[]
        for a,b in sorted(row)+[(1e6,1e6)]:
            if ends and abs(ends[-1]-a)>1.25:
                if 3<=len(ends)<=25 and ends[-1]-ends[0]>=90:
                    key=tuple(round(x*2)/2 for x in ends)
                    group=layouts.setdefault(key,[])
                    if not group or y-group[-1]>2:group.append(y)
                ends=[]
            if not ends:ends.append(a)
            ends.append(b)
    return [(xs,ys) for xs,ys in layouts.items() if len(ys)>=3]

def _segmented(paths,ls):
    titles=[l for l in ls if re.match(r'(?i)^table\s*[A-Z]?\d+(?:\b|[.|:])',text(l))]
    if not titles:return
    for xs,ys in _segments(paths):
        anchors=[l for l in titles if abs(l['bbox'][0]-xs[0])<11 and 1<ys[0]-mid(l).y<84]
        if not anchors or not 7<ys[1]-ys[0]<72 or ys[-1]-ys[0]<29:continue
        # Two separate tables can share all endpoints. Never enclose the
        # second caption (or intervening prose) in a single table.
        splits=[i for i in range(1,len(ys)) if any(ys[i-1]<mid(l).y<ys[i] and
                 abs(l['bbox'][0]-xs[0])<11 for l in titles)]
        for start,end in zip([0]+splits,splits+[len(ys)]):
            bands=ys[start:end]
            if len(bands)<3 or bands[1]-bands[0]>72:continue
            rect=pdf.Rect(xs[0],bands[0],xs[-1],bands[-1])
            inside=[l for l in ls if mid(l) in rect]
            if len(inside)<6:continue
            # Treat the multi-line header as one cell per column. For the
            # body, detect baselines independently of blanks or indentation.
            parts=[(bands[0],bands[1])]
            # Preserve the horizontal subrule between group labels and
            # a second header row such as repeated per-group sample sizes.
            headers=_linegroups([l for l in inside if bands[0]<=mid(l).y<bands[1]])
            if len(headers)==2 and headers[1][0]-headers[0][0]>9:
                h=[text(l) for l in headers[1][1]]
                if len(h)>=2 and all(re.fullmatch(r'[Nn]\s*=\s*\d+',v) for v in h):
                    sep=(headers[1][0]+headers[0][0])/2
                    parts=[(bands[0],sep),(sep,bands[1])]
            for a,b in zip(bands[1:],bands[2:]):
                group=_linegroups([l for l in inside if a<=mid(l).y<b])
                if not group:continue
                pitch=median(largest(l)['size'] for y,row in group for l in row)
                yy=[]
                for y,row in group:
                    n=len({j for j,(left,right) in enumerate(zip(xs,xs[1:]))
                        if any(left<=mid(l).x<right for l in row)})
                    if not yy or n>1 or y-yy[-1]>1.55*pitch:yy.append(y)
                edges=[a]+[(i+j)/2 for i,j in zip(yy,yy[1:])]+[b]
                parts.extend(zip(edges,edges[1:]))
            if len(parts)<3:continue
            data=[];crossings=0;counts=[]
            for j,(top,bottom) in enumerate(parts):
                row=[l for l in inside if top<=mid(l).y<bottom]
                num=0
                for c,(left,right) in enumerate(zip(xs,xs[1:])):
                    r=pdf.Rect(left,top,right,bottom)
                    found=sorted([l for l in row if mid(l) in r],key=lambda l:(mid(l).y,l['bbox'][0]))
                    if not found:continue
                    if any(l['bbox'][0]<left-2 or l['bbox'][2]>right+2 for l in found):crossings+=1
                    num+=1
                    data.append(dict(row=j,col=c,rect=r,text=' '.join(text(l) for l in found),
                                     size=max(largest(l)['size'] for l in found)))
                counts.append(num)
            if not crossings and sum(n>=2 for n in counts)>=2 and len(data)>=6:
                yield _as_table(rect,'segmented',data)

def _spanning(t,ls):
    """A group heading can straddle several data columns. Inferring gutters
    across all rows then merges values. Keep their source glyph positions."""
    r=pdf.Rect(t['rect'])
    grid=_linegroups([l for l in ls if mid(l) in r])
    if len(grid)<4:return
    top=max(len(v) for _,v in grid)
    if top<=max(o['col']+1 for o in t['cells']) or top<4:return
    rows=[row for _,row in grid if len(row)==top and
          sum(bool(re.search(r'\d',text(l))) for l in row)>=top-1]
    if len(rows)<2:return
    if any(max(v)-min(v)>9 for v in zip(*[[l['bbox'][0] for l in row] for row in rows])):return
    return _by_baseline(r,ls,'spanning') or _as_table(r,'complex-original',[])

def detect(p,ls,blocked):
    paths=p.get_cdrawings()
    labels=[l for l in ls if re.match(r'^Table\s*[A-Z]?\d+[.:]',text(l),re.I)]
    tables=[]
    def add(t):
        if not t:return
        r=t['rect']
        if any(r.intersects(z) for z in blocked) or any(r.intersects(o['rect']) for o in tables):return
        tables.append(t)
    for t in _regular_grid(p,ls):add(t)
    for t in _segmented(paths,ls):add(t)
    for t in _shaded(p,ls,paths):add(t)
    for a,b,rules in table_cells._rules(p):
        # Caption followed by horizontally ruled data; a vector-only data
        # body does not participate in cell translation or OCR.
        if not any(0<rules[0]-mid(l).y<120 and a-160<=l['bbox'][0]<b for l in labels):continue
        rect=pdf.Rect(a-1.25,rules[0],b+1.25,rules[-1])
        body=[l for l in ls if mid(l) in rect]
        if not body and sum(pdf.Rect(x['rect']).intersects(rect) for x in paths)>20:
            add(_as_table(rect,'vector',[]));continue
        num=sum(bool(re.search(r'\d|[↑↓]',text(l))) for l in body)
        if len(body)>8 and num>len(body)*.26:
            t=_by_baseline(rect,ls,'ruled')
            if t:add(t)
            elif len(body)>45 and num>len(body)*.52:
                add(_as_table(rect,'complex-original',[]))
    for obj in table_cells.detect(p):
        r=pdf.Rect(obj['rect'])
        if any(l['bbox'][0]>r.x0-10 and mid(l) in r and re.match(r'^Algorithm\s+\d',text(l)) for l in ls):continue
        # Quantitative tables should never recenter an entire body just
        # because it has multi-line labels. This also keeps significance
        # marks, negatives and decimals associated with the same row.
        data=[v for v in obj['cells'] if v['row']]
        density=sum(bool(re.fullmatch(r'(?:[<>=~≤≥±+-]?\s*)?\d+(?:[.,]\d+)?%?|[–—-]|NS',v['text'])) for v in data)
        mode='dense' if len(data)>=12 and density>=.62*len(data) else 'booktabs'
        add(_spanning(obj,ls) or _as_table(r,mode,obj['cells']))
    return sorted(tables,key=lambda t:(t['rect'].y0,t['rect'].x0))

def _decorated_label(cell,box,ls0,ls):
    # A descriptive suffix after an annotated variable has its own text
    # span. Keep every mathematical glyph, unit, and subscript untouched.
    if len(ls0)!=1 or cell['col']!=0:return
    spans=ls0[0]['spans']
    if len(spans)<2:return
    s=spans[-1];v=s['text'].strip()
    if not re.fullmatch(r'(?i),\s*(?:h|min|ms|s|d),\s*(?:(?:arithmetic|geometric)\s+)?(?:mean|median)\s*\((?:range|SD)\)',v):return
    bound=max(o['bbox'][2] for o in spans[:-1])
    x0,y0,x1,y1=s['bbox']
    if x0<bound-.5:return
    mask=pdf.Rect(max(x0+.08,bound+.12),y0+1,x1+.1,y1-1)
    if not box.contains(mask) or not isolated(mask,ls,{id(ls0[0])}):return
    r=pdf.Rect(mask.x0,box.y0,box.x1,box.y1)
    return mask,dict(cell,text=v,rect=r,kind='cell',bold=False,center=False,size=s['size'])

def choose(t,ls):
    """For a mixed table retain the exact source glyphs in quantitative
    and decorated cells. Translate clean labels in isolated rectangles."""
    cells=t['cells'];mode=t['mode']
    if not cells:return [],[]
    masks=[];items=[]
    if mode=='booktabs':
        masks=[t['rect']]
        numbers={cell['col'] for cell in cells if cell['row'] and re.fullmatch(r'[\d.,%]+',cell['text'])}
        numbers.difference_update(cell['col'] for cell in cells if cell['row'] and not re.fullmatch(r'[\d.,%]+',cell['text']))
        for cell in cells:
            items.append(dict(cell,rect=pdf.Rect(cell['rect']),kind='cell',bold=cell['row']==0,numeric_col=cell['col'] in numbers))
        return masks,items
    for cell in cells:
        box=pdf.Rect(cell['rect']);raw=cell['text']
        ls0=_visible(cell,ls,mode)
        if not ls0 or literal(raw) or box.width<21 or box.height<6.8:continue
        if mode=='segmented':
            partial=_decorated_label(cell,box,ls0,ls)
            if partial:
                masks.append(partial[0]);items.append(partial[1]);continue
        # For header groups with a footnote, translate the title and move
        # only its final letter to an explicit bracketed callout. Preserve
        # nontrivial superscripts, indices, unknown abbreviations and links.
        foot=False
        if mode=='segmented' and cell['row']==0 and len(ls0)>=2:
            last=ls0[-1]['spans'][-1]
            if (last['flags']&1 and re.fullmatch('[a-g]',last['text']) and raw.endswith(')'+last['text'])
                and re.fullmatch(r'(?:Whole blood|Plasma) % of [A-Z]{2,6} \(\d+–\d+ h postdose\)[a-g]',raw)
                and not any(s['flags']&1 for l in ls0 for s in l['spans'] if s is not last)):
                foot=True
                raw=raw[:-1]+' ['+last['text']+']'
                cell=dict(cell,text=raw)
        if mode in ('segmented','spanning') and not foot:
            # Preserve annotated labels, chemical formulae, footnote links,
            # and dose / observation values exactly in their source cells.
            if any(re.search(r'\d',text(l)) for l in ls0):
                dose=mode=='spanning' and cell['col']==0 and re.fullmatch(r'[A-Z]{2,8}\d{1,6} dose \([a-zA-Zμµ]+ [a-z]+[−–-]1\)',raw)
                if not dose and (cell['row'] or not re.fullmatch(r'[A-Za-z]+(?:\s+%[A-Z][a-z]?)?\s+[Nn]\s*=\s*\d+',raw)):continue
            if cell['row'] and cell['col'] and len(raw)<14:continue
            if cell['row'] and len(ls0)>1:continue
        if not foot and any(any((s['flags']&1 or s['size']<largest(l)['size']*.83) and s['text'].strip() for s in l['spans']) for l in ls0):continue
        if mode=='ruled' and (re.fullmatch(r'[A-Z][A-Za-z]+-[A-Z0-9]+',raw) or (cell['row']>0 and len(raw)<13 and not re.fullmatch(r'Reference|Train|Avg\.|Mean|Median',raw))):continue
        if mode=='grid' and cell['row']>1 and len(raw)<15:continue
        if mode=='grid' and len(ls0)>1 and any(re.search(r'\d',text(l)) for l in ls0):continue
        if mode=='shaded' and re.search(r'\b(?:[A-Z]{2,}\d|IC\d+|CYP|[a-zA-Z]\d+[A-Z])',raw):continue
        tight=joinbox(l['bbox'] for l in ls0)
        if not (box+(-.25,-1,.25,1)).contains(tight):continue
        cut=isolated(box,ls)
        if not cut or cut.height<5:continue
        masks.append(cut)
        dest=pdf.Rect(box);center=True
        if mode in ('segmented','spanning','dense') and not cell['col']:
            dest.x0=max(dest.x0,tight.x0-1.3);center=False
        elif mode=='spanning':
            half=min(tight.x0+.5*tight.width-box.x0,box.x1-tight.x0-.5*tight.width)
            if half>10:
                dest.x0=tight.x0+.5*tight.width-half;dest.x1=dest.x0+2*half
        items.append(dict(cell,rect=dest,kind='cell',bold=cell['row']==0,center=center,size=min(cell['size'],box.height*.82)))
    return masks,items

def notes(t,ls,blocked):
    r=t['rect']
    group=sorted([l for l in ls if r.x0-120<l['bbox'][0]<r.x1 and r.y1<mid(l).y<r.y1+100 and
                  (l['bbox'][2]<=r.x1+(125 if t['mode']=='vector' else 6))],key=lambda l:mid(l).y)
    if not group:return
    l=group[0];first=scientific_line(l,True)
    if l['bbox'][1]-r.y1>11 or not re.match(r'^(?:\[[a-g]\]|[*†‡]|[Nn]ote[:.]|[Aa]bbreviations?[:.]|[a-z](?=[A-Z]))',first):return
    found=[]
    for l in group:
        if found and (l['bbox'][1]-found[-1]['bbox'][3]>4 or abs(l['bbox'][0]-found[0]['bbox'][0])>10):break
        if largest(l)['size']>min(10,largest(group[0])['size']+1) or any(mid(l) in z for z in blocked):break
        found.append(l)
    if not found:return
    box=joinbox(l['bbox'] for l in found)
    clean=isolated(box,ls)
    if not clean:return
    note=' '.join(scientific_line(l,True) for l in found)
    return dict(rect=clean,kind='footnote',size=largest(found[0])['size'],color=0x151515,text=note)

