"""Local PDF geometry and protected regions. Only a temporary copy is edited."""
from collections import defaultdict
from pathlib import Path
import re, unicodedata
import pymupdf as pdf
import journal,reading,tables_v2
from scientific import atomic_wrap
REF=journal.REF
END=journal.END

class Items(defaultdict):
    def __init__(self):
        super().__init__(list)
        self.links=[]
        self.protected=defaultdict(list)
        self.tables=defaultdict(list)
        self.columns={}
        self.ref={}
        self.extra=defaultdict(list)
        self.body={}
        self.headers=defaultdict(list)

def reference_zones(doc):
    return journal.references(doc)

def norm(s):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',s).replace('\xad','-')).strip()
def line_text(line):
    return norm(''.join(s['text'] for s in line['spans']))
def joinlines(lines):
    txt=''
    for s in lines:
        if not s:continue
        if txt.endswith('-') and s[:1].islower() and re.search('[a-z]{2}-$',txt):
            txt=txt[:-1]
        elif txt and not txt.endswith('-'):txt+=' '
        txt+=s
    return txt

def _front_matter(p,blocks):
    """Keep a small publisher/open-access badge in place, especially white
    text on a colored pill. It must be disjoint from authors and titles."""
    for b in blocks:
        r=pdf.Rect(b['bbox']);ls=b.get('lines',[])
        if not ls or r.width>160 or r.height>40 or r.y1>p.rect.height*.24:continue
        if not any(journal.text(l).upper()=='OPEN ACCESS' for l in ls):continue
        if not all(re.fullmatch(r'(?i)(?:open access|article|review|research|perspective|communication|[il]{1,3})',journal.text(l)) for l in ls):continue
        rect=r+(-.5,-.55,.55,.6)
        if any(rect.intersects(pdf.Rect(t['bbox'])) for t in blocks if t is not b and t.get('lines')):continue
        yield rect

def _display_title(p,ls):
    # A section kicker in a lighter color above a multi-line headline
    # must not be merged with, or overprinted by, the translated title.
    if not 3<=len(ls)<=6:return
    first=journal.largest(ls[0]);s=journal.largest(ls[1]);size=s['size']
    if size<15 or size-first['size']<2 or s['color']==first['color']:return
    label=journal.text(ls[0])
    if not re.fullmatch(r'[A-Za-z]+(?:[- &]+[A-Za-z]+){0,3}',label):return
    if any(abs(journal.largest(l)['size']-size)>.6 or abs(l['bbox'][0]-ls[0]['bbox'][0])>4 for l in ls[1:]):return
    a=pdf.Rect(ls[0]['bbox']);r=journal.joinbox(l['bbox'] for l in ls[1:])
    if r.y0<a.y1 or r.y1>p.rect.height*.29 or r.width<p.rect.width*.4:return
    head=joinlines([line_text(l) for l in ls[1:]])
    if not 45<=len(head)<=350:return
    return [dict(rect=a,text=label,size=min(first['size'],a.height*.81),color=first['color'],kind='wrapped'),
            dict(rect=r,text=head,size=size,bold=True,color=s['color'],kind='headline')]

