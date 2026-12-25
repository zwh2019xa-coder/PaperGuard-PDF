"""Local audit of delivered PDF pages. A flagged file remains inspectable."""
from pathlib import Path
import re,collections,unicodedata
import pymupdf as pdf
import journal, scientific as sc
from reuse import usage

FLAGS=pdf.TEXTFLAGS_DICT & ~pdf.TEXT_PRESERVE_IMAGES
def visible(page):
    return [l for block in page.get_text('dict',flags=FLAGS)['blocks'] for l in block.get('lines',[]) if l['dir'][0]>.99 and journal.text(l)]
def compact(s):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',s).replace('‐','-').replace('‑','-').replace('\xad','-'))
def _ascii(s):return re.sub('[^a-z0-9]','',s.lower())
def _tight(s):
    return re.sub(r'\s+','',unicodedata.normalize('NFKC',s)).replace('；',';').replace('，',',').replace('。','.').replace('−','-')
def _rows(p,exclude,ls):
    out=[]
    for l in ls:
        c=journal.mid(l)
        if any(c in r for r in exclude) or not .062*p.rect.height<c.y<.944*p.rect.height:continue
        out.append(l)
    return out

def english(page,ls,excluded,orig):
    """A multi-line run must have the same English text on the source
    page, not just a high count of Latin characters (e.g. NMR or equations)."""
    flags=[]
    seq=_rows(page,excluded,ls)
    w=page.rect.width
    g=journal.gutter(journal.lines(orig),w,orig.rect.height)
    source=_ascii(orig.get_text())
    cols=([[],[],[]] if g else [[]])
    for l in seq:
        r=l['bbox']
        idx=(2 if r[0]<g-20 and r[2]>g+20 else int(journal.mid(l).x>g)) if g else 0
        cols[idx].append(l)
    for group in cols:
        group.sort(key=lambda l:(round(journal.mid(l).y),l['bbox'][0]))
        stack=[]
        for l in group+[None]:
            t=journal.text(l) if l else ''
            match=(l and len(re.findall(r'[a-zA-Z]{3,}',t))>=3 and not sc.CJK.search(t)
                     and not re.search(r'https?://|@',t) and journal.largest(l)['size']>=6)
            if not match or (stack and (l['bbox'][1]-stack[-1]['bbox'][3]>9 or abs(stack[-1]['bbox'][0]-l['bbox'][0])>35)):
                sample=' '.join(journal.text(v) for v in stack)
                count=len(re.findall(r'\b(?:the|a|and|or|into|on|we|an|our|then|this|was|that|with|by|is|were|to|of|in|are|for|from)\b',sample,re.I))
                hits=sum(_ascii(journal.text(v))[:15] in source for v in stack)
                if len(stack)>=3 and len(sample)>126 and count>=4 and hits>=max(2,len(stack)*.5):
                    r=journal.joinbox(v['bbox'] for v in stack)
                    flags.append(dict(page=page.number+1,lines=len(stack),rect=[round(v,1) for v in r]))
                stack=[]
            if match:stack.append(l)
    return flags

def _chars(page):
    chars=[]
    for block in page.get_text('rawdict',flags=(pdf.TEXTFLAGS_RAWDICT & ~pdf.TEXT_PRESERVE_IMAGES)|pdf.TEXT_IGNORE_ACTUALTEXT)['blocks']:
        for l in block.get('lines',()):
            for sp in l['spans']:
                for c in sp['chars']:
                    r=c['bbox']
                    chars.append(((r[0]+r[2])/2,(r[1]+r[3])/2,c['c']))
    return chars
def _area(chars,r):
    return ''.join(c for x,y,c in chars if r.x0<=x<r.x1 and r.y0<=y<r.y1)
def _diff(a,b):
    def numeric(x):
        x=_tight(x)
        return collections.Counter(re.findall(r'\d+(?:\.\d+)?|[↑↓→←≤≥±%<>≈]',x))
    return (numeric(a)!=numeric(b) or sc.comparisons(a)!=sc.comparisons(b) or sc.lost_sign(a,b) or sc.lost_sign(b,a))

