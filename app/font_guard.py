"""Recover misencoded symbols in legacy CFF subsets in the working copy.

Only a reviewed shape AND the corresponding legacy encoding identify a
symbol. Never guess based on the font family, surrounding prose or a
particular article. Preserve a supplied Unicode map unless it is a proven
single-character identity mapping to a different reviewed outline.
"""
import io,hashlib,re,collections

# Digests of reviewed outline operations, not source fonts. cid/name is also
# checked, since some common glyphs share an outline with ordinary letters.
REVIEWED={
 ('two','3013296ac23f327dfcf7d614'):'−',
 ('three','da6a741932b36e8d0e84a85c'):'×',
 ('five','5e75abda713d7060a48ce00a'):'=',
 ('comma','b61d414baa4ad3ac9a372a62'):'∼',
 ('period','b8429ad80ae9c8c316378c48'):'>',
 ('five','4f375ee4b58708bc8e32f4b2'):':',
 ('a','a3f524a5a39430289ca95c74'):'α',
 ('b','a1c2a3f6e279854eac1a7560'):'β',
 ('d','094dd352defaedd37e888451'):'δ',
 ('x','be5caa4b910de6d00bd0730d'):'χ',
 ('x','6bd14fab28d09e29360f8358'):'χ',
 ('a','ab7232dbba7adcf16b46c233'):'α',
 ('b','3dc2e9a7ca5d8aaf9902157f'):'β',
 ('d','d9e27dc41eccfd81a5978c5b'):'δ',
 ('m','f5f8955ddd2190a4a17147cb'):'μ',
 ('p','f184acf0769dab2ea3ee2496'):'π',
}
def cmap(pairs):
    lines=['/CIDInit /ProcSet findresource begin','12 dict begin','begincmap',
           '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
           '/CMapName /LegacySymbol-UCS def','/CMapType 2 def','1 begincodespacerange',
           '<00> <FF>','endcodespacerange',str(len(pairs))+' beginbfchar']
    lines.extend('<%02X> <%04X>'%(ord(a),ord(b)) for a,b in sorted(pairs.items()))
    return '\n'.join(lines+['endbfchar','endcmap','CMapName currentdict /CMap defineresource pop','end','end']).encode('ascii')

def inspect_font(doc,xref):
    from fontTools.cffLib import CFFFontSet
    from fontTools.pens.recordingPen import RecordingPen
    from fontTools.agl import toUnicode
    raw=doc.extract_font(xref)[3]
    if not raw or len(raw)>32768:return {},False
    fonts=CFFFontSet()
    fonts.decompile(io.BytesIO(raw),None)
    face=fonts[fonts.fontNames[0]]
    if len(face.charset)>40:return {},False
    mapping={};suspect=False
    for glyph in face.charset:
        if glyph in ('.notdef','space'):continue
        char=toUnicode(glyph)
        if len(char)!=1 or not char.isascii():continue
        pen=RecordingPen()
        face.CharStrings[glyph].draw(pen)
        digest=hashlib.sha256(repr(pen.value).encode('ascii')).hexdigest()[:24]
        if (glyph,digest) in REVIEWED:
            mapping[char]=REVIEWED[glyph,digest]
        elif char.isdigit() and 0<len(pen.value)<=11:
            points=[pt for _,row in pen.value for pt in row]
            if points and (max(y for x,y in points)-min(y for x,y in points))<260:
                suspect=True
    if mapping:mapping[' ']=' '
    return mapping,suspect

def paired_brackets(doc,xref):
    """In some math subsets the bracket glyphs are encoded as a fraction
    and a control character. Require the custom encoding AND both outlines."""
    from fontTools.cffLib import CFFFontSet
    from fontTools.pens.recordingPen import RecordingPen
    code=doc.xref_get_key(xref,'Encoding/Differences')[1]
    if re.sub(r'\s+','',code)!='[2/C138189/onehalf222/Thorn240/eth]':return {}
    data=doc.extract_font(xref)[3]
    if not data or len(data)>32768:return {}
    fs=CFFFontSet();fs.decompile(io.BytesIO(data),None);face=fs[fs.fontNames[0]]
    checked={'onehalf':'168067ed8012f9282c122d99','C138':'6244b2d90a2e420c1f89c280',
             'Thorn':'42412fd504944455c49cb606','eth':'6a57c4966188f4b99005c9ac'}
    for name,digest in checked.items():
        pen=RecordingPen();face.CharStrings[name].draw(pen)
        if hashlib.sha256(repr(pen.value).encode('ascii')).hexdigest()[:24]!=digest:return {}
    # Leave the legacy equation number tags intact for the layout detector.
    return {chr(2):']',chr(189):'[',chr(222):'Þ',chr(240):'ð',' ':' '}

