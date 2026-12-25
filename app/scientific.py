"""Unit-aware segmentation and evidence checks. Coordinates and numbers use original glyphs."""
import re,unicodedata
from collections import Counter
from functools import lru_cache
from journal import clean,text
MARK=re.compile(r'\{v\d+\}|</?style\b[^>]*>')
UNIT=r'(?:mmol[ /]L|mL/min|[μµu]mol|mmol|nmol|mol|[μµu]g|mg|kg|[μµu]L|mL|[μµu]M|mM|nM|pM|[μµu]m|nm|Å|cm|mm|°\s?[CF]|kcal(?:/mol)?|kJ(?:/mol)?|MHz|kHz|Hz|ppm|ms|min|bar|s|h|g|K|M|L|%)(?![a-zA-Z])'
NUMBER=r'(?:[−±+–-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][−+-]?\d+)?(?:\s*(?:[×x]\s*10\^?[−+-]?\d+|[±–−-]\s*\d+(?:\.\d+)?))?)'
# No match starts or ends within the number of a placeholder.
PDB=r'(?<![A-Za-z0-9])[1-9](?:[A-Z]{2}[A-Z0-9]|[A-Z]\d[A-Z]|\d[A-Z]{2})(?![A-Za-z0-9])'
SCRIPT=r'(?:[A-Za-zα-ω]{1,4}\^[a-zA-Zα-ω](?:_[a-z]{2,14})?(?:\[[A-Za-z0-9α-ω^]+\]){0,3}|(?:\([μµa-zA-Z/]+\)|[a-z])\^[−-]\d+(?:[a-z]\^[−-]\d+)?)'
IDENT=r'(?:'+PDB+r'|\b(?:[A-Z]{1,6}[-‐‑]\d{3,}[A-Z]?(?:-\d+)?|[A-Z]{2,9}\d+[A-Z][\dA-Za-z]*|\d[A-Z]\d+)(?![a-zA-Z0-9])|\([RSZE]\)-\d+[A-Za-z]?(?![A-Za-z0-9])|\b(?:10\^[−+-]?\d+|[A-Za-z]{1,3}\^[−+-]?\d+)\b)'
URL=r'(?:https?://|www\.)[^\s{}<>，。；（）]+|10\.\d{4,9}/[a-zA-Z0-9_().;:/+-]+|[a-zA-Z0-9_.+-]+@[A-Za-z0-9.-]+\.\w+'
CITE=r'\[\d+(?:\s*[,–—-]\s*\d+)*\]'
ATOM=re.compile(r'\{v\d+\}|</?style\b[^>]*>|'+URL+'|'+CITE+'|'+IDENT+'|'+NUMBER+r'(?:\s*'+UNIT+r')?|[A-Za-zα-ωΑ-Ω]+[A-Za-z0-9α-ωΑ-Ω]*(?:[.‐‑@/_+-][A-Za-z0-9α-ωΑ-Ω]+)*[²³%]?|.',re.S)
ATOM=re.compile(r'(?<![0-9A-Za-z])[1234]D(?![A-Za-z0-9])|'+SCRIPT+'|'+ATOM.pattern,re.S)
NAME=r'(?<![A-Za-z0-9])(?:\([RSZE0-9]{1,4}\)-)?(?:\d+[a-zA-Z]?[-,])+(?=[^ \t\n]{16,})(?=[^ \t\n]*[a-zA-Z]{3})[a-zA-Z0-9−‐()\[\],+/-]*[A-Za-z0-9\])]'
LOCK=re.compile(r'\{v\d+\}|</?style\b[^>]*>|'+URL+'|'+CITE+'|'+NAME+'|'+IDENT+r'|(?<![\dA-Za-z])'+NUMBER+r'\s*'+UNIT+r'|(?<![\w.])[−+-]?\d+\.\d+(?![\d])|(?<![\dA-Za-z])(?:[−-]\d+|[A-Z]{2,8}\d{3,8})(?![a-zA-Z0-9])|[→←↓↑⇒⇄⇌↔±≤≥]')
LOCK=re.compile(SCRIPT+'|'+LOCK.pattern)
CJK=re.compile('[\u3400-\u9fff]')
EXTRA=re.compile(r'[.]{3}|[⋯…]')
def scientific_line(l,foot=False):
    """Keep superscript citations distinct from a number and its exponent."""
    spans=l['spans'];out='';i=0
    size=max(x['size'] for x in spans)
    base=max(spans,key=lambda x:(x['size'],len(x['text'])))['origin'][1]
    while i<len(spans):
        sp=spans[i];v=sp['text'];i+=1
        def raised(s):
            return s['size']<size*.91 and (s['flags']&1 or s['origin'][1]<base-size*.14)
        if raised(sp) and v.strip():
            while i<len(spans) and raised(spans[i]):
                v+=spans[i]['text'];i+=1
            before=out.rstrip();after=spans[i]['text'] if i<len(spans) else ''
            v=v.strip()
            if re.fullmatch(r'[−+-]?\d+(?:[,–−-]\d+)*',v):
                if re.search(r'(?:10|mm|μm|cm|mol|mL|nm|s|kg)$',before) and (v.startswith(('−','-')) or before.endswith('10') or v in ('2','3')):
                    v='^'+v
                elif not (after.startswith(('H','C','N','P','O')) and v in ('1','2','3','13','14','15','17','18','19','31')):
                    v='['+v+'] '
            elif re.fullmatch(r'[a-z]',v) and foot:v=' ['+v+'] '
            elif v in ('+','−','-','2+','3+','4+','2−','3−'):v='^'+v
        elif foot and i==1 and re.fullmatch('[a-g]',v) and sp['size']<size*.91:
            v='['+v+'] '
        out+=v
    out=re.sub(r'(?<=\d)⁻([⁰¹²³⁴⁵⁶⁷⁸⁹]+)',r'^−\1',out)
    out=re.sub(r'(?<=\d)([⁰¹²³⁴⁵⁶⁷⁸⁹]+)',r'^\1',out)
    # One PDF style draws the ring separately, above A. Where an
    # unambiguous signed exponent follows this is not a citation.
    out=re.sub(r'(?<=\d)\s*A\s*[\u030a˚]', ' Å',clean(out.replace('-\xad','-')))
    out=re.sub(r'(?<=\d)\s*[\u030a˚]\s*A\b', ' Å',out)
    return re.sub(r'Å\[(−\d+)\]',r'Å^\1',out)