def close_identifiers(occurrences):
    """Flag near-identical long source IDs only across tables and prose.
    No inference of identity, no substitution and no fuzzy translation."""
    index=collections.defaultdict(list)
    for (prefix,digits),sides in sorted(occurrences.items()):
        index[prefix,len(digits),digits[:3]].append((digits,sides))
    for (prefix,n,head),short in index.items():
        long=index.get((prefix,n+1,head),[])
        for a,left in short:
            if not long:continue
            for b,right in long:
                if not (left.get('table') and right.get('body') or left.get('body') and right.get('table')):continue
                if not any(a==b[:j]+b[j+1:] for j in range(3,len(b))):continue
                yield dict(first=prefix+'-'+a,second=prefix+'-'+b,
                           first_pages=sorted(set().union(*left.values())),second_pages=sorted(set().union(*right.values())))

def audit(src,mono,dual,items,zones,info):
    from column_guard import _date_repeat,_double_limit
    literal_review=set()
    fragmented_units=set()
    operator_review=set(info.get('symbol_review',[]))
    ids=collections.defaultdict(lambda:collections.defaultdict(set))
    cells=[];refs=[];english_runs=[];missing=[];symbols=[];bad=[];table_checked=0;letter_size=[];empty=[];page_text=[]
    caption_alerts=[];crowded=[];cutoffs=[];alternate=[]
    with pdf.open(src) as org,pdf.open(mono) as zh,pdf.open(dual) as both:
        if len(org)!=len(zh) or len(org)!=len(both):raise ValueError('单双语页数与原文不符。')
        for n,p in enumerate(zh):
            orig=org[n];pair=both[n];w=orig.rect.width;h=orig.rect.height
            if max(abs(p.rect.width-w),abs(p.rect.height-h),abs(pair.rect.width-2*w),abs(pair.rect.height-h))>.25:
                raise ValueError(f'第 {n+1} 页页面尺寸不一致。')
            right=pair.get_text(clip=pdf.Rect(w,0,w*2,h))
            left=pair.get_text(clip=pdf.Rect(0,0,w,h))
            origtext=orig.get_text();rendered=p.get_text()
            # Warn when dimensionality is lost or detached, even if the digit survives.
            for token in set(re.findall(r'\b[1-4]D\b',origtext)):
                if rendered.count(token)<origtext.count(token):
                    fragmented_units.add(n+1)
            if (abs(len(compact(left))-len(compact(origtext)))>max(3,.01*len(compact(origtext))) or
                abs(len(compact(right))-len(compact(rendered)))>max(3,.01*len(compact(rendered)))):
                # A PDF's tagged reading tree may hide long visible spans
                # when a page is extracted inside a different document.
                # Compare the rendered glyph stream on BOTH sides before
                # deciding whether the translation is incomplete.
                def glyphs(pg,clip=None):
                    return compact(pg.get_text(clip=clip,flags=pdf.TEXTFLAGS_TEXT|pdf.TEXT_IGNORE_ACTUALTEXT))
                if (glyphs(orig)==glyphs(pair,pdf.Rect(0,0,w,h)) and
                    glyphs(p)==glyphs(pair,pdf.Rect(w,0,w*2,h))):
                    alternate.append(n+1)
                else:bad.append(n+1)
            if (rendered.count('�')>origtext.count('�') or rendered.count('\0')>origtext.count('\0')
                or re.search(r'\{v\d+\}|</?style\b',rendered)):symbols.append(n+1)
            excluded=list(zones.get(n,[]))
            page_text.append(dict(page=n+1,zh=len(sc.CJK.findall(rendered)),source_chars=len(origtext)))
            for r in items.ref.get(n,[]):
                a=orig.get_text(clip=r);b=p.get_text(clip=r);c=pair.get_text(clip=r+(w,0,w,0))
                refs.append(dict(page=n+1,rect=[round(x,1) for x in r],source_characters=len(compact(a)),
                    match=compact(a)==compact(b)==compact(c)))
            for tab in items.tables.get(n,[]):
                excluded.append(tab['rect'])
            if not any(r.contains(p.rect) for r in excluded):
                glyph_text=orig.get_text(flags=pdf.TEXTFLAGS_TEXT|pdf.TEXT_IGNORE_ACTUALTEXT)
                def source_ids(t):
                    return set(re.findall(r'\b([A-Z]{2,7})[-‐‑]\s*(\d{6,11})\b',t))
                in_tables=set()
                for tab in items.tables.get(n,[]):
                    in_tables.update(source_ids(orig.get_text(clip=tab['rect'],
                         flags=pdf.TEXTFLAGS_TEXT|pdf.TEXT_IGNORE_ACTUALTEXT)))
                for entry in source_ids(glyph_text):
                    ids[entry]['table' if entry in in_tables else 'body'].add(n+1)
            if not any(r.contains(p.rect) for r in excluded):
                ls=visible(p)
                restored=[(x,y) for page,x,y,why in info.get('restored_operators',()) if page==n+1]
                if '×' in origtext or restored:
                    signs=[sp for l in ls for sp in l['spans'] if sp['text']=='×' and sp['font']=='Symbol']
                    if any(not any(abs(s['origin'][0]-x)<.12 and abs(s['origin'][1]-y)<.12 for s in signs)
                           for x,y in restored):operator_review.add(n+1)
                    for l in ls:
                        if journal.text(l)!='×' or any(journal.mid(l) in r for r in excluded):continue
                        sp=l['spans'][0];x,y=sp['origin']
                        if sp['font']!='Symbol' or any(abs(x-j)<.12 and abs(y-k)<.12 for j,k in restored):continue
                        if any(a is not l and abs(a['bbox'][3]-l['bbox'][3])<3 and sc.CJK.search(journal.text(a))
                            and a['bbox'][0]-60<x<a['bbox'][2]+60 for a in ls):operator_review.add(n+1)
                for l in ls:
                    t=journal.text(l)
                    if (_date_repeat.search(t) or _double_limit.search(t)) and not any(journal.mid(l) in r for r in excluded):
                        literal_review.add(n+1)
                check_rows=_rows(p,excluded,ls)
                # Compare only isolated standalone headings with their next
                # line. Superscripts and equations are not baseline collisions.
                for l in check_rows:
                    t=compact(journal.text(l))
                    if re.match(r'^(?:T(?:a(?:b(?:l(?:e)?)?)?)?|F(?:i(?:g(?:ure)?)?)?|Sch(?:eme)?)\.?(?:表|图|方案)\d',t):
                        caption_alerts.append([n+1,round(l['bbox'][1])])
                    sp=journal.largest(l)
                    if not (sp['flags']&16 and sp['size']>=8 and re.fullmatch(r'[\u3400-\u9fff]{2,18}',t)):continue
                    x,y=sp['origin']
                    if any(2<journal.largest(b)['origin'][1]-y<.91*sp['size'] and
                        abs(b['bbox'][0]-x)<10 and len(journal.text(b))>=10 and sc.CJK.search(journal.text(b))
                        for b in check_rows if b is not l):
                        crowded.append([n+1,round(y)])
                english_runs.extend(english(p,ls,excluded,orig))
                visible_source=' '.join(journal.text(l) for l in _rows(orig,excluded,visible(orig)))
                if (len(re.findall(r'\b[a-z]{4,}\b',visible_source))>40 and not sc.CJK.search(rendered)):
                    empty.append(n+1)
            if items.tables.get(n):
                a=_chars(orig);b=_chars(p)
                for tab in items.tables[n]:
                    for cell in tab['cells']:
                        r=pdf.Rect(cell['rect'])
                        s=_area(a,r);t=_area(b,r)
                        if not compact(s):continue
                        table_checked+=1
                        if not compact(t) or _diff(s,t):
                            cells.append(dict(page=n+1,row=cell['row']+1,col=cell['col']+1,rect=[round(x,1) for x in r],
                                reason='空单元格' if not compact(t) else '数字或符号变化'))
            for obj in items.get(n,[]):
                if obj['kind'] not in ('body','footnote','title','headline'):continue
                r=pdf.Rect(obj['rect'])
                if not compact(p.get_text(clip=r+(-.75,-1.8,.75,1.8))):missing.append([n+1,round(r.y0)])
                if obj.get('printed_text'):
                    read=compact(p.get_text(clip=r+(-1.5,-2.3,1.5,2.3)))
                    required=compact(obj['printed_text'])
                    # Source Han maps figure dash and en dash to one glyph.
                    if (collections.Counter(required.replace('‒','–'))-collections.Counter(read.replace('‒','–'))):
                        cutoffs.append([n+1,round(r.y0)])
                letter_size.append(obj.get('printed_size',0))
    info.update(reference_check=refs,english_runs=english_runs,table_cells_checked=table_checked,
        table_review=cells,side_review=bad,side_glyph_matches=alternate,empty_pages=empty,missing_blocks=missing,marker_pages=symbols,
        min_body_pt=round(min(letter_size),2) if letter_size else None,page_text=page_text,
        crowded_headings=crowded,caption_review=caption_alerts,render_review=cutoffs)
    warnings=collections.defaultdict(set)
    def put(pg,reason):warnings[int(pg)].add(reason)
    info.update(symbol_review=sorted(operator_review),literal_review=sorted(literal_review))
    info["fragmented_units"]=sorted(fragmented_units)
    for n in fragmented_units:put(n,'维度标记可能被拆开或改写，请核对原文')
    for n in operator_review:put(n,'乘号可能脱离数字或图例，需与原文对照')
    for n in literal_review:put(n,'日期年份或比较符号前后文字可能重复')
    info['source_identifier_pairs']=list(close_identifiers(ids))
    for pair in info['source_identifier_pairs']:
        for n in sorted(set(pair['first_pages']+pair['second_pages'])):
            put(n,'原文存在近似编号 '+pair['first']+' 与 '+pair['second']+'，请分别核对')
    for n in bad:put(n,'双语版文字层长度异常')
    for n in empty:put(n,'正文未检出中文')
    for n in symbols:put(n,'新增缺字或未还原占位符')
    for n in info.get('rotated_pages',[]):put(n,'旋转页需核对')
    for n in info.get('skipped_highlights',[]):put(n,'部分原文高亮无法安全复现')
    for n in info.get('unknown_symbol_pages',[]):put(n,'检测到可疑的旧字体编码，请对照原图确认数值符号')
    for n,_,_ in info.get('small_type',[]):put(n,'局部字号较小')
    for n,y in missing:put(n,'文字框可能为空')
    for n,y in cutoffs:put(n,'部分译文字形未在原区域检出')
    for n,y in crowded:put(n,'小标题与正文间距偏小')
    for n,y in caption_alerts:put(n,'图表编号前可能有残留字母')
    for c in cells:put(c['page'],f"表格第 {c['row']} 行第 {c['col']} 列{c['reason']}")
    for s in english_runs:put(s['page'],f"连续 {s['lines']} 行疑似英文正文")
    for r in refs:
        if not r['match']:put(r['page'],'参考文献文字层与原文有差异')
    for n in info.get('collision_pages',[]):put(n,'疑似文字重叠')
    for n in info.get('unresolved_edges',[]):put(n,'行首或行尾可能残留英文字母')
    for a in info.get('column_review',[])+info.get('reflow_review',[]):put(a[0],'栏间衔接或小标题需复核')
    for pages in info.get('split_review',[]):
        for n in pages or [0]:put(n,'跨段公式占位符不匹配，已回退')
    for e in info.get('review',[]):
        if e.get('repeated_labels') and not e['original_restored']:
            for n in e['pages'] or [0]:
                put(n,'译文多次使用 '+', '.join(e['repeated_labels'])+'，请核对是否重复了原意')
            continue
        for n in e['pages'] or [0]:
            put(n,('部分原文待译' if e['original_restored'] else '译文需复核')+'（'+'、'.join(labels.get(s,s) for s in e['reason'])+'）')
    info['warnings']={str(n):sorted(reasons) for n,reasons in sorted(warnings.items())}
    info['layout_review_pages']=sorted(i for i in warnings if i)
    info['review_required']=bool(warnings)
    return warnings