def _special(i,p,blocks):
    """Pick intact centered titles, numbered headings and wrapped figure labels."""
    w,h=p.rect.width,p.rect.height
    top=[]
    for b in blocks:
        lines=b.get('lines',[])
        if not lines or any(l['dir'][0]<.995 for l in lines):continue
        r=pdf.Rect(b['bbox'])
        ss=[line_text(l) for l in lines]
        s=lines[0]['spans'][0]
        size=s['size']
        if i==0:
            display=_display_title(p,lines)
            if display:
                for obj in display:
                    obj['source_block']=id(b)
                    yield obj
                continue
        center=abs((r.x0+r.x1)/2-w/2)<w*.03
        if i==0 and r.y1<h*.31 and size>=13 and center and len(top)<4:
            if not top or (abs(size-top[0][2])<1 and r.y0-top[-1][0].y1<.9*size):
                top.append((r,joinlines(ss),size,lines[0]['spans'][-1]['color']))
                continue
        if i==0 and top and center and r.y0>=top[-1][0].y1 and r.y1<.31*h and len(lines)==1 and len(ss[0])>7:
            yield dict(rect=r,text=ss[0],size=size,center=True,color=s['color'],kind='byline')
        elif (len(lines)==2 and abs(lines[0]['bbox'][1]-lines[1]['bbox'][1])<size*.4 and
              re.fullmatch(r'\d+(?:\.\d+){0,4}\.?',ss[0]) and s['flags']&16 and size>=9 and re.match('[A-Za-z]',ss[1])):
            yield dict(rect=r,text=ss[1],prefix=ss[0]+'  ',size=size,bold=True,color=s['color'],kind='heading')
        elif (2<=len(lines)<=7 and size<7.8 and r.width<.45*w and len(' '.join(ss))>=12
              and all(len(t)>=3 for t in ss) and any(t[:1].islower() for t in ss[1:]) and
              all(.76*size<lines[k]['bbox'][1]-lines[k-1]['bbox'][1]<1.65*size for k in range(1,len(lines)))
              and max(abs(l['bbox'][0]-r.x0) for l in lines)<size*3
              and all(abs(sp['size']-size)<.4 and sp['color']==s['color'] for l in lines for sp in l['spans'])):
            yield dict(rect=r,text=joinlines(ss),size=size,center=r.width<60,color=s['color'],kind='wrapped')
    if top:
        r=pdf.Rect(top[0][0])
        for row in top[1:]:r|=row[0]
        yield dict(rect=r,text=joinlines(row[1] for row in top),size=top[0][2],center=True,bold=True,
                   color=top[0][3],kind='title')

