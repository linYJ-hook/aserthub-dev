"""Reuse the exact sampled JPEGs across two Celery workers until indexing succeeds."""
from pathlib import Path
import tempfile,os,re
def retain(root,job,frames):
    if not job.get('revision'):return
    dest=root/'sampling'/str(job['ref'])/job['revision']
    dest.mkdir(parents=True,exist_ok=True)
    for f in frames:
        with tempfile.NamedTemporaryFile(dir=dest,delete=False) as tmp:tmp.write(f.read_bytes())
        os.replace(tmp.name,dest/f.name)
def reuse(root,a):
    if not isinstance(root,Path) or not a.get('revision'):return []
    dest=root/'sampling'/str(a['id'])/a['revision']
    frames=sorted(dest.glob('*.jpg'))
    if len(frames)!=len(a.get('shots',[])):return []
    if any(not p.stem.isdigit() or int(p.stem)/2!=s.get('seconds') for p,s in zip(frames,a['shots'])):return []
    return frames
def release(root,a):
    if not isinstance(root,Path) or not re.fullmatch('[a-f0-9]{64}',a['revision']):return
    dest=root/'sampling'/str(int(a['id']))/a['revision']
    if dest.is_dir():
        for p in dest.glob('*.jpg'):
            if p.stem.isdigit():p.unlink(missing_ok=True)
        try:dest.rmdir()
        except OSError:pass