labels={'formula':'公式或标记','digits':'数字','number/unit':'数值与单位','sign':'数值正负号','arrow':'箭头或比较符号','cut':'句子可能未完成',
        'ellipsis':'多余省略号','identifier':'编号','untranslated':'英文残留','empty':'空译文','short':'长度异常'}
def report(folder,info):
    t=usage(info)
    def pages(l):return '、'.join(map(str,l)) or '无'
    s=['PaperGuard  /  质检记录','',info['file'],f"{info['pages']} 页    {info['model']}    {info['effort']}",
       '','需要复核的页面' if info['review_required'] else '自动检查未发现需提示的异常。']
    for pg,notes in info.get('warnings',{}).items():
        s.append((f'第 {pg} 页' if pg!='0' else '未定位到页码')+'    '+'，'.join(notes))
    for j,v in enumerate(info.get('review',()),1):
        s.append(f"  {j}. 第 {pages(v['pages'])} 页    原文开头    {v['source']}")
    s+=['','版面与内容',f"单栏或侧栏 {info['layouts'].count('single')} 页    双栏 {info['layouts'].count('double')} 页    混合 {info['layouts'].count('mixed')} 页",
        f"段落拼接 {len(info['joined_segments'])} 组    公式区 {len(info['formula_regions'])} 处    算法区 {len(info['algorithm_regions'])} 处",
        f"保留图例的矢量图 {len(info.get('plot_regions',[]))} 个    原样保留代码块 {len(info.get('code_regions',[]))} 处    重复页眉页脚 {len(info.get('running_margins',[]))} 处",
        f"临时副本中按已核实字形校正的旧式符号字体 {len(info.get('symbol_fonts',[]))} 个",
        f"表格 {len(info['tables'])} 张    逐格核查 {info['table_cells_checked']} 格    提醒 {len(info['table_review'])} 格    本地译出常用标签 {info.get('local_table_labels',0)} 种"]
    names={'grid':'有框线','shaded':'带底色','ruled':'横线分隔','booktabs':'三线表','vector':'原图保留，无文字层','complex-original':'结构复杂，保留原表','segmented':'分段横线表','spanning':'多级跨列表头'}
    names['dense']='数值密集三线表'
    for tab in info['tables']:
        s.append(f"  第 {tab['page']} 页    {names.get(tab['mode'],tab['mode'])}    非空格 {tab['cells']}    单独排版 {tab['text_cells']} 格"+('    表注单独处理' if tab.get('footnote') else ''))
    checks=info.get('reference_check',[])
    s+=['参考文献保留页（含局部）    '+pages(sorted(set(c['page'] for c in checks))) if info['keep_references'] else '按设置将参考文献纳入翻译',
        f"参考文献区域文字核对    {sum(c['match'] for c in checks)}/{len(checks)}",
        f"双语版改按可见字形核对通过的页码    {pages(info.get('side_glyph_matches',[]))}",
        f"双语左侧复现原文高亮 {len(info.get('highlight_pages',[]))} 处    不复制批注正文或作者信息",
        f"原样保留期刊角标 {len(info.get('publication_badges',[]))} 处    分开排版主副标题 {len(info.get('headline_pages',[]))} 处",
        f"原文近似编号提示 {len(info.get('source_identifier_pairs',[]))} 组    已核对重复乘号 {len(info.get('duplicate_products',[]))} 处",
        f"移回原算式或图例的乘号 {len(info.get('restored_operators',[]))} 处    修正日期或比较符号重复 {len(info.get('literal_repairs',[]))} 行",
        f"仅含重复名称引起的数字差异 {info.get('repeated_subjects',0)} 段，已保留提示，不单独发起重译",
        f"行内上下标按线性记法排版的页码    {pages(info.get('inline_math_pages',[]))}    修正残留尾字 {len(info.get('clipped_endings',[]))} 处",
        f"复用合格段落 {info['segment_hits']}    复用整批 {info.get('cache_hits',0)}    自动修复 {info['repaired_segments']} 段    部分退回原文 {info['fallback_segments']} 段",
        f"本地复用版面 {info.get('layout_reuse',0)} 页    调整标题间距 {info.get('heading_spacing',0)} 处    修复图表编号 {len(info.get('caption_prefixes',[]))} 处",
        f"分段复核保留 {info.get('retained_review_characters',0)} 个原文字母或符号    沿用上次复核 {info.get('previously_reviewed_parts',0)} 处",
        '','本次翻译器用量',f"共 {t['requests']} 次请求    输入 {t['input_tokens']:,}    输出 {t['output_tokens']:,}    合计 {t['total_tokens']:,} Token",
        f"其中服务端缓存输入 {t['cached_input_tokens']:,}    有 {t['unknown_calls']} 次未返回统计",
        f"解析 {info.get('parse_s',0)} 秒    翻译 {info.get('translation_s',0)} 秒    排版和质检 {info.get('layout_s',0)} 秒    总耗时 {info.get('elapsed_s',0)} 秒",
        '','页码按 PDF 自第一页计。检测只覆盖可提取的文字和版面，无法保证语义或公式完全正确。',
        '原始图片、作者资料、公式和数据格可能保留英文。请在双语版核实关键内容。',
        'Token 报告仅统计翻译器收到的用量，不代表订阅额度的精确扣减。']
    (Path(folder)/'质检报告.txt').write_text('\n'.join(s)+'\n',encoding='utf-8-sig')

