"""Offline synthetic chart comparison. Run with PYTHONPATH=src and pre-opt beside this repo."""
import base64
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

import cv2
import numpy as np

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2].parent / 'v2-audit/pre-opt/src/assethub_backend'
scratch = tempfile.TemporaryDirectory()
os.environ['LOCALAPPDATA'] = scratch.name
from assethub_backend.analysis import scenes
from assethub_backend.providers import bailian


def baseline(name):
    spec = importlib.util.spec_from_file_location('before', BASE / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ffmpeg(*args):
    return subprocess.check_output(['ffmpeg', '-nostdin', '-v', 'error', *map(str,args)])


def bench():
    before = baseline('analysis/scenes.py')
    old = baseline('providers/bailian.py')
    root = Path(scratch.name)
    folder = root/'1'
    folder.mkdir()
    src, proxy = folder/'original.mp4', folder/'proxy.mp4'
    ffmpeg('-f','lavfi','-i','testsrc2=size=1920x1080:rate=24:duration=4',
           '-vf',"hflip=enable='between(t,1,1.99)+gte(t,3)',negate=enable='gte(t,2)'",
           '-c:v','libx264','-preset','veryfast','-crf','12',src)
    ffmpeg('-i',src,'-vf','scale=768:432','-c:v','libx264','-preset','veryfast','-crf','25',proxy)
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    ticks = before.detect(proxy)[0]
    assert len(ticks)>=3 and scenes.detect(proxy)[0] == ticks
    assert [p.read_bytes() for p in before.render(proxy,folder,ticks)] == [
        p.read_bytes() for p in scenes.render(proxy,folder,ticks,side=512)]
    select = '+'.join(f'eq(n,{t})' for t in ticks)
    reference = ffmpeg('-i',src,'-vf',f"fps=8:round=up,select='{select}'",'-fps_mode','vfr',
                       '-pix_fmt','bgr24','-f','rawvideo','-')
    refs = np.frombuffer(reference,dtype=np.uint8).reshape(-1,1080,1920,3)
    assert len(refs)==len(ticks)
    result = dict(chart='testsrc2 mirrored/inverted cuts 1920x1080 24fps 4s H.264 CRF12 → proxy 768x432 CRF25',
                  ticks_8hz=ticks, metric='Mean BGR PSNR (dB) vs original decoded ticks, Lanczos4 upsample to 1080p',
                  timing='Median ms, 3 runs after warmup. Render + two preview calls per frame. Includes local original SHA256, excludes common scene detection and inference.')
    for name in ('before','proxy768','original768','original1024'):
        times = []
        for _ in range(4):
            start = time.perf_counter()
            if name=='before':
                paths = before.render(proxy,folder,ticks)
                preview = old.preview
            else:
                original = scenes.local_original(proxy,root,1,digest) if name.startswith('original') else None
                paths = scenes.render(proxy,folder,ticks,side=1024 if name.endswith('1024') else 768,original=original)
                preview = lambda path: bailian.preview(path,generated=True)
            inputs = [base64.b64decode(preview(path)) for path in paths]
            assert inputs == [base64.b64decode(preview(path)) for path in paths]
            times.append((time.perf_counter()-start)*1000)
        scores = []
        for ref, raw in zip(refs,inputs):
            frame = cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
            scores.append(cv2.PSNR(ref,cv2.resize(frame,(1920,1080),interpolation=cv2.INTER_LANCZOS4)))
        result[name] = dict(psnr_db=round(statistics.mean(scores),2),
                            ms=round(statistics.median(times[1:]),1),bytes=sum(map(len,inputs)),
                            unchanged_jpeg=all(p.read_bytes()==b for p,b in zip(paths,inputs)))
    print(json.dumps(result,indent=2,ensure_ascii=False))
    (HERE/'video.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n',encoding='utf8')


if __name__=='__main__':
    bench()