def atomic_tokens(s):
    units=[]
    for m in ATOM.finditer(s):
        v=m[0]
        if units and (units[-1].rstrip().endswith(('（','(','[','【','《','“','<','>','≥','≤','±','≈'))
                      or v[0] in '，。；：、！？）】,.%)]”》；;:'):
            units[-1]+=v
        else:units.append(v)
    return units
def safe_boundaries(t):
    out=[];pos=0
    for v in atomic_tokens(t):
        pos+=len(v)
        if pos<len(t) and not t[pos].isspace():out.append(pos)
    return out
def atomic_wrap(s,face,size,width):
    @lru_cache(maxsize=512)
    def measure(t):return face.text_length(t,fontsize=size)
    parts=[]
    for v in atomic_tokens(s):
        if measure(v)<=width:parts.append(v);continue
        # A very long chemical name or web address can wrap only at a
        # separator. Never insert a space or discard a symbol.
        if not re.search(r'[-/_.]',v) or len(v)<14:return None
        vitems=re.split(r'(?<=[/‐‑_-])|(?<=\.)(?=[A-Za-z])',v)
        if any(measure(t)>width for t in vitems):return None
        parts+=vitems
    out=[];line='';used=0.
    for v in parts:
        w=measure(v)
        if line and used+w>width:
            out.append(line.rstrip())
            line='';used=0
        if not line:v=v.lstrip()
        line+=v;used+=measure(v)
    if line.strip():out.append(line.rstrip())
    if len(out)>=2 and measure(out[-1])<size*2.5:
        opts=[i for i in safe_boundaries(out[-2]) if i>1 and measure(out[-2][i:]+out[-1])<=min(width,size*6)]
        if opts:
            i=opts[0]
            # A Latin word previously separated by a space must remain separated.
            if not re.search(r'[a-zA-Z0-9]$',out[-2]) or not re.match('[a-zA-Z0-9]',out[-1]):
                out[-1]=out[-2][i:]+out[-1]
                out[-2]=out[-2][:i].rstrip()
    return out
def numeric_text(s):
    # Protect Chinese enumeration punctuation BEFORE NFKC. A ratio
    # followed by a volume, or adjacent decimals, are not thousands.
    s=MARK.sub(' ',clean(s.replace('，',';').replace('、',';')))
    s=re.sub(r'(?<=\d)[‐‑-](?=(?:ms|min|nm|μm|h|kg|mg|mm|mM|μM|mL|s|g)(?![A-Za-z]))',' ',s)
    return re.sub(r'(?<![\d.:A-Za-z])(\d{1,3}(?:,\d{3})+)(?=\.\d+(?:\D|$)|[^\d.,]|[.,](?!\d)|$)',lambda m:m[1].replace(',',''),s)
