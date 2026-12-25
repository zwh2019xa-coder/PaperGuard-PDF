"""Emit one correct Unicode mapping per glyph for the fonts we embed.
BabelDOC and the repair layer can embed two subsets with the same face
name. Subsetting by face name loses glyphs. Address only our actual xrefs.
"""
import io,re,unicodedata,collections
from pathlib import Path

def _ref(doc,x,key):
    t,v=doc.xref_get_key(x,key)
    if t!='xref':raise ValueError('Expected indirect font object')
    return int(v.split()[0])

def _cmap(mapping):
    codes=['/CIDInit /ProcSet findresource begin','12 dict begin','begincmap',
        '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def',
        '/CMapName /Adobe-Identity-UCS def','/CMapType 2 def','1 begincodespacerange',
        '<0000> <FFFF>','endcodespacerange']
    entries=sorted(mapping.items())
    for pos in range(0,len(entries),96):
        group=entries[pos:pos+96]
        codes.append(str(len(group))+' beginbfchar')
        codes.extend('<%04X> <%s>'%(gid,val.encode('utf-16-be').hex().upper()) for gid,val in group)
        codes.append('endbfchar')
    return '\n'.join(codes+['endcmap','CMapName currentdict /CMap defineresource pop','end','end']).encode('ascii')

def _unicode(doc,ref,table):
    if not table:return
    cmap=doc.get_new_xref()
    doc.update_object(cmap,'<<>>')
    doc.update_stream(cmap,_cmap(table))
    doc.xref_set_key(ref,'ToUnicode',str(cmap)+' 0 R')

def _priority(c):
    return (int(ord(c)>0xffff),int(unicodedata.normalize('NFKC',c)!=c),ord(c))

def optimize(doc,faces,fonts,info):
    import pymupdf as pdf
    from fontTools import subset
    from fontTools.ttLib import TTFont
    ours={};output={}
    for p in doc:
        for ref,ext,kind,name,alias,encoding,*_ in p.get_fonts():
            if kind!='Type0' or encoding!='Identity-H' or ext!='ttf':continue
            if alias in ('ResearchZH260','ResearchZH261'):ours[ref]=int(alias[-1])
            # These are the toolkit's generated subsets. Keep its glyphs, and
            # correct only out-of-BMP compatibility mappings of known shapes.
            elif re.fullmatch(r'SourceHan(?:Sans|Serif)CN-(?:Regular|Bold)\.ttf',alias):
                output[ref]=alias
    info.update(embedded_fonts=0,corrected_font_maps=0)
    for ref,b in ours.items():
        face,path,used=faces[b]
        gidmap={}
        for char in sorted(used,key=_priority):
            gid=face.has_glyph(ord(char))
            if gid:gidmap.setdefault(gid,char)
        if not gidmap:continue
        key=doc.xref_get_key(ref,'DescendantFonts')[1]
        desc=int(re.search(r'(\d+)\s+0\s+R',key)[1])
        file_id=_ref(doc,desc,'FontDescriptor/FontFile2')
        if doc.xref_get_key(desc,'CIDToGIDMap')[1] not in ('/Identity','null'):continue
        _unicode(doc,ref,gidmap)
        try:
            with TTFont(path,recalcTimestamp=False) as font:
                opts=subset.Options()
                opts.retain_gids=True
                opts.layout_features=[]
                opts.hinting=False
                opts.drop_tables+=['GSUB','GPOS','GDEF','BASE','VORG','vhea','vmtx']
                sub=subset.Subsetter(options=opts)
                sub.populate(gids=sorted(gidmap))
                sub.subset(font)
                buf=io.BytesIO();font.save(buf)
                small=buf.getvalue()
            with TTFont(io.BytesIO(small)) as obj:
                if any(obj['hmtx'][obj.getGlyphName(gid)][0]==0 and face.glyph_advance(ord(c))>.15
                       for gid,c in gidmap.items()):raise ValueError('Font subset is missing a used character')
        except Exception:
            info.setdefault('full_font_fallback',[]).append(path.name)
            continue
        doc.update_stream(file_id,small)
        doc.xref_set_key(file_id,'Length1',str(len(small)))
        info['embedded_fonts']+=1
    # Fix the known 5-hex-digit CMaps for CJK compatibility characters in
    # this runtime. A mapping is replaced only for the identical font file
    # and glyph index, using the preferred BMP Unicode when outlines match.
    for ref,alias in output.items():
        path=fonts/alias
        if not path.is_file():continue
        try:
            cmap=_ref(doc,ref,'ToUnicode')
            raw=doc.xref_stream(cmap)
            if not re.search(rb'<[0-9A-Fa-f]{5}>',raw):continue
            patches={}
            with TTFont(path,recalcTimestamp=False) as full:
                table=full.getBestCmap()
                bmp={full.getGlyphID(g):code for code,g in table.items() if 0x3400<=code<=0x9fff}
                for m in re.finditer(rb'(?m)^\s*<([0-9a-fA-F]{4})>\s+<([0-9a-fA-F]{5})>\s*$',raw):
                    gid,old=(int(x,16) for x in m.groups())
                    if old not in table or gid not in bmp or full.getGlyphID(table[old])!=gid:continue
                    if unicodedata.normalize('NFKC',chr(old))!=chr(bmp[gid]):continue
                    patches[m[0]]=b'<%04X> <%04X>'%(gid,bmp[gid])
            if patches:
                for a,b in patches.items():raw=raw.replace(a,a.replace(a.strip(),b))
                obj=doc.get_new_xref();doc.update_object(obj,'<<>>');doc.update_stream(obj,raw)
                doc.xref_set_key(ref,'ToUnicode',str(obj)+' 0 R')
                info['corrected_font_maps']+=1
        except Exception:continue

