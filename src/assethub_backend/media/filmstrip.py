"""Review from local MP4 derivatives only. Never open a source binding."""
from assethub_backend.storage import runtime_paths as runtime
import hashlib,os,subprocess,tempfile,threading,math
from pathlib import Path
from functools import lru_cache
ROOT=runtime.AI / 'review'
STORE=runtime.MEDIA
gate=threading.BoundedSemaphore(3)

def clip(a):
    p=Path(a.get('video') or '').resolve()
    if not p.is_relative_to(STORE) or p.suffix.lower()!='.mp4' or not p.is_file():raise FileNotFoundError()
    return p

def folder(a):
    path=clip(a)
    st=path.stat()
    fingerprint=hashlib.sha256(str((a['revision'],st.st_size,st.st_mtime_ns)).encode()).hexdigest()[:20]
    return ROOT/str(int(a['id']))/fingerprint

def point(a,f):
    return folder(a)/('%d-%d.jpg'%(int(f['n']),round(float(f['seconds'])*1000)))

def sampled(a):
    return sorted([f for f in a.get('shots',[]) if f.get('seconds') is not None],key=lambda f:f['n'])[:8]

def command(args):
    with gate:
        raw=subprocess.run(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=14,check=True,env=dict(os.environ,MAGICK_THREAD_LIMIT='2')).stdout
    if not raw.startswith(b'\xff\xd8\xff'):raise ValueError('no frame')
    return raw

def grab(a,second,width=768):
    if not math.isfinite(second) or not 0<=second<=86400:raise ValueError('invalid time')
    return command([runtime.FFMPEG,'-nostdin','-loglevel','error','-threads','2','-protocol_whitelist','file',
        '-ss',f'{second:.3f}','-f','mov','-i',str(clip(a)),'-an','-frames:v','1','-vf',
        f'scale={width}:{width}:force_original_aspect_ratio=decrease','-threads','1','-q:v','3','-c:v','mjpeg','-f','image2pipe','pipe:1'])

def save(a,frames=()):
    folder(a).mkdir(parents=True,exist_ok=True)
    from assethub_backend.analysis.scenes import seconds
    by_ms={round(t*1000):p for p in frames if (t:=seconds(p)) is not None}
    for f in sampled(a):
        path=point(a,f)
        if path.is_file():continue
        src=by_ms.get(round(f['seconds']*1000))
        if src:
            raw=command([runtime.CONVERT,str(src),'-thumbnail','384x384>','-strip','-quality','83','jpeg:-'])
        else:raw=grab(a,f['seconds'],384)
        with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as tmp:tmp.write(raw)
        os.replace(tmp.name,path)

@lru_cache(maxsize=48)
def montage(tiles,columns):
    args = ['magick.exe', 'montage'] if runtime.WINDOWS else ['/usr/bin/montage']
    args += ['-background','#181b20','-fill','white','-font','Arial' if runtime.WINDOWS else 'DejaVu-Sans','-pointsize','15']
    for label,path in tiles:
        args+=['-label',label,str(path)]
    return command(args+['-tile',str(min(len(tiles),columns))+'x','-geometry','260x222+3+5','-quality','85','jpeg:-'])

def tile(a,f):
    path=point(a,f)
    if not path.is_file():raise FileNotFoundError()
    return (f"#{a['id']}   F{f['n']}   {f['seconds']:g}s",path)

def board(assets,matches=None):
    tiles=[]
    with tempfile.TemporaryDirectory() as td:
        for a in assets:
            if a.get('type')=='video' and a.get('video'):
                shots=sampled(a)
                if matches is not None:shots=[f for f in shots if f['n'] in matches[a['id']]][:4]
                for f in shots:
                    try:t=tile(a,f)
                    except FileNotFoundError:
                        fn=Path(td)/f"{a['id']}-{f['n']}.jpg"
                        fn.write_bytes(grab(a,f['seconds'],384))
                        t=('#%d  F%d  %gs'%(a['id'],f['n'],f['seconds']),fn)
                    tiles.append(t)
                if shots:continue
            cover=Path(a.get('preview') or '').resolve()
            if cover.is_relative_to(STORE) and cover.is_file() and cover.suffix=='.jpg':
                tiles.append(('#%d%s'%(a['id'],'  cover' if a['type']=='video' else ''),cover))
        if not tiles:raise FileNotFoundError()
        return montage(tuple(tiles),4)