def numbers(s):
    s=numeric_text(s)
    return Counter(re.findall(r'\d+(?:\.\d+)?',s))
def unit_values(s):
    s=numeric_text(s).replace('µ','μ')
    return Counter(re.sub(r'\s+','',m) for m in re.findall(r'(?<![\d.])\d+(?:\.\d+)?\s*'+UNIT,s))

_REL=re.compile(r'([<>]=?|±|≈)\s*([+\-]?(?:\d+\.\d+|\.\d+|\d+)(?:[eE][+\-]?\d+)?)(?!\d|\.\d)')
def comparisons(s):
    """A count alone misses swapped cutoffs. Preserve each sign/value pair."""
    t=MARK.sub(' ',unicodedata.normalize('NFKC',s)).replace('−','-').replace('≥','>=').replace('≤','<=')
    return Counter(_REL.findall(t))

def repeated_subject(s,t):
    """Classify surplus digits only when repeated identifiers fully explain them."""
    extra=numbers(t)-numbers(s)
    if not extra or numbers(s)-numbers(t) or sum(extra.values())>6:return []
    def names(v):
        v=MARK.sub(' ',re.sub(r'(?<=[a-z])-\s*(?=[a-z])','',v))
        return Counter(re.findall(r'(?<![a-zA-Z0-9])(?:[A-Z][a-zA-Z]{1,18}\d+[a-zA-Z0-9]*|[A-Z]\d[A-Z]\d+|p\d{2})(?![a-zA-Z0-9])',v))
    a=names(s);b=names(t);added=b-a
    if not added or a-b or any(v not in a for v in added):return []
    if numbers(' '.join(added.elements()))!=extra:return []
    return sorted(added)
def lost_sign(s,t):
    """Compare unary negatives only. A compound suffix or range is not a sign."""
    if '−' not in s and '-' not in s:return False
    def flags(v,strict):
        v=numeric_text(v)
        out=Counter()
        for m in re.finditer(r'[−-]\s*(\d+(?:\.\d+)?)',v):
            prefix=v[:m.start()].rstrip()
            if strict:
                if m.start() and v[m.start()-1] not in ' \t\n([=^±<>≤≥≈,;:':continue
                if prefix and prefix[-1].isdigit():continue
                if v[m.start()]=='-' and re.match(r'[-A-Za-z]',v[m.end():]):continue
            out[m[1]]+=1
        return out
    return bool(flags(s,True)-flags(t,False))