def prepare(src,dest,keep,info):
    items=Items()
    index=[]
    tables=[]
    if Path(src).resolve()==Path(dest).resolve():raise ValueError('不能使用原文件作为排版副本。')
    # Rebuild the page tree from reachable page objects. Re-saving a whole
    # publisher file can silently yield zero pages with malformed unused xrefs.
    with pdf.open(src) as original,pdf.open() as doc:
        doc.insert_pdf(original,links=False,annots=False,widgets=False)
        if not len(doc) or len(doc)!=len(original):
            raise ValueError('重建工作副本时页数不符，已停止处理。')
        info['rebuilt_pages']=len(doc)
        import font_guard
        font_guard.repair(doc,info)
        info['legacy_pages']=sorted({p for f in info['symbol_fonts'] for p in f['pages']})
        info['reference_starts']=[]
        refs=journal.references(doc,info['reference_starts']) if keep else {}
        items.ref=refs
        whole={i for i,rs in refs.items() if any(r.contains(doc[i].rect) for r in rs)}
        authors=journal.author_areas(doc,refs)
        margins=journal.running_margins(doc)
        info['running_margins']=[]
        info['author_regions']={str(i+1):[list(r) for r in rs] for i,rs in authors.items()}
        zones=defaultdict(list)
        candidates=defaultdict(list);blocked=defaultdict(list)
        info['layouts']=[];info['formula_regions']=[];info['algorithm_regions']=[];info['plot_regions']=[]
        for i,p in enumerate(doc):
            index.append('')
            zones[i].extend(refs.get(i,()))
            items.columns[i]=None
            if i in whole or p.rotation:
                if p.rotation and i not in whole:info.setdefault('rotated_pages',[]).append(i+1)
                info['layouts'].append('reference' if i in whole else 'rotated')
                blocked[i]=zones[i].copy()
                continue
            zones[i].extend(authors.get(i,()))
            for rect in margins.get(i,()):
                if not any(rect.intersects(z) for z in zones[i]):
                    zones[i].append(rect);info['running_margins'].append([i+1,list(rect)])
            blocks=p.get_text('dict',flags=0)['blocks']
            ls=journal.lines(p)
            if i==0:
                for badge in _front_matter(p,blocks):
                    if any(badge.intersects(v) for v in zones[i]):continue
                    zones[i].append(badge)
                    info.setdefault('publication_badges',[]).append([1,list(badge)])
            g=journal.gutter(ls,p.rect.width,p.rect.height)
            if not g:g=journal.paired_gutter(blocks,p.rect.width,p.rect.height)
            items.columns[i]=g
            spanning=g and any(l['bbox'][0]<g-60 and l['bbox'][2]>g+60 and
                                 50<journal.mid(l).y<p.rect.height-50 for l in ls)
            info['layouts'].append('mixed' if spanning else 'double' if g else 'single')
            for tab in tables_v2.detect(p,ls,zones[i]):
                r=tab['rect'];mode=tab['mode']
                masks,cells=tables_v2.choose(tab,ls)
                for c in cells:c.update(text=norm(c['text']),rect=pdf.Rect(c['rect']))
                items[i].extend(cells)
                tab['masks']=masks;tab['painted']=cells
                items.tables[i].append(tab)
                if mode!='booktabs':zones[i].append(r)
                else:items.extra[i].append(r)
                note=tables_v2.notes(tab,ls,zones[i]+items.extra[i])
                if note and not any(note['rect'].intersects(o['rect']) for o in items[i]):
                    items[i].append(note)
                else:note=None
                tables.append(dict(page=i+1,cells=len(tab['cells']),rows=1+max((c['row'] for c in tab['cells']),default=-1),
                    mode=mode,rect=list(r),text_cells=len(cells),footnote=bool(note)))
            for r in reading.plot_regions(p,ls,zones[i]+items.extra[i]):
                zones[i].append(r);info['plot_regions'].append([i+1,list(r)])
            for r in reading.code_regions(p,ls,zones[i]+items.extra[i]):
                zones[i].append(r);info.setdefault('code_regions',[]).append([i+1,list(r)])
            for r in reading.algorithm_regions(p,ls):
                if not any(r.intersects(z) for z in zones[i]+items.extra[i]):
                    zones[i].append(r);info['algorithm_regions'].append([i+1,list(r)])
            for r in reading.formula_regions(p,ls,g,zones[i]+items.extra[i]):
                zones[i].append(r);info['formula_regions'].append([i+1,list(r)])
            masks=zones[i]+items.extra[i]+[o['rect'] for o in items[i]]
            for obj in reading.drop_caps(p,ls,blocks,masks):
                items[i].append(obj);masks.append(obj['rect'])
                info.setdefault('drop_cap_pages',[]).append(i+1)
            if i+1 in info['legacy_pages']:
                for obj in reading.legacy_labels(p,ls,blocks,masks):
                    items[i].append(obj);masks.append(obj['rect'])
                    info.setdefault('legacy_captions',[]).append(i+1)
            for obj in _special(i,p,blocks):
                rect=obj['rect']
                if any(rect.intersects(v) for v in masks):continue
                if any(rect.intersects(pdf.Rect(b['bbox'])) and not (rect+(-.1,-.1,.1,.1)).contains(pdf.Rect(b['bbox']))
                    and id(b)!=obj.get('source_block')
                    for b in blocks):continue
                obj.pop('source_block',None)
                items[i].append(obj)
                if obj['kind']=='headline':info.setdefault('headline_pages',[]).append(i+1)
                masks.append(rect)
            blocked[i]=masks
            math=list(reading.math_prose(p,ls,masks,g)) if any('[]'==f['symbols'] and i+1 in f['pages'] for f in info['symbol_fonts']) else []
            if math:info.setdefault('inline_math_pages',[]).append(i+1)
            candidates[i]=math+reading.block_records(p,ls,masks+[x['rect'] for x in math],g)
        items.links=reading.select(doc,candidates,items.columns,blocked,items,info)
        for i,p in enumerate(doc):
            if i in whole or p.rotation:continue
            masks=zones[i]+items.extra[i]+[o['rect'] for o in items.get(i,[]) if o['kind']!='cell']
            if masks:
                for r in masks:
                    p.add_redact_annot(r+(0,.12,0,-.12),fill=False,cross_out=False)
                p.apply_redactions(images=0,graphics=0,text=0)
            index[i]=p.get_text()
        items.protected=zones
        # Exclude full bibliography pages entirely from the parser and model.
        if whole and len(whole)==len(doc):raise ValueError('仅检测到参考文献，未提交翻译。')
        if whole:doc.select([i for i in range(len(doc)) if i not in whole])
        expected=len(doc)
        doc.save(dest,garbage=1,deflate=True)
    with pdf.open(dest) as check:
        if len(check)!=expected:
            raise ValueError(f'排版副本页数错误，预期 {expected} 页，实际 {len(check)} 页。未提交翻译。')
        for k,i in enumerate(j for j in range(len(index)) if j not in whole):
            if index[i].strip() and not check[k].get_text().strip():
                raise ValueError(f'排版副本第 {i+1} 页文字层缺失。未提交翻译。')
        info['verified_working_pages']=len(check)
    info['reference_bounds']={str(i+1):[list(r) for r in rs] for i,rs in refs.items()}
    info.update(tables=tables,reference_pages_kept=[i+1 for i in sorted(whole)],
                reference_regions_kept=[i+1 for i in refs if i not in whole],
                keep_references=keep,wrapped_labels=sum(o['kind']=='wrapped' for row in items.values() for o in row))
    return items,zones,whole,index

