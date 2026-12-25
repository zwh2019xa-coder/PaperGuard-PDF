"""Align callback text with PDF reading order, reconnect continuations and check translations."""
import re, unicodedata
from collections import Counter
from structure import norm,joinlines
import reading,scientific
from functools import reduce
MARKERS=re.compile(r'\{v\d+\}|</?style\b[^>]*>')
# Only whole table cells are eligible. Never use a substring match in prose.
CELL_LABELS={'Mean':'均值','Median':'中位数','Range':'范围','Mean, %':'均值，%',
    'Mean (SD)':'均值（SD）','Median (range)':'中位数（范围）','Mean ± SD':'均值 ± SD',
    'Parameter':'参数','Total':'合计','Value':'数值','Group':'组别','Unit':'单位',
    'Molecular formula':'分子式','Monoisotopic molecular weight, Da':'单同位素分子质量，Da',
    'Molecular weight, Da':'分子质量，Da','Retention time, min':'保留时间，min',
    'Air':'空气','Carbogen':'卡波金混合气','Inspiratory gas':'吸入气体'}
def local_label(key):
    if key in CELL_LABELS:return CELL_LABELS[key]
    m=re.fullmatch(r'([A-Z]{2,8}\d{1,6}) dose (\([a-zA-Zμµ]+ [a-z]+[−–-]1\))',key)
    if m:return m[1]+' 剂量 '+m[2]
    m=re.fullmatch(r'(Whole blood|Plasma) % of ([A-Z]{2,6}) \((\d+–\d+ h) postdose\) (\[[a-g]\])',key)
    if m:return ('全血' if m[1]=='Whole blood' else '血浆')+'中占 '+m[2]+' 的比例（给药后 '+m[3]+'，%）'+m[4]
    m=re.fullmatch(r',\s*(h|min|ms|s|d),\s*((?:(?:arithmetic|geometric)\s+)?(?:mean|median))\s*\((range|SD)\)',key)
    if m:
        desc={'mean':'均值','median':'中位数','geometric mean':'几何均值','arithmetic mean':'算术平均值'}.get(m[2])
        if desc:return '，'+m[1]+'，'+desc+'（'+('范围' if m[3]=='range' else m[3])+'）'
    m=re.fullmatch(r'(Urine|Feces|Total)(\s+%[A-Z][a-z]?\s+[Nn]\s*=\s*\d+)',key)
    if m:return {'Urine':'尿液','Feces':'粪便','Total':'合计'}[m[1]]+m[2]
TERMS={'hemoglobin':'血红蛋白','ligand':'配体','allostery':'变构','molecular dynamics':'分子动力学',
 'drug discovery':'药物发现','binding affinity':'结合亲和力','drug repurposing':'药物再利用',
 'agent':'智能体','selectivity':'选择性','benchmark':'基准测试','candidate compound':'候选化合物',
 'hit discovery':'命中化合物发现','decision making':'决策','binding pocket':'结合口袋',
 'allosteric':'变构','wet-lab':'湿实验','secondary target':'次级靶点','inhibitory activity':'抑制活性',
 'protein folding':'蛋白质折叠','neural network':'神经网络','confidence interval':'置信区间'}
URL=re.compile(r'(?:https?://|www\.)[^\s{}<>]+|10\.\d{4,9}/[\w.();:/-]+|[\w.+-]+@[\w.-]+\.\w+|\[\d+(?:\s*[,–-]\s*\d+)*\]')
def protected(s):
    if not re.search('[a-zA-Z]',MARKERS.sub('',s)):return True
    if re.fullmatch(r"[A-Z][A-Za-z-]+ et al\.",s):return True
    if len(s)<170 and re.search(r"(?:\.\s*\.\s*\.|…)\s*[A-Z][A-Za-z-]+ et al\.$",s):return True
    if re.fullmatch(r'(?i)page\s+\d+\s+(?:of|/)\s+\d+',s):return True
    if re.fullmatch(r'[A-Za-zα-ω][\wα-ω .&:/–-]{4,80}\s*\((?:19|20)\d\d\)\s*\d{1,4}\s*:\s*\d{1,6}',s):return True
    if re.match(r'^(?:\d+[., ]+|\{v\d+\})[A-Z]',s) and len(s)<200 and re.search(r'\b(?:Department of|University of|University|Research Center|Institute of|School of|College of)\b',s):return True
    if re.fullmatch(r'(?:doi\s*[:.]?\s*)?10\.\d{4,9}/\S+',s,re.I):return True
    return bool(URL.fullmatch(s) or re.fullmatch(r'(?:[A-Z\d][A-Z\d-]*|[A-Za-z]+[A-Z][A-Za-z]*\d+|[A-Za-z]+-[A-Z]\d*)',s) and not s.isupper() and not s[0].islower()
        or re.fullmatch(r'(?:[A-Z][a-z-]+ [A-Z][a-z-]+(?:, |\.| and )){1,40}',s)
        or '@' in s and re.search(r'\b[\w.+-]+@[\w.-]+\.\w+',s) and len(s)<250 and not re.search(r'\b(?:contact|email|correspondence|available)\b',s,re.I))