def scientific_issues(s,t):
    if not isinstance(t,str) or not t.strip():return ['empty']
    flags=[]
    if Counter(MARK.findall(s))!=Counter(MARK.findall(t)):flags.append('formula')
    elif re.search(r'\^[A-Za-zα-ω]_[a-z]+',s) and Counter(re.findall(SCRIPT,s))!=Counter(re.findall(SCRIPT,t)):flags.append('formula')
    if EXTRA.search(t) and not (EXTRA.search(s) or re.search(r'\.\s*\.\s*\.',s)):flags.append('ellipsis')
    a,b=unit_values(s),unit_values(t)
    if a!=b:flags.append('number/unit')
    if lost_sign(s,t):flags.append('sign')
    if (any(s.count(a)!=t.count(a) for a in '→←↑↓⇒⇄↔') or comparisons(s)!=comparisons(t) or
        Counter(re.findall(r'[≤≥±]',s))!=Counter(re.findall(r'[≤≥±]',t))):flags.append('arrow')
    if numbers(s)!=numbers(t) and 'number/unit' not in flags:
        # Formatting dates with a local month number is legitimate.
        extra=numbers(t)-numbers(s)
        missing=numbers(s)-numbers(t)
        counts=Counter(str(i) for i,w in enumerate('zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty'.split()) for _ in re.finditer(r'\b'+w+r'\b',s,re.I))
        counts['1']+=len(re.findall(r'\bunity\b',s,re.I))
        for n,mon in enumerate('January February March April May June July August September October November December'.split(),1):
            for m in re.finditer(r'(?i)\b'+mon+r'\s+(\d{1,2})(?:\s*[-–]\s*(\d{1,2}))?,?\s+((?:19|20)\d\d)\b',s):
                day=str(int(m[1]))+(r'\s*日?\s*[-–至]\s*'+str(int(m[2])) if m[2] else '')
                if re.search(m[3]+r'\s*年\s*'+str(n)+r'\s*月\s*'+day+r'\s*日',t):
                    counts[str(n)]+=1
            # Day-first dates or a typesetter-protected year. Never exempt
            # prose solely because it contains "received" or "published".
            for m in re.finditer(r'(?i)\b(\d{1,2})\s+'+mon+r'\s*,?\s*((?:19|20)\d\d|\{v\d+\})',s):
                day=int(m[1])
                if not 1<=day<=31:continue
                if m[2].startswith('{'):
                    pattern=r'((?:19|20)\d\d)\s*年\s*'+str(n)+r'\s*月\s*'+str(day)+r'\s*日\s*'+re.escape(m[2])
                    year=re.search(pattern,t)
                    if year and re.search(r'\b'+year[1]+r'\b',s) and re.match(r'(?i)^(received|revised|accepted|published)\b',s):
                        counts[str(n)]+=1;counts[year[1]]+=1
                elif re.search(m[2]+r'\s*年\s*'+str(n)+r'\s*月\s*'+str(day)+r'\s*日',t):
                    counts[str(n)]+=1
            for m in re.finditer(r'(?i)\b'+mon+r'\s+(\d{1,2}),\s*(\{v\d+\})',s):
                if re.search(str(n)+r'\s*月\s*'+str(int(m[1]))+r'\s*日\s*[,，]?\s*'+re.escape(m[2]),t):
                    counts[str(n)]+=1
        if missing or extra-counts:
            flags.append('digits')
    if len(s)>140 and len(t)<len(s)*.14:flags.append('short')
    if (len(s)>260 and not MARK.search(s) and re.search(r'(?:与|和|对|将|通过|使|为|向|及其)\s*[A-Za-z]{1,7}$',t)
         and re.search(r'\b(?:to|of|for|with|by)\s+[A-Za-z]{1,7}$',s)):flags.append('cut')
    if len(s)>115 and not CJK.search(t) and len(re.findall(r'\b[a-z]{3,}\b',MARK.sub('',s)))>12:flags.append('untranslated')
    if Counter(re.findall(IDENT,MARK.sub('',s)))!=Counter(re.findall(IDENT,MARK.sub('',t))):
        def ids(x):return Counter(re.findall(IDENT,MARK.sub(' ',re.sub('[\u3400-\u9fff]',' ',clean(x)))))
        if ids(s)!=ids(t):flags.append('identifier')
    return flags
def protect(s,force=False):
    """Use sparse placeholders for high-risk values, never shadowing layout tokens."""
    occupied=set(MARK.findall(s));saved={};index=701
    def replace(m):
        nonlocal index
        raw=m[0]
        if MARK.fullmatch(raw):return raw
        if not force and (len(raw)<7 and not re.fullmatch(IDENT,raw) and not re.fullmatch(SCRIPT,raw) and
            not re.search(r'^[−±]|^-\d|^[A-Z]{2,8}\d{3,}|[<≥≤]|→|←|↑|↓|[\[\]]|\d[A-Z]\d',raw)):return raw
        while '{v%d}'%index in occupied:index+=1
        k='{v%d}'%index;index+=1
        saved[k]=raw
        return k
    return LOCK.sub(replace,s),saved
def expand(s,mapping):
    return MARK.sub(lambda m:mapping.get(m[0],m[0]),s)
def pieces(s,budget=620):
    """Split long failures at sentence edges only, preserving all characters."""
    if len(s)<=budget:return [s]
    boundaries=[m.end() for m in re.finditer(r'(?<!\bFig)(?<!\bet al)(?<!\bDr)(?<!\bvs)(?<!\bEq)[.;!?](?=\s+(?:[A-Z0-9(]|[a-z]{3,}\s))',s)]
    cuts=[0]
    for end in boundaries+[len(s)]:
        if end-cuts[-1]>budget:
            options=[n for n in boundaries if cuts[-1]<n<end]
            if options:cuts.append(options[-1])
            elif end<len(s):cuts.append(end)
    if cuts[-1]!=len(s):cuts.append(len(s))
    parts=[s[i:j].strip() for i,j in zip(cuts,cuts[1:]) if s[i:j].strip()]
    return parts or [s]

