"""Geometry shared by extraction, layout repair and the final audit.
Only confidently classified regions are taken away from the layout engine.
All page numbers in the public inspection log start at one.
"""
import collections, re, unicodedata
from statistics import median
import pymupdf as pdf

BULLETS = '■▪◼◆●•◾▸▶▉▌▎—–-►▣□▮◊♦◉◈◦∙·❖'
REF = re.compile(r'^(?:(?:\d+(?:\.\d+)*|[ivxlcdm]+)[.:)]?\s*)?(?:references(?:\s+(?:and|&)\s+(?:notes|further reading))?|bibliography|literature\s+cited|works\s+cited|references\s+cited|cited\s+literature|reference list|notes (?:and|&) references|sources and references|参考文献)\s*[:.]?$',re.I)
END = re.compile(r'^(?:(?:\d+[. ]+|[A-Z][. ]+))?(?:appendi(?:x|ces)|supplement(?:ary|al)?(?: materials?| information| data)?|supporting information|acknowledg[e]?ments?|author(?:s)? (?:contributions?|information|details?|affiliations?)|data (?:and code )?availability|competing interests?|declarations?|extended data|additional information|methods|funding|notes|conflicts? of interest|附录)(?:\s+[\w\d.:–-]+){0,7}\s*[:.]?$',re.I)
ISSUE = re.compile(r'^(?:\[(\d{1,3})\]|\((\d{1,3})\)|(\d{1,3})[.)])(?:\s*|$)(?=[A-Z\[À-Ÿ(]|$)')
CUE = re.compile(r'\b(?:19|20)\d\d[a-z]?\b|(?:10\.\d{4,9}/|doi\s*:)|\bet al\.',re.I)
CAP = re.compile(r'^(?:fig(?:ure)?|tab(?:le)?|scheme|chart|graph|box|plate|algorithm)\.?\s*[A-Z]?\d+[A-Za-z]?(?:[.:|\s]|$)',re.I)
AUTH=re.compile(r'^(?:author(?:s)? (?:information|details|affiliations)|information about the authors|corresponding authors?)\s*[:.]?$',re.I)
AEND=re.compile(r'^(?:author contributions?|notes|declarations?|funding|conflicts? of interest|competing interests?|acknowledg[e]?ments?|references|abbreviations(?: used)?|data availability)\s*[:.]?$',re.I)

def clean(t):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',t).replace('\xad','-')).strip()
def text(l):
    return clean(''.join(s['text'] for s in l['spans']))
def head(t):
    t=t.strip(BULLETS+' \t\ufeff\u200b')
    if t.isupper() and re.fullmatch(r'[A-Z ]{8,34}',t) and t.replace(' ','') in ('REFERENCES','BIBLIOGRAPHY'):
        return t.replace(' ','')
    return t
def lines(p):
    return [l for b in p.get_text('dict',flags=0)['blocks'] for l in b.get('lines',()) if l['dir'][0]>.995 and text(l)]
def mid(l):
    r=l['bbox']
    return pdf.Point((r[0]+r[2])/2,(r[1]+r[3])/2)
def joinbox(rs):
    a=pdf.Rect()
    for r in rs:a|=pdf.Rect(r)
    return a
def largest(l):
    ss=[s for s in l['spans'] if s['text'].strip(BULLETS+' \t')]
    return max(ss or l['spans'],key=lambda s:s['size'])
