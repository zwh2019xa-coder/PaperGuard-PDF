"""Restore web and internal page links in the unchanged original half."""
from urllib.parse import urlsplit
from pathlib import Path
import os, uuid
def restore(fitz,source,dual):
    dual=Path(dual)
    tmp=dual.with_name('.links-'+str(uuid.uuid4())+'.pdf')
    with fitz.open(source) as orig,fitz.open(dual) as doc:
        count=restore_open(fitz,orig,doc)
        if count:doc.save(tmp,garbage=0)
    if count:
        import time
        for delay in (0, .1, .25, .5, 1, 1.5):
            if delay:time.sleep(delay)
            try:
                os.replace(tmp,dual)
                break
            except PermissionError:
                if delay==1.5:raise
    return count

def restore_open(fitz,orig,doc):
    count=0
    if len(doc)!=len(orig):return 0
    for a,b in zip(orig,doc):
        if a.rotation or b.rotation or abs(b.rect.width-2*a.rect.width)>1 or abs(a.rect.height-b.rect.height)>1:continue
        existing=b.get_links()
        for link in a.get_links():
            if link.get('kind') in (fitz.LINK_GOTO,fitz.LINK_NAMED):
                page=link.get('page',-1)
                rect=link['from'] & a.rect
                if (isinstance(page,int) and 0<=page<len(doc) and not rect.is_empty
                        and not any(x['from'].intersects(rect) and x.get('page')==page for x in existing)):
                    b.insert_link({'kind':fitz.LINK_GOTO,'from':rect,'page':page,'to':fitz.Point(0,0)})
                    count+=1
                continue
            uri=link.get('uri','')
            if link.get('kind')!=fitz.LINK_URI or not uri:continue
            try:parts=urlsplit(uri)
            except ValueError:continue
            if not ((parts.scheme in ('http','https') and parts.netloc) or
                    (parts.scheme=='mailto' and '@' in parts.path and not parts.query)):continue
            rect=link['from'] & a.rect
            if rect.is_empty or any(x['from'].intersects(rect) and x.get('uri')==uri for x in existing):continue
            b.insert_link(dict(kind=fitz.LINK_URI,uri=uri,**{'from':rect}))
            count+=1
    return count


def highlights(fitz,src,pair):
    """Recreate visible highlight geometry on the original half only.
    Avoid copying notes, names, actions, external streams or attachments."""
    restored=[];skipped=set()
    for i,p in enumerate(src):
        q=pair[i]
        try:
            for h in p.annots(types=[fitz.PDF_ANNOT_HIGHLIGHT]):
                try:
                    if h.flags & (1|2|32):continue
                    v=h.vertices or []
                    if p.rotation or not v or len(v)%4 or len(v)>4096:
                        skipped.add(i+1);continue
                    quads=[fitz.Quad(*v[j:j+4]) for j in range(0,len(v),4)]
                    if any(not quad.is_convex or quad.rect.is_empty or not p.rect.contains(quad.rect) for quad in quads):
                        skipped.add(i+1);continue
                    color=h.colors.get('stroke')
                    mark=q.add_highlight_annot(quads)
                    if color and len(color) in (1,3,4):mark.set_colors(stroke=color)
                    mark.update(opacity=h.opacity if 0<=h.opacity<=1 else 1,blend_mode='Multiply')
                    restored.append(i+1)
                except (ValueError,TypeError,RuntimeError,AttributeError):
                    skipped.add(i+1)
        except (RuntimeError,ValueError):skipped.add(i+1)
    return restored,sorted(skipped)

def keep_protected(fitz,src,out,zones,paired):
    count=0
    for i,regions in zones.items():
        if not regions:continue
        page=src[i];dest=out[i];x=page.rect.width if paired else 0
        for link in page.get_links():
            if link['kind']!=fitz.LINK_URI or not any(r.contains(link['from']) for r in regions):continue
            uri=link.get('uri','')
            try:u=urlsplit(uri)
            except ValueError:continue
            if u.scheme not in ('http','https') or not u.netloc:continue
            dest.insert_link({'kind':fitz.LINK_URI,'from':link['from']+(x,0,x,0),'uri':uri})
            count+=1
    return count
