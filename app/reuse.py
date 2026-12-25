"""Local exact-match translation cache, controlled retries and usage reporting."""
from collections import Counter
from pathlib import Path
import hashlib, re, time, os
import scientific as sc, parallel
from segments import issues
VERSION='journal-2026.12-v2'
class Memory:
    def __init__(self,base,sha,model,effort,keep,enabled=True):
        self.enabled=enabled;self.new={};self.older={};self.staged={}
        self._repeated={}
        key=sha+model+effort
        self.disk=parallel.Checkpoints(base/'segments',VERSION+key+str(keep))
        if not enabled:return
        # Only match encrypted imports from the same paper, model and effort.
        if keep and (base/'legacy'/hashlib.sha256(key.encode()).hexdigest()).is_dir():
            older=parallel.Checkpoints(base/'legacy',key).get(['source']) or []
            for s,t,flags in older:
                if isinstance(s,str) and isinstance(t,str) and not issues(s,t):
                    self.older[s]=t
        data=self.disk.get(['validated']) or {}
        if isinstance(data,dict):self.new=data
    def fetch(self,keys):
        out={};stats=Counter()
        index={}
        def compact(v):
            return re.sub(r'\s+','',v)
        for k,t in self.new.items():
            if len(k)<80 or not isinstance(t,str):continue
            idx=compact(k)
            if idx not in index:index[idx]=(k,t)
            elif index[idx] and t!=index[idx][1]:index[idx]=None
        for s in keys:
            for name,store in [('segment',self.new),('imported',self.older)]:
                value=store.get(s)
                if isinstance(value,str) and not issues(s,value):
                    out[s]=value;stats[name]+=1;break
            if s not in out and isinstance(self.new.get(s),str):
                t=self.new[s]
                if issues(s,t)==['digits'] and sc.repeated_subject(s,t):
                    self._repeated[s]=t
            # The publisher may break a line differently when a header is
            # masked. Never merge short labels or merge adjacent numbers.
            if s in out or len(s)<80:continue
            hit=index.get(compact(s))
            if not hit:continue
            key,value=hit
            if (sc.numbers(s)!=sc.numbers(key) or sc.unit_values(s)!=sc.unit_values(key)
                or sc.MARK.findall(s)!=sc.MARK.findall(key)
                or re.findall(r'\b[A-Za-z]{1,2}\s+\d+\b',s)!=re.findall(r'\b[A-Za-z]{1,2}\s+\d+\b',key)
                or issues(s,value)):continue
            out[s]=value;stats['whitespace']+=1
        return out,dict(stats)
    def commit(self,values):
        # Keep old valid entries when the current batch is only a partial retry.
        data=self.disk.get(['validated']) or {}
        if not isinstance(data,dict):data={}
        for s,t in values.items():
            if not issues(s,t):data[s]=t
        self.disk.save(['validated'],data)
    def remember_pending(self,values):
        # Saved separately so provisional answers never count as validated.
        if values:self.disk.save(['pending'],values)
    def pending(self):
        if not self.enabled:return {}
        raw=self.disk.get(['pending']) or {}
        result=raw.copy() if isinstance(raw,dict) else {}
        for s,t in self._repeated.items():result.setdefault(s,t)
        return result

def prepare(seg,memory,info):
    valid,stats=memory.fetch(seg.todo)
    pending=memory.pending()
    review={s:pending[s] for s in seg.todo if s not in valid and isinstance(pending.get(s),str)}
    valid.update(review)
    new=[s for s in seg.todo if s not in valid]
    info.update(segment_hits=len(valid)-len(review),provisional_segments=len(review),segment_cache=stats,cached_source_characters=sum(map(len,valid)),
        pending_segments=len(new),pending_characters=sum(map(len,new)),engine=VERSION)
    return valid,parallel.plan(new)

def protect_request(batch,force=False):
    output=[];restore=[]
    for v in batch:
        # A marker only hides content, never the neighboring spaces or the
        # preceding decimal separator. Keep sparse masks on a first attempt.
        value,masked=sc.protect(v,force=force)
        output.append(value);restore.append(masked)
    return output,restore