def gutter(ls,w,h,loose=True):
    """Estimate a repeated white gap. A spanning title or figure isn't a column."""
    body=[l['bbox'] for l in ls if .067*h<mid(l).y<.947*h and
          len(text(l))>7 and l['bbox'][2]-l['bbox'][0]>.16*w]
    if len(body)<6:return None
    wide=sum(r[2]-r[0]>.55*w for r in body)
    if wide>.7*len(body):return None
    candidates=[]
    for frac in (.50,.48,.52,.46,.54,.44,.56):
        left=[r for r in body if r[0]<w*(frac-.19) and w*(frac-.125)<r[2]<w*(frac+.015)]
        right=[r for r in body if w*(frac-.015)<r[0]<w*(frac+.105) and r[2]>w*(frac+.18)]
        if min(len(left),len(right))<(3 if loose else 4):continue
        a=sorted(r[2] for r in left)[int((len(left)-1)*.94)]
        b=sorted(r[0] for r in right)[int(len(right)*.06)]
        if 3<b-a<.135*w and .37*w<(a+b)/2<.63*w:
            crossing=sum(1 for r in body if r[0]<a and r[2]>b and r[2]-r[0]<w*.53)
            if crossing<=max(2,len(body)*.08):
                candidates.append((min(len(left),len(right)),len(left)+len(right),-abs(a+b-w),(a+b)/2))
    if not candidates:return None
    return max(candidates)[-1]

def paired_gutter(blocks,w,h):
    """Two aligned short prose columns below a large spanning figure.
    A strongly justified line may be split into single-word PDF runs."""
    candidates=[]
    for b in blocks:
        r=pdf.Rect(b['bbox'])
        if not (.31*w<r.width<.467*w and r.y0>h*.51 and r.y1<h*.955 and r.height>22):continue
        ls=b['lines']
        if len(ls)<3 or min(l['dir'][0] for l in ls)<.99:continue
        if len({round(mid(l).y/3) for l in ls})<3:continue
        v=' '.join(text(l) for l in ls)
        if len(v)<115 or len(re.findall(r'\b[a-z]{3,}\b',v))<10 or CAP.match(v) or '@' in v:continue
        size=median(largest(l)['size'] for l in ls)
        if 7.5<=size<=12:candidates.append((r,size))
    for a,x in candidates:
        for b,y in candidates:
            if (abs(x-y)<.6 and 4<b.x0-a.x1<w*.09 and abs(a.width-b.width)<w*.04
                 and abs(a.y0-b.y0)<4 and abs(a.y1-b.y1)<14 and .41*w<a.x1<.55*w):
                return (a.x1+b.x0)/2

def infer_start(seq):
    """A numbered list needs consecutive hanging entries AND bibliographic evidence."""
    found=[]
    for j,l in enumerate(seq):
        t=text(l);m=ISSUE.match(t)
        if m:found.append((int(next(a for a in m.groups() if a)),j,l['bbox'][0]))
    for pos,(num,j,x) in enumerate(found):
        if num!=1:continue
        chain=found[pos:pos+4]
        if len(chain)<3 or any(n!=1+k or abs(xx-x)>8 for k,(n,_,xx) in enumerate(chain)):continue
        stop=min(len(seq),chain[-1][1]+6)
        sample=' '.join(text(l) for l in seq[j:stop])
        if len(CUE.findall(sample))<3:continue
        if len(re.findall(r'\b[A-Z]\.|et al\.|[Jj]ournal|[Dd]oi|[A-Z]\w+, [A-Z]',sample))<4:continue
        if j and largest(seq[j])['size']>1.16*largest(seq[j-1])['size']:continue
        return j

def boundary(seq,j,top):
    """Avoid cutting even a fraction of a glyph in the preceding line."""
    if j>=len(seq):return top
    y=seq[j]['bbox'][1]
    if not j:return max(0,y-.45)
    prev=max(a['bbox'][3] for a in seq[:j] if mid(a).y<mid(seq[j]).y) if any(mid(a).y<mid(seq[j]).y for a in seq[:j]) else 0
    if prev>y-1.2:
        sp=largest(seq[j])
        return min(sp['origin'][1]-sp['size']*.60,max(prev+.28,y+.15))
    return y-.5