def glossary(texts):
    alltext=' '.join(sorted(texts))
    low=alltext.lower()
    terms={k:v for k,v in TERMS.items() if k in low}
    if 'agent' in terms and not re.search(r'\b(?:agentic|llm|multi-agent|autonomous agents?|software agents?|ai agents?)\b',low):
        terms.pop('agent')
    # Recurrent mixed-case identifiers and hyphenated proper names, selected per paper.
    matches=re.findall(r'\b(?:[A-Z][a-z]+-[A-Z][a-z]+ [A-Z][a-z]{3,}|[A-Z][a-z]+[A-Z][a-zA-Z0-9]+(?:-[A-Z][A-Za-z0-9]+)?)\b',alltext)
    names=[k for k,n in Counter(matches).most_common(16) if n>=3]
    return terms,names

def fingerprint(s):
    return re.sub('[^a-z0-9]','',norm(s).lower())

def source_map(index,source):
    maps=[]
    for raw in index:
        clean=unicodedata.normalize('NFKC',raw).replace('\xad','-')
        loc=[x.start() for x in re.finditer('[A-Za-z0-9]',clean)]
        maps.append((''.join(clean[i].lower() for i in loc),clean,loc))
    bounds=[]
    mapped={}
    for s in source:
        if MARKERS.search(s):continue
        key=fingerprint(s)
        if len(key)<9:continue
        hits=[]
        for i,(stream,page,loc) in enumerate(maps):
            pos=stream.find(key)
            if pos<0:continue
            if stream.find(key,pos+1)>=0:hits.append(None)
            hits.append((i,pos,pos+len(key)))
            if len(hits)>1:break
        if len(hits)!=1:continue
        i,x,y=hits[0]
        stream,page,loc=maps[i]
        # Recover missing inter-word spaces but retain the callback's outer punctuation.
        orig=norm(s)
        edge=list(re.finditer('[A-Za-z0-9]',orig))
        middle=page[loc[x]:loc[y-1]+1]
        if re.sub(r'\s+','',middle)==re.sub(r'\s+','',orig[edge[0].start():edge[-1].end()]):
            mapped[s]=orig[:edge[0].start()]+norm(middle)+orig[edge[-1].end():]
        bounds.append((i,x,y,s))
    return sorted(bounds),maps,mapped

def groups(source,index,info):
    bounds,maps,mapped=source_map(index,source)
    taken=set()
    links=[]
    out=[]
    for j,(i,x,y,s) in enumerate(bounds):
        if s in taken or len(s)<35 or not re.search(r'[a-z,–-]$',s) or re.match(r'^(?:Fig(?:ure)?|Table)\s*\d',s):continue
        for k,u,v,b in bounds[j+1:]:
            if k>i+3:break
            if b in taken or len(b)<12:continue
            if k==i:
                if u!=y:break
                if not re.match('[a-z]',b) and not s.endswith(('-',',')):break
                if len(s)<110 and not s.startswith('“') and not s.endswith('-'):break
            else:
                if len(maps[i][0])-y>8 or len(s)<55:break
                # Never skip intervening paragraphs when matching the first
                # continuation. Known illustrations/boxes use reading.plan().
                if u>100 or k>i+1 and any(len(v[0])>95 for v in maps[i+1:k]):break
                if u>18 and not re.search(r'(?:page\d+of\d+|vol\d+|etal|(?:open)?access|https?|www)',
                                            maps[k][0][:u]):break
                if re.match(r'^[A-Z][a-z]+\s+[a-z]',b) and not s.endswith(('-',',')):break
                if len(b)<(45 if u<=8 else 90) or re.match(r'^(?:Fig(?:ure)?|Table|Scheme|Plate)\s*\d',b):continue
                if not re.match('[a-z]',b) and not re.search(r'(?:,|whereas|and|or|with|by|to|from|of|the)$',s):
                    if re.match(r'(?i)(?:example|case study|figure|table)',maps[k][1].lstrip()):continue
                    break
            merged=joinlines([mapped.get(s,s),mapped.get(b,b)])
            out.append(((s,b),merged))
            links.append(dict(pages=[i+1,k+1],split_word=s.endswith('-'),boundary=[s[-34:],b[:34]]))
            taken.update((s,b))
            break
    info['joined_segments']=[dict(pages=v['pages'],split_word=v['split_word']) for v in links]
    return out+[((s,),mapped.get(s,s)) for s in sorted(source) if s not in taken]

def split_translation(orig,t):
    return reading.distribute(orig,t)

def canonical(s):
    s=norm(s)
    s=re.sub(r'(?<=\w)- +(?!and\b|or\b|to\b)(?=[a-z])','-',s)
    return s.replace('‐','-').replace('‑','-')

quantities=scientific.unit_values
issues=scientific.scientific_issues