def unmask(output,restore):
    return [sc.expand(v,spans) if isinstance(v,str) else v for v,spans in zip(output,restore)]
def normalize(s,t):
    # Local formatting fixes are permitted only when the source confirms them.
    if not isinstance(t,str):return ''
    # A label such as 2D or 3D can legitimately be translated into Chinese.
    # Restore its written numeral only with one-to-one source support.
    dim=t
    for num,word in [('2','二维'),('3','三维'),('4','四维')]:
        n=len(re.findall(r'(?<![a-zA-Z0-9])'+num+r'[- ]?D(?![a-zA-Z0-9])',s))
        if n and n==t.count(word) and not re.search(r'(?i)\b(?:two|three|four)[- ]dimensional\b',s):
            dim=dim.replace(word,num+'D')
    if dim!=t and sc.numbers(dim)==sc.numbers(s):t=dim
    for num,word in enumerate('一二三四五六七八九',1):
        if re.search(r'(?i)(?<!\d)'+str(num)+r'[- ](?:membered\s+)?rings?\b',s) and word+'元环' in t:
            new=t.replace(word+'元环',str(num)+'元环')
            if sc.numbers(new)==sc.numbers(s):t=new
    if '{v' in s:
        t=re.sub(r'[｛{]\s*[vV]\s*(\d+)\s*[｝}]',lambda m:('{v'+m[1]+'}' if '{v'+m[1]+'}' in s else m[0]),t)
    if not re.search(r'\d\.\s+\d',s):
        t=re.sub(r'(?<!\d)(\d+)\.\s+(\d+)(?!\d)',lambda m:m[1]+'.'+m[2] if m[1]+'.'+m[2] in s else m[0],t)
    return t.strip()
def safe_piece(s):
    return not re.search(r'[a-z]{3,}',sc.MARK.sub('',s)) and bool(re.search(r'\d',s))

def aligned_sentences(s,t):
    """Reuse intact sentences only if matching punctuation and anchors
    give us an unambiguous, monotonic alignment. Fall back to chunks for
    list items, reordering, dropped text or an uncertain sentence count.
    """
    if len(s)<380 or not isinstance(t,str):return []
    a=re.split(r'(?<!\bDr\.)(?<!\bMr\.)(?<!\bFig\.)(?<!\bEq\.)(?<!\bvs\.)(?<!\bet al\.)(?<=[.?!])\s+(?=[A-Z][a-z]{2,}\b)',s)
    # Each split must be corroborated on the target side.
    b=re.split(r'(?<=[。！？])\s*(?=[^。！？\s])',t.strip())
    if len(a)<2 or len(a)!=len(b) or len(a)>24:return []
    pairs=list(zip(a,b))
    if any(len(x)<25 or len(y)<6 or len(y)>len(x)*1.15 or re.search(r'[A-Z]\.$',x) for x,y in pairs):return []
    ok=[not issues(x,y) for x,y in pairs]
    if not any(ok) or all(ok):return []
    for j,(x,y) in enumerate(pairs):
        if ok[j] and not (sc.MARK.search(x) or sc.numbers(x) or
                          any(w in y for w in re.findall(r'\b[A-Z][a-zA-Z\d-]{2,}\b',x))):
            return []
    return pairs