def repair(doc,info):
    byfont=collections.defaultdict(set)
    for p in doc:
        for row in p.get_fonts():
            xref,ext,kind,name,_,encoding=row[:6]
            if (ext=='cff' and kind=='Type1' and
                    ((not encoding and doc.xref_get_key(xref,'FirstChar')[1]=='2' and doc.xref_get_key(xref,'LastChar')[1]=='240')
                     or (encoding=='WinAnsiEncoding' and doc.xref_get_key(xref,'ToUnicode')[0]=='null')
                     or doc.xref_get_key(xref,'ToUnicode')[0]=='xref' and
                        doc.xref_get_key(xref,'FirstChar')==doc.xref_get_key(xref,'LastChar'))):
                byfont[xref].add(p.number+1)
    info['symbol_fonts']=[];warn=set()
    for xref,pages in byfont.items():
        try:
            brackets=paired_brackets(doc,xref) if doc.xref_get_key(xref,'FirstChar')[1]=='2' else {}
            pairs,unknown=(brackets,False) if brackets else inspect_font(doc,xref)
        except Exception:continue
        if unknown:warn.update(pages)
        if not pairs:continue
        kind,old=doc.xref_get_key(xref,'ToUnicode')
        if kind!='null' and not brackets:
            if kind!='xref' or len(pairs)!=2:continue
            code=ord(next(k for k in pairs if k!=' '))
            content=doc.xref_stream(int(old.split()[0])) or b''
            expected=rb'\b1\s+beginbfchar\s*<%02x>\s*<%04x>\s*endbfchar'%(code,code)
            if not re.search(expected,content,re.I):continue
        obj=doc.get_new_xref()
        doc.update_object(obj,'<<>>')
        doc.update_stream(obj,cmap(pairs))
        doc.xref_set_key(xref,'ToUnicode',f'{obj} 0 R')
        info['symbol_fonts'].append(dict(pages=sorted(pages),symbols='[]' if brackets else ''.join(v for k,v in pairs.items() if k!=' ')))
    info['unknown_symbol_pages']=sorted(warn)
    return len(info['symbol_fonts'])

def _symbol_slot(q,lines,source,span,blocked):
    """Find one empty slot between the same two factors, or a legend key.
    Require one unique source anchor and a single destination on this side.
    """
    import pymupdf as pdf
    import journal
    x,y=span['origin'];z=span['size'];w=span['bbox'][2]-span['bbox'][0]
    if not 4.9<z<14 or not .4< w/z <.68:return
    orig=[v for v in source if '×' in journal.text(v) and
          any(s['text'].strip()=='×' and abs(s['origin'][0]-x)<.18 and abs(s['origin'][1]-y)<.18 for s in v['spans'])]
    if len(orig)!=1:return
    a=orig[0];r=pdf.Rect(a['bbox']);slots=[]
    if r.width<70 or len(journal.text(a))<25:return
    near=[v for v in lines if v['bbox'][0]>=r.x0-8 and v['bbox'][2]<=r.x1+10 and abs(v['bbox'][3]-y)<4.5*z]
    def slot(xx,yy,kind):
        dest=pdf.Rect(xx,yy-.73*z,xx+w,yy-.06*z)
        if not q.rect.contains(dest) or any(dest.intersects(t) for t in blocked):return
        # This is an ink check rather than a text-box check. CJK punctuation
        # commonly reserves a full em but only uses a fraction of it.
        pix=q.get_pixmap(matrix=pdf.Matrix(5,5),clip=dest,colorspace=pdf.csGRAY,alpha=False)
        if pix.width and pix.height and min(pix.samples)>225:slots.append((xx,yy,kind))
    offset=next((i for i,v in enumerate(a['spans']) if v['text'].strip()=='×' and
                 abs(v['origin'][0]-x)<.18),None)
    if offset is None:return
    before=''.join(s['text'] for s in a['spans'][:offset])
    after=''.join(s['text'] for s in a['spans'][offset+1:])
    left=re.search(r'(?<![a-zA-Z\d.])(\d+(?:\.\d+)?)\s*$',before)
    right=re.match(r'\s*(\d+(?:\.\d+)?)\b',after)
    if left and right:
        expr=r'(?<![\d.])'+re.escape(left[1])+r'\s*×\s*'+re.escape(right[1])+r'\b'
        if len(re.findall(expr,journal.text(a)))!=1:return
        for l in near:
            if not re.search(r'(?<![\d.])'+re.escape(left[1])+r'$',journal.text(l)):continue
            low=l['spans'][-1];end=low['bbox'][2];baseline=low['origin'][1]
            if abs(low['size']-z)>.4:continue
            for v in near:
                if not re.match(re.escape(right[1])+r'(?![\d.])',journal.text(v)):continue
                up=v['spans'][0];gap=up['bbox'][0]-end
                if not w+.18<=gap<=z*1.28 or abs(baseline-up['origin'][1])>.45:continue
                if abs(up['size']-z)>.4:continue
                # A right-hand exponent in the original must remain raised.
                if len(a['spans'])>offset+2 and a['spans'][offset+2]['origin'][1]<y-1 and (
                    len(v['spans'])<2 or v['spans'][1]['origin'][1]>=baseline-1):continue
                slot(end+(gap-w)/2,baseline,'product')
    elif re.match(r'\s*[,;:]\s*[A-Za-z]',after) and re.search(r'[.;]\s*$',before):
        if not any(re.match(r'^(?:图|表)\s*\d+',journal.text(l)) for l in near):return
        for l in near:
            for s in l['spans']:
                if abs(s['size']-z)>.4 or not re.search(r'[。；]\s+，[\u3400-\u9fff]',s['text']):continue
                clip=pdf.Rect(s['bbox'])+(-.2,-.1,.2,.1)
                for b in q.get_text('rawdict',flags=0,clip=clip)['blocks']:
                    for row in b.get('lines',[]):
                        for sp in row['spans']:
                            cs=sp['chars'];chars=''.join(c['c'] for c in cs)
                            for m in re.finditer(r'[。；]\s+，(?=[\u3400-\u9fff])',chars):
                                xx=cs[m.start()]['bbox'][2]-.245*z
                                slot(xx,s['origin'][1],'legend')
    if len(slots)==1:return slots[0]