def references(doc,detail=None):
    zones=collections.defaultdict(list)
    active=False
    for i,p in enumerate(doc):
        if p.rotation:active=False;continue
        w,h=p.rect.width,p.rect.height
        ls=lines(p)
        body=[l for l in ls if .048*h<mid(l).y<.924*h]
        if not body:
            active=False
            continue
        br=gutter(body,w,h)
        # After a bibliography a new appendix may start with a decorated
        # title; never treat its full-width blocks as two reference columns.
        if br and any(l['bbox'][0]<br-30 and l['bbox'][2]>br+30 and .105*h<mid(l).y and
                      len(text(l))>26 and largest(l)['size']>8 for l in body):
            if sum(l['bbox'][2]-l['bbox'][0]>.6*w for l in body)>len(body)*.32:br=None
        intervals=[(0,br),(br,w)] if br else [(0,w)]
        for a,b in intervals:
            seq=sorted((l for l in body if a<=mid(l).x<b),key=lambda l:(round(mid(l).y,1),l['bbox'][0]))
            if not seq:continue
            j=next((k for k,l in enumerate(seq) if REF.fullmatch(head(text(l)))),None)
            inferred=False
            if j is None and not active and i>=max(0,len(doc)*.42-1):
                j=infer_start(seq)
                inferred=j is not None
            if j is None and not active:continue
            if not active and i<len(doc)*.36 and not any(CUE.search(text(l)) or ISSUE.match(text(l)) for l in seq[j+1:]):
                continue
            if active and j is None:
                # A figure-only page after the bibliography, an appendix
                # header or a new section at the top ends protection.
                top=[l for l in seq[:15] if mid(l).y>h*.078]
                first=top[0] if top else seq[0]
                heading=head(text(first));ss=largest(first)
                if (re.match(r'^(?:[A-Z](?:[.]\d+)*[.:]\s+[A-Z]|Appendix\b)',heading) and
                    (ss['size']>=11 or (ss['flags']&16 and ss['size']>=9.5)) and len(heading)<108):
                    active=False
                    continue
                if (not any(CUE.search(text(l)) or ISSUE.match(text(l)) for l in seq)
                    and (any(CAP.match(text(l)) for l in seq) or len(seq)<4)):
                    active=False;continue
            active=True
            skip=(j+1 if j is not None else 0)
            above=[l for l in seq[:j] if mid(l).y>.077*h and len(text(l))>4] if j is not None else []
            top=boundary(seq,j,0) if above else 0
            bottom=h
            for q in range(skip,len(seq)):
                l=seq[q];t=head(text(l));sp=largest(l)
                end=(END.fullmatch(t) and (sp['flags']&16 or sp['size']>=8.4 or t.isupper()))
                end=end or re.match(r'^(?:Open Access\s+This (?:article|work)|Publisher.s note\b|© The Author)',t,re.I)
                if not end:continue
                before=[s for s in seq[:q] if mid(s).y>.07*h and len(text(s))>7]
                bottom=boundary(seq,q,h) if before else 0
                active=False;break
            if bottom>top:
                zones[i].append(pdf.Rect(a,top,b,bottom))
                if detail is not None and j is not None:
                    detail.append({'page':i+1,'mode':'numbered' if inferred else 'heading','start_y':round(top,2)})
        if len(zones.get(i,()))==2 and all(r.y0==0 and r.y1==h for r in zones[i]):zones[i]=[p.rect]
        elif br and len(zones.get(i,()))==2:
            # Preserve page numbers centred on a gutter exactly once.
            left,right=zones[i]
            if left.y1==h and right.y1==h:
                footer=[l for l in ls if l['bbox'][1]>.91*h and l['bbox'][0]<br<l['bbox'][2] and re.fullmatch(r'\d{1,5}',text(l))]
                if footer:
                    newx=min(l['bbox'][0] for l in footer)-.6
                    if all(l['bbox'][2]<newx or l['bbox'][0]>br for l in body if mid(l).y>=max(left.y0,right.y0)):
                        left.x1=newx;right.x0=newx
        # Do not slice through a running title at the top of a column.
        # Keep its whole title on one side of the bibliography mask.
        for r in zones.get(i,()):
            if r.y0>0 or r.width>=w*.96:continue
            span=[l for l in ls if mid(l).y<.078*h and
                    (l['bbox'][0]<r.x0<l['bbox'][2] or l['bbox'][0]<r.x1<l['bbox'][2])]
            if not span:continue
            below=max(l['bbox'][3] for l in span)+.5
            if not any(l not in span and mid(l) in r and l['bbox'][1]<below for l in ls):
                r.y0=below
    return zones

