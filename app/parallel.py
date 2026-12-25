"""Bounded translation workers. Only the coordinator writes the progress log."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import os, time, json, hashlib, ctypes, tempfile
from ctypes import wintypes

class SlowDown(Exception):
    pass

class InvalidSegments(Exception):
    pass

def memory_mb():
    # MEMORYSTATUSEX has DWORD length/load and seven DWORDLONG fields.
    buf=(ctypes.c_uint64*8)()
    buf[0]=ctypes.sizeof(buf)
    try:
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(buf)):
            return int(buf[2]//1048576)
    except AttributeError:pass
    return None

def plan(texts):
    # Balance long paragraphs and short figure labels without changing page order.
    items=sorted(texts,key=lambda x:(-len(x),x))
    # Keep short-label batches compact without repeating the CLI context
    # for each small group. Long dense data uses a lower ceiling.
    limit=20700
    n=max(1,(len(items)+91)//92,(sum(map(len,items))+limit-1)//limit)
    out=[[] for _ in range(n)]
    weights=[0]*n
    for s in items:
        i=min((i for i in range(n) if len(out[i])<92),key=weights.__getitem__)
        out[i].append(s)
        weights[i]+=len(s)+16
    # PDF callbacks can race. Use the same deterministic order for the payload
    # and cache key across runs, regardless of callback arrival order.
    return [x for x in out if x]

def crypt(raw,protect):
    class Blob(ctypes.Structure):
        _fields_=[('length',wintypes.DWORD),('buf',ctypes.c_void_p)]
    buf=ctypes.create_string_buffer(raw)
    src=Blob(len(raw),ctypes.addressof(buf))
    dst=Blob()
    lib=ctypes.windll.crypt32
    fn=lib.CryptProtectData if protect else lib.CryptUnprotectData
    if not fn(ctypes.byref(src),None,None,None,None,1,ctypes.byref(dst)):
        raise OSError('无法访问当前 Windows 账号下的翻译缓存。')
    try:return ctypes.string_at(dst.buf,dst.length)
    finally:
        ctypes.memset(dst.buf,0,dst.length)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.buf))

class Checkpoints:
    def __init__(self,path,version):
        self.folder=path/hashlib.sha256(version.encode()).hexdigest()
        self.folder.mkdir(parents=True,exist_ok=True)

    def path(self,part):
        return self.folder/(hashlib.sha256(json.dumps(part,ensure_ascii=False).encode()).hexdigest()+'.bin')

    def get(self,part):
        path=self.path(part)
        if not path.is_file():return None
        try:return json.loads(crypt(path.read_bytes(),False))
        except (OSError,ValueError):return None

    def save(self,part,values):
        b=crypt(json.dumps(values,ensure_ascii=False).encode(),True)
        with tempfile.NamedTemporaryFile(dir=self.folder,delete=False) as f:
            f.write(b)
        os.replace(f.name,self.path(part))

def schedule(pieces, workers, invoke, validate, cache, read_cache, info, record, emit, memory=memory_mb):
    auto=workers=='auto'
    if not auto and str(workers) not in tuple('12345678'):raise ValueError('并发数应为 1 到 8。')
    cap=6 if auto else int(workers)
    limit=3 if auto else cap
    todo=deque()
    results={}
    live={}
    start=time.monotonic()
    events=[]
    info.update(peak_parallel=0,parallel_changes=events,completed_batches=0,cache_hits=0,workers=workers)
    def change(n,why):
        nonlocal limit
        limit=max(1,min(n,cap))
        events.append(dict(at=round(time.monotonic()-start,2),limit=limit,reason=why,available_mb=memory()))
    available=memory() if auto else None
    if available is not None:
        limit=min(limit,1 if available<500 else 2 if available<900 else 3)
    change(limit,'start')
    for idx,part in enumerate(pieces,1):
        vals=cache.get(part) if read_cache else None
        if vals is not None:
            try:validate(part,vals)
            except (InvalidSegments,TypeError):vals=None
        if vals is None:todo.append((idx,part,0))
        else:
            results.update(zip(part,vals))
            info['cache_hits']+=1
            info['completed_batches']+=1
    def report():
        done=info['completed_batches']
        emit(f'PROGRESS|{done}|{len(pieces)}|{len(live)}|{limit}|{info["cache_hits"]}')
        record()
    def perform(idx,part,attempt,m):
        begin=time.monotonic()
        try:
            vals=invoke(part,m)
            validate(part,vals)
            return vals
        finally:m['seconds']=round(time.monotonic()-begin,2)
    delay_until=0
    next_raise=start+5
    next_mem=start+2
    failure=None
    with ThreadPoolExecutor(max_workers=cap,thread_name_prefix='translate') as pool:
        report()
        while (todo and not failure) or live:
            now=time.monotonic()
            if auto and todo and now>=next_mem:
                mb=memory()
                next_mem=now+2
                if mb is not None and mb<430 and limit>1:
                    change(limit-1,'memory')
                    next_raise=now+12
                elif now>=next_raise and limit<cap and (mb is None or mb>=max(750,limit*280)) and len(live)+len(todo)>limit:
                    change(limit+1,'stable')
                    next_raise=now+5
            started=False
            while todo and len(live)<limit and not failure and now>=delay_until:
                idx,part,retry=todo.popleft()
                m={'batch':idx,'attempt':retry+1,'segments':len(part),'start_s':round(now-start,2)}
                task=pool.submit(perform,idx,part,retry,m)
                live[task]=(idx,part,retry,m)
                info['peak_parallel']=max(info['peak_parallel'],len(live))
                started=True
            if started:report()
            if not live:
                if not failure and todo:time.sleep(min(.5,max(.01,delay_until-time.monotonic())))
                continue
            done,_=wait(live,timeout=1,return_when=FIRST_COMPLETED)
            for f in done:
                idx,part,retry,m=live.pop(f)
                info['calls'].append(m)
                try:
                    vals=f.result()
                    cache.save(part,vals)
                    results.update(zip(part,vals))
                    info['completed_batches']+=1
                    m['status']='ok'
                except (SlowDown,InvalidSegments) as exc:
                    m['status']=type(exc).__name__
                    if retry>=2:
                        failure=failure or RuntimeError(f'第 {idx} 批重试后仍失败。{exc} 已保存通过校验的批次。')
                    else:
                        if isinstance(exc,SlowDown):
                            if auto:change(max(1,limit//2),'rate_or_timeout')
                            delay_until=time.monotonic()+5*(2**retry)
                            next_raise=delay_until+12
                        todo.appendleft((idx,part,retry+1))
                        emit(f'第 {idx} 批稍后重试 · {exc}')
                except Exception as exc:
                    m['status']='failed'
                    failure=failure or exc
                report()
    if failure:raise failure
    return results
