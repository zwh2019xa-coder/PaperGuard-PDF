"""Reuse detections within one document only. Does not modify the PDF runtime."""
from copy import deepcopy
import hashlib,os,time
from threading import Lock

def load(info):
    from babeldoc.docvision import doclayout
    import numpy as np
    # Only this CLI process creates the private layout model, before workers
    # start. Do not patch onnxruntime itself or any installer/Conda files.
    ort=doclayout.onnxruntime
    threads=max(1,min(4,(os.cpu_count() or 4)//2))
    class LocalProvider:
        def __getattr__(self,name):return getattr(ort,name)
        def InferenceSession(self,*args,**kw):
            if len(args)<2 and 'sess_options' not in kw:
                options=ort.SessionOptions()
                options.intra_op_num_threads=threads
                options.inter_op_num_threads=1
                options.add_session_config_entry('session.intra_op.allow_spinning','0')
                kw['sess_options']=options
            return ort.InferenceSession(*args,**kw)
    try:
        doclayout.onnxruntime=LocalProvider()
        engine=doclayout.DocLayoutModel.load_available()
    finally:doclayout.onnxruntime=ort
    predict=engine.predict
    cache={};mutex=Lock()
    info.update(local_layout_threads=threads,layout_detections=0,layout_reuse=0)
    def detect(image,*args,**kw):
        geo=kw.get('geometry')
        if args or set(kw)-{'geometry'} or geo is None or not isinstance(image,np.ndarray) or image.ndim!=3:
            return predict(image,*args,**kw)
        key=(tuple(image.shape),image.dtype.str,geo.page_width_pt,geo.page_height_pt,geo.render_dpi,
             hashlib.sha256(np.ascontiguousarray(image)).digest())
        with mutex:
            if key in cache:
                info['layout_reuse']+=1
                return deepcopy(cache[key])
        out=predict(image,*args,**kw)
        with mutex:
            if len(cache)<800:cache[key]=deepcopy(out)
            info['layout_detections']+=1
        return out
    engine.predict=detect
    return engine