def review(seg,values,invoke,cache,read_cache,info,record,status,offline=False):
    for s in values:values[s]=normalize(s,values[s])
    bad={s:q for s,t in values.items() if (q:=issues(s,t))}
    info['initial_flags']=dict(Counter(q for reasons in bad.values() for q in reasons))
    info['recheck_segments']=len(bad)
    if bad:status(f'复核 {len(bad)} 个异常段落，保留通过检查的部分')
    jobs={};pieces={};replacements={};retained=0;attempted=set()
    repeated={}
    for s,errors in bad.items():
        labels=sc.repeated_subject(s,values[s]) if errors==['digits'] else []
        if labels:
            # A named subject may be repeated instead of a pronoun. Keep
            # the warning and the entire text without charging for a guess.
            repeated[s]=labels
            pieces[s]=[s]
            continue
        aligned=aligned_sentences(s,values[s]) if not set(errors)&{'short','empty','untranslated','cut'} else []
        frags=[x for x,y in aligned] or sc.pieces(s,480)
        for x,y in aligned:
            if not issues(x,y):
                replacements[x]=y;retained+=len(x)
        pieces[s]=frags
        for f in frags:
            if f in replacements:continue
            if safe_piece(f) and len(frags)>1:
                replacements[f]=f;continue
            if read_cache:
                v=cache.get(['#check-v3',f])
                if isinstance(v,str) and not issues(f,v):
                    replacements[f]=v;continue
                # Keep an unsuccessful, structurally valid review separate
                # from good translations. Do not charge for it repeatedly.
                v=cache.get(['#needs-review-v1',f,values[s]])
                if v is True:
                    attempted.add(f);continue
            jobs[f]=None
    info['retained_review_characters']=retained
    info['previously_reviewed_parts']=len(attempted)
    info['review_request_characters']=sum(map(len,jobs)) if not offline else 0
    if not offline:
        for n,part in enumerate(parallel.plan(jobs),1):
            m=dict(batch='repair-'+str(n),attempt=1,segments=len(part))
            info['calls'].append(m)
            try:
                vals=invoke(part,m)
                if not isinstance(vals,list) or len(vals)!=len(part) or not all(isinstance(v,str) for v in vals):
                    raise parallel.InvalidSegments('返回的复核片段数量异常')
                for f,v in zip(part,vals):
                    v=normalize(f,v)
                    if not issues(f,v):
                        replacements[f]=v;cache.save(['#check-v3',f],v)
                    else:
                        for source,parts in pieces.items():
                            if f in parts:cache.save(['#needs-review-v1',f,values[source]],True)
                m['status']='ok'
            except (parallel.InvalidSegments,parallel.SlowDown,RuntimeError) as e:
                m['status']='review';m['reason']=str(e)[:115]
            finally:record()
    pending=[];ok=0;fallback=0
    for s,parts in pieces.items():
        good=[p in replacements for p in parts]
        if all(good):
            candidate=' '.join(replacements[p] for p in parts)
            if not issues(s,candidate):
                values[s]=candidate;ok+=1;continue
        flags=issues(s,values[s])
        # A short sentence may remain in the source language if neither
        # version is safe. Never silently drop a digit, formula, or paragraph.
        hard=set(flags)&{'formula','empty','number/unit','sign','arrow','identifier','short','untranslated','cut'}
        if 'digits' in flags and sc.numbers(s)-sc.numbers(values[s]):hard.add('digits')
        if hard:
            fallback+=1
            candidate=' '.join(replacements.get(f,f) for f in parts)
            values[s]=candidate if not set(issues(s,candidate))&{'formula','number/unit','sign','digits','identifier','arrow'} else s
        pending.append(dict(reason=flags,pages=seg.page_numbers(s),source=s[:68],original_restored=bool(hard),
                            repeated_labels=repeated.get(s,[]),
                            retained_sentences=sum(not v for v in good) if hard else 0))
    info.update(repeated_subjects=len(repeated),repaired_segments=ok,review_segments=len(pending),review=pending,
                fallback_segments=fallback,local_repair_parts=len(replacements))
    return {s:t for s,t in values.items() if s not in bad or
            (not issues(s,t) and not any(e['source']==s[:68] for e in pending))}
def usage(info):
    calls=info.get('calls',[])
    stats={key:sum((c.get('usage') or {}).get(key,0) or 0 for c in calls)
        for key in ('input_tokens','cached_input_tokens','output_tokens','reasoning_output_tokens')}
    stats['total_tokens']=stats['input_tokens']+stats['output_tokens']
    stats['unknown_calls']=sum(1 for c in calls if not c.get('usage') and c.get('submitted',True))
    stats['reported_calls']=sum(1 for c in calls if c.get('usage'))
    stats['requests']=sum(1 for c in calls if c.get('submitted',True))
    info['tokens']=stats
    return stats