def reposition(orig,q,blocked,info):
    """Move only a single, standalone Symbol glyph in the layout engine's
    new page stream. Ignore shared objects, forms and arbitrary PDF syntax.
    Confirm the visible result. The input document is never edited.
    """
    import pymupdf as pdf
    import journal
    if (orig.rotation or orig.rect!=q.rect or q.rotation or '×' not in orig.get_text()
        or len(q.get_contents())!=1):return
    names={v[4] for v in q.get_fonts() if v[2]=='Type1' and v[3]=='Symbol' and re.fullmatch('F[0-9]+',v[4])}
    if not names or q.transformation_matrix!=pdf.Matrix(1,0,0,-1,0,q.rect.height):return
    lines=journal.lines(q)
    candidates=[(l,v) for l in lines for v in l['spans'] if v['text']=='×' and v['font']=='Symbol'
        and (journal.text(l)=='×' or abs(v['origin'][1]-journal.largest(l)['origin'][1])>2.5)
        and not any(pdf.Rect(v['bbox']).intersects(z) for z in blocked)]
    if not candidates:return
    source=journal.lines(orig)
    old=q.read_contents();patched=old;changed=[];seen=set()
    for l,span in candidates:
        xy=_symbol_slot(q,lines,source,span,blocked)
        if not xy:continue
        dx,dy,kind=xy;k=(round(dx,1),round(dy,1))
        if k in seen:continue
        x,y=span['origin'];z=span['size']
        keys=[m for m in re.finditer(rb'\bBT/(F[0-9]+) (\d+(?:\.\d+)?) Tf (\d+(?:\.\d+)?) (\d+(?:\.\d+)?) TD <[bB]4>Tj ET\b',patched)
              if m[1].decode() in names and abs(float(m[2])-z)<.01 and abs(float(m[3])-x)<.02 and abs(float(m[4])+y-q.rect.height)<.02]
        if len(keys)!=1:continue
        hit=keys[0]
        patched=patched[:hit.start(3)]+(b'%.5f %.5f'%(dx,q.rect.height-dy))+patched[hit.end(4):]
        changed.append((orig.number+1,dx,dy,kind));seen.add(k)
    if changed:
        doc=q.parent
        # Use a private stream, even if the producer shared the original.
        ref=doc.get_new_xref();doc.update_object(ref,'<<>>');doc.update_stream(ref,patched)
        previous=q.get_contents()[0]
        q.set_contents(ref)
        origins=[v['origin'] for l in journal.lines(q) for v in l['spans'] if v['text']=='×' and v['font']=='Symbol']
        if not all(any(abs(x-dx)<.1 and abs(y-dy)<.1 for x,y in origins) for _,dx,dy,_ in changed):
            q.set_contents(previous)
            info.setdefault('symbol_review',[]).append(orig.number+1)
            return
        info.setdefault('restored_operators',[]).extend(changed)