def isolated(rect,ls,own=None):
    """Keep a redaction away from its neighbours, including overhanging superscripts."""
    if own is None:own={id(l) for l in ls if mid(l) in rect}
    cuts=pdf.Rect(rect)
    for l in ls:
        if id(l) in own:continue
        r=pdf.Rect(l['bbox'])
        if not r.intersects(cuts):continue
        if r.y1<=rect.y0+3:cuts.y0=max(cuts.y0,r.y1+.12)
        elif r.y0>=rect.y1-3:cuts.y1=min(cuts.y1,r.y0-.12)
        elif r.x1<=rect.x0+2:cuts.x0=max(cuts.x0,r.x1+.1)
        elif r.x0>=rect.x1-2:cuts.x1=min(cuts.x1,r.x0-.1)
        else:return None
    return cuts if not cuts.is_empty and cuts.height>2 else None

def running_margins(doc):
    """Detect identical running titles and date/page footers, not body lines."""
    keys=collections.defaultdict(list)
    # Multi-line publication footers can sit above the ordinary margin.
    # Require the same citation, location and DOI on at least three pages.
    for i,p in enumerate(doc):
        if p.rotation:continue
        for block in p.get_text('dict',flags=0)['blocks']:
            rect=pdf.Rect(block['bbox'])
            if rect.y0<p.rect.height*.90 or rect.height>32 or rect.width<p.rect.width*.42:continue
            rows=block.get('lines',[])
            if not rows or len(rows)>4:continue
            label=''.join(re.sub(r'\s+', '', text(l)) for l in rows if not text(l).strip()==str(i+1))
            if not re.search(r'10\.\d{4,9}/\S+',label) or len(label)<45:continue
            keys[('doi-footer',round(rect.y0/4),label)].append((i,rect))
    for i,p in enumerate(doc):
        if p.rotation:continue
        w,h=p.rect.width,p.rect.height
        ls=lines(p)
        # A two-line running head above a short, italic methods heading
        # is an important layout anchor. Removing it may cause the detector
        # to split the first body line into several partial words. Leave
        # this anchor in place and bypass inference in segments.protected.
        anchor=any(mid(l).y<h*.066 and re.fullmatch(r"[A-Z][A-Za-z-]+ et al\.",text(l)) for l in ls)
        for l in ls:
            y=mid(l).y
            if anchor and y<h*.074:continue
            if not (y<h*.074 or y>h*.945):continue
            t=text(l)
            byline=re.fullmatch(r"[A-Z][A-Za-z-]+ et al\.",t)
            if not (16<=len(t)<=155 or byline) or largest(l)['size']>10.5:continue
            if any(re.search(k,t,re.I) for k in (r'\b(?:abstract|summary|introduction)\b',r'^\[?\d+[.)\]]\s+\w+,')):continue
            key=re.sub(r'^\d+\s+|\s+\d+$','',t)
            if not ((len(key)>13 or byline) and re.search(r'[a-zA-Z]{3}',key)):continue
            keys[(y>h*.945,key)].append((i,pdf.Rect(l['bbox'])))
    results=collections.defaultdict(list)
    for group in keys.values():
        if len(set(i for i,r in group))<3:continue
        for i,r in group:
            rect=isolated(r+(-.18,-.15,.2,.16),lines(doc[i]))
            if rect and not any(rect.intersects(q) for q in results[i]):results[i].append(rect)
    return results