def wrap(s,face,sz,width,continuous=False):
    return atomic_wrap(s,face,sz,width)

def paint(p,box,val,faces):
    rect=pdf.Rect(box['rect'])
    table=box['kind']=='cell'
    color=pdf.sRGB_to_pdf(box.get('color',0x172c43))
    if box['kind']=='title':
        # Some publishers paint a gradient behind the original glyph mask.
        bg=rect+(-.6,-.4,.6,.4)
        p.draw_rect(bg,color=None,fill=(1,1,1),overlay=True)
    if table:rect+= (min(1.4,rect.width*.04),.24,-min(1.4,rect.width*.04),-.24)
    b=int(bool(box.get('bold')))
    face,path,used=faces[b]
    text=box.get('prefix','')+re.sub(r'\s+',' ',val.strip())
    box['printed_text']=text
    size=min(box['size'],rect.height*.9)
    if box['kind']=='headline':
        # Choose a balanced two-line break instead of an orphaned glyph.
        # A slightly smaller single line is also acceptable.
        ideal=rect.width/max(.001,face.text_length(text,fontsize=size))
        if .8<ideal<1.03:size*=min(1,ideal*.993)
    for _ in range(55):
        lines=wrap(text,face,size,rect.width-.25,box['kind']=='reflow')
        # A protected token can be wider than this line. Try a smaller
        # size before balancing the heading, including candidate breaks.
        if not lines:
            size*=.96
            continue
        if box['kind']=='headline' and len(lines)==2 and len(lines[-1])<len(lines[0])*.6:
            fits=[]
            for cut in range(50,91,3):
                pair=wrap(text,face,size,rect.width*cut/100,False)
                if pair and len(pair)==2:fits.append(pair)
            if fits:
                lines=min(fits,key=lambda z:abs(face.text_length(z[0])-face.text_length(z[1])))
        if lines and (len(lines)-1)*size*1.16+size*1.04<=rect.height:
            # Prefer a small size adjustment over an isolated punctuation mark,
            # or one syllable left alone on a line in a figure.
            if len(lines)==1 or len(lines[-1])>1 or size<box['size']*.85:break
        size*=.96
    else:raise ValueError(f'第 {p.number+1} 页文字区域过小，无法完整排版。')
    base=(rect.y0+rect.y1)/2-(len(lines)-1)*size*.58+size*.35
    leading=size*1.16
    if box['kind'] in ('reflow','body','footnote'):
        base=rect.y0+size*.94
        leading=min(size*1.43,(rect.height-size*1.10)/max(len(lines)-1,1))
    for k,line in enumerate(lines):
        used.update(line)
        width=face.text_length(line,fontsize=size)
        x=rect.x0+((rect.width-width)/2 if box.get('center') or (table and (box.get('numeric_col') or re.fullmatch(r'[\d.,%]+',text))) else .08)
        p.insert_text((x,base+k*leading),line,fontname='ResearchZH26'+str(b),fontfile=str(path),fontsize=size,color=color)
    return size