def locate(s,index):
    stream=re.sub(r'[^a-z0-9]',' ',MARKERS.sub(' ',norm(s).lower()))
    words=re.findall(r'[a-z0-9]+',stream)
    if not words:return []
    raw=''.join(words)
    if len(raw)<5:return []
    for k in (6,4,3,2):
        if len(words)<k:continue
        probes=[''.join(words[j:j+k]) for j in range(0,len(words)-k+1,max(k,len(words)//5))]
        probes=[x for x in probes if len(x)>=9]
        counts=[sum(x in v for x in probes) for v in index]
        if max(counts,default=0)>0:
            return [n+1 for n,x in enumerate(counts) if x==max(counts)]
    return [n+1 for n,x in enumerate(index) if raw in x]

class Segments:
    def __init__(self,source,index,items,keep,info):
        self.direct={}
        self.todo={}
        self.restore={}
        self.info=info
        self.links=[]
        records=groups(source,index,info)
        self.pages={}
        self.joined=set()
        self.force=set()
        self.table=set()
        self.original={}
        self.glossary_skips=0
        self.local_text={}
        self.index=[fingerprint(x) for x in index]
        self.locations={}
        seen=set(source)
        for i,row in items.items():
            for obj in row:
                s=obj['text']
                self.locations.setdefault(s,set()).add(i+1)
                if obj['kind'] in ('body','footnote','cell'):self.force.add(s)
                if obj['kind']=='cell':self.table.add(s)
        for orig,pg,kind in getattr(items,'links',[]):
            if any(x in seen for x in orig):continue
            records.append((orig,reduce(reading.join,orig)))
            seen.update(orig)
        info['joined_segments'].extend(info.get('reading_links',[]))
        for row in items.values():
            for o in row:
                s=o['text']
                if s not in seen:
                    records.append(((s,),s))
                    seen.add(s)
        for orig,s in records:
            text=canonical(s)
            if len(orig)==1 and orig[0] in self.table:
                label=local_label(text)
                if label and not issues(text,label):
                    self.direct[orig[0]]=label
                    info['local_table_labels']=info.get('local_table_labels',0)+1
                    continue
            if len(orig)==1 and (protected(text) or (keep and len(re.findall(r'\((?:19|20)\d{2}\)',s))>=4 and len(MARKERS.findall(s))>=4 and 'et al.' in s)):
                self.direct.update((x,x) for x in orig)
                continue
            if len(orig)==1 and re.fullmatch(r'(?:[A-Z0-9]{1,6}(?:[-/_][A-Z0-9]{1,9})*|(?:p|P|IC|EC|LD)\d{1,3})',text) and text not in {'RESULT','DATA','METHOD','TABLE','FIG','AUTHOR','NOTES','CODE','TITLE','AIM','GOAL','TASK'}:
                self.direct[orig[0]]=orig[0]; continue
            # The unmasked string is the key. Even identical marker skeletons
            # must not reuse a translation with a different number or unit.
            payload=text;spans={}
            if any(x in self.force for x in orig):self.force.add(payload)
            if len(orig)>1:self.joined.add(payload)
            self.original.setdefault(payload,orig)
            self.todo.setdefault(payload,[]).append((orig,spans))
        info['kept_local_segments']=len(self.direct)
        info['model_segments']=len(self.todo)
        self.terms,self.names=glossary(self.todo)
        info.update(glossary=self.terms,protected_names=self.names)
    def page_numbers(self,key):
        if key not in self.pages:
            pages=set()
            for s in self.original.get(key,(key,)):
                known=self.locations.get(s)
                pages.update(known or locate(s,self.index))
            self.pages[key]=sorted(pages)
        return self.pages[key]
    def unpack(self,values):
        target=dict(self.direct)
        # Match an explicit, recurring English label with its source ID only.
        recurring=Counter(re.findall(r'\b(?:Site|Target|Group|Model|Compound|Cohort|Sample|Chain) (?:[A-Z]|\d{1,3})\b',' '.join(self.todo)))
        labels={'Site':'位点','Target':'靶点','Group':'组','Model':'模型','Compound':'化合物',
                'Cohort':'队列','Sample':'样本','Chain':'链'}
        changes=0
        for key,group in self.todo.items():
            for orig,spans in group:
                t=values[key]
                for label in re.findall(r'\b(?:Site|Target|Group|Model|Compound|Cohort|Sample|Chain) (?:[A-Z]|\d{1,3})\b',key):
                    if recurring[label]<2:continue
                    word,num=label.split()
                    t,n=re.subn(labels[word]+r'\s*'+num+r'(?![a-zA-Z0-9])',label,t)
                    changes+=n
                for m,x in spans.items():t=t.replace(m,x)
                pieces=split_translation(orig,t)
                if len(orig)>1 and any(Counter(MARKERS.findall(a))!=Counter(MARKERS.findall(b)) for a,b in zip(orig,pieces)):
                    # Movable placeholders are local to a BabelDOC callback.
                    # A failed allocation must never use a marker from a neighbour.
                    pieces=list(orig)
                    self.info.setdefault('split_review',[]).append(self.page_numbers(key))
                if len(orig)>1:self.links.append(dict(chars=[len(x) for x in pieces]))
                target.update(zip(orig,pieces))
        self.info['join_checks']=self.links
        self.info['normalized_labels']=changes
        return target