def author_areas(doc,ref):
    """Preserve author lists, addresses and identifiers, stopping before prose."""
    result=collections.defaultdict(list)
    active=False
    for i,p in enumerate(doc):
        if p.rotation:active=False;continue
        w,h=p.rect.width,p.rect.height
        ll=lines(p);blocked=ref.get(i,[])
        if i<2:
            blocks=p.get_text('dict',flags=0)['blocks']
            for z in blocks:
                s=' '.join(text(l) for l in z['lines'])
                r=pdf.Rect(z['bbox'])
                if (r.y0>h*.36 or r.y1>h*.75 or r.width<w*.35 or
                        re.search(r'(?i)\b(?:abstract|summary|introduction|keywords|background|results|methods)\b',s)):continue
                namecount=len(re.findall(r'\b[A-Z][a-z]{2,}(?:\s[A-Z]\.)?\s[A-Z][a-z-]{2,}',s))
                aff=len(re.findall(r'\b(?:University|Institute|Department|Center|School|College|Hospital|Laboratory|USA|China|Germany)\b',s))
                piped=i==0 and s.count('|')>=3 and r.y1<h*.45 and (
                    (namecount>=4 and len(s.split())<namecount*6+10 and len(re.findall(r'[a-z]\d+',s))>=3)
                    or (aff>=3 and s.count(',')>=5 and len(re.findall(r'\b\d+[A-Z]',s))>=3))
                if (piped or (s.count(',')>=4 and namecount>=4 and len(s.split())<namecount*7+12)
                       or aff>=6 and s.count(',')>=6 and len(z['lines'])>=3):
                    box=isolated(r+(-.55,-.45,.55,.5),ll)
                    if box is not None and not any(box.intersects(x) for x in blocked):result[i].append(box)
        if not active and not any(AUTH.fullmatch(head(text(l))) for l in ll):continue
        g=gutter(ll,w,h)
        # A mid-page transition to the bibliography may change column widths.
        # Use the same empty gutter for both zones; otherwise a few points of
        # padding can cause the entire continuation of the author list to fail.
        if g:
            for region in blocked:
                edge=region.x0 if region.x0>0 else region.x1
                if abs(edge-g)<w*.035 and not any(
                    l['bbox'][0]<edge<l['bbox'][2] and h*.078<mid(l).y<h*.946
                    for l in ll if not any(mid(l) in z for z in blocked)):
                    g=edge
                    break
        for a,b in ([(0,g),(g,w)] if g else [(0,w)]):
            seq=sorted((l for l in ll if a<=mid(l).x<b and h*.078<mid(l).y<h*.946),key=lambda l:mid(l).y)
            if not seq:continue
            j=next((j for j,l in enumerate(seq) if AUTH.fullmatch(head(text(l)))),None)
            if not active and j is None:continue
            j=0 if active else j
            stop=next((k for k in range(j,len(seq)) if AEND.fullmatch(head(text(seq[k]))) or
                       any(mid(seq[k]) in r for r in blocked)),len(seq))
            part=seq[j:stop];active=stop==len(seq)
            if not part:continue
            if not re.search(r'(?i)orcid\.org|e[- ]?mail|correspond|@[A-Z0-9.-]+\.|university|institute|united states|department',' '.join(map(text,part))):
                active=False;continue
            y0=max(part[0]['bbox'][1]-.5,h*.077)
            y1=min(part[-1]['bbox'][3]+.5,seq[stop]['bbox'][1]-.4 if stop<len(seq) else h*.95)
            if y1>y0+5 and not any(r.intersects(pdf.Rect(a,y0,b,y1)) for r in blocked):
                area=pdf.Rect(a,y0,b,y1)
                result[i]=[r for r in result[i] if not r.intersects(area)]+[area]
    return result