def finish(src,raw,mono,dual,items,zones,whole,target,fonts,info,redo=None):
    faces=[]
    for tag in ['Regular','Bold']:
        path=fonts/f'SourceHanSerifCN-{tag}.ttf'
        faces.append((pdf.Font(fontfile=str(path)),path,set()))
    sizes=[]
    with pdf.open(src) as orig,pdf.open(raw) as main,pdf.open() as out,pdf.open() as overlays:
        if len(main)+len(whole)!=len(orig):raise ValueError('排版页数异常。')
        # Freeze every source object before show_pdf_page creates MuPDF's
        # graft map. Appending pages to a previously mapped source is unsafe.
        table_page={}
        for i,tabs in items.tables.items():
            cuts=[r for t in tabs if t['mode']!='booktabs' for r in t['masks']]
            if not cuts:continue
            overlays.insert_pdf(orig,from_page=i,to_page=i,links=False,annots=False,widgets=False)
            cp=overlays[-1];table_page[i]=cp.number
            for r in cuts:cp.add_redact_annot(r+(0,.2,0,-.2),fill=False,cross_out=False)
            cp.apply_redactions(images=0,graphics=0,text=0)
        k=0
        for i,old in enumerate(orig):
            if i in whole:
                out.insert_pdf(orig,from_page=i,to_page=i,links=False,annots=False,widgets=False,final=0)
                continue
            out.insert_pdf(main,from_page=k,to_page=k,links=False,annots=False,widgets=False,final=0)
            k+=1
            p=out[-1]
            if not old.rotation:
                import font_guard
                blocked=list(zones.get(i,()))+[pdf.Rect(o['rect']) for o in items.get(i,())]
                if redo:blocked.extend(e for e,boxes in redo.get(i,()))
                font_guard.reposition(old,p,blocked,info)
            author_band=None
            if i==0 and not info.get('author_regions',{}).get('1') and not any(o.get('kind')=='byline' for o in items.get(i,())):
                from column_guard import byline
                author_band=byline(old,p)
                if author_band:
                    p.add_redact_annot(author_band,fill=(1,1,1),cross_out=False)
                    info['original_byline']=True
            if author_band or (redo and i in redo):
                row=redo.get(i,()) if redo else ()
                for erase,boxes in row:
                    p.add_redact_annot(erase,fill=False,cross_out=False)
                p.apply_redactions(images=0,graphics=0,text=0)
                if author_band:p.show_pdf_page(author_band,orig,i,clip=author_band,overlay=True)
                for _,boxes in row:
                    for box in boxes:
                        paint(p,box,box['value'],faces)
            # A copy of the source table keeps all numerical glyphs, rotated
            # labels, shading and cell borders, without duplicate text.
            source=orig;source_page=i
            if i in table_page:source=overlays;source_page=table_page[i]
            for r in zones.get(i,[]):
                p.show_pdf_page(r,source,source_page,clip=r,overlay=True)
            for obj in items.get(i,[]):
                sz=paint(p,obj,target[obj['text']],faces)
                obj['printed_size']=sz
                if obj['kind']=='cell':sizes.append(sz)
                if sz<min(6,obj['size']*.72):info.setdefault('small_type',[]).append([i+1,obj['kind'],round(sz,2)])
        from links import keep_protected
        info['protected_links']=keep_protected(pdf,orig,out,zones,False)
        if sizes:info['min_table_pt']=round(min(sizes),2)
        out.set_metadata(main.metadata)
        if orig.get_toc():out.set_toc(orig.get_toc())
        import embedded
        embedded.optimize(out,faces,fonts,info)
        out.save(mono,garbage=3,deflate=True)
    with pdf.open(src) as orig,pdf.open(mono) as zh,pdf.open() as pair:
        for i,p in enumerate(orig):
            w,h=p.rect.width,p.rect.height
            both=pair.new_page(width=w*2,height=h)
            both.show_pdf_page(pdf.Rect(0,0,w,h),orig,i)
            both.show_pdf_page(pdf.Rect(w,0,2*w,h),zh,i)
        if orig.get_toc():pair.set_toc(orig.get_toc())
        pair.set_metadata(zh.metadata)
        keep_protected(pdf,orig,pair,zones,True)
        # Insert links before closing the document. A PDF previewer or
        # virus scanner can transiently lock a just-created PDF on Windows.
        from links import restore_open,highlights
        info['restored_original_links']=restore_open(pdf,orig,pair)
        info['highlight_pages'],info['skipped_highlights']=highlights(pdf,orig,pair)
        pair.save(dual,garbage=3,deflate=True)

