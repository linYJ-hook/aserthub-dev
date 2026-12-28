"""Reuse the exact sampled JPEGs across two Celery workers until indexing succeeds."""
from pathlib import Path
from assethub_backend.analysis.scenes import seconds
import hashlib
import io
import tempfile,os,re
from PIL import Image


def safe_jpeg(raw):
    """For internal FFmpeg output only, never a trust signal for uploads."""
    if not (len(raw)<=2_000_000 and raw.startswith(b'\xff\xd8\xff') and raw.endswith(b'\xff\xd9')):
        return False
    try:
        with Image.open(io.BytesIO(raw),formats=['JPEG']) as image:
            if max(image.size)>1024 or any(k!='APP0' or not v.startswith(b'JFIF\0')
                                          for k,v in image.applist):
                return False
            image.load()
            return True
    except (OSError,ValueError,Image.DecompressionBombError):
        return False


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
    for p,s in zip(frames,a['shots']):
        digest=s.get('frame_sha256')
        if digest and (p.is_symlink() or p.stat().st_size>2_000_000 or
                       hashlib.sha256(p.read_bytes()).hexdigest()!=digest):return []
        if (p.stem.startswith('s') != (s.get('sampling')==4)
                or seconds(p) is None or seconds(p)!=s.get('seconds')):return []
    return frames
def release(root,a):
    if not isinstance(root,Path) or not re.fullmatch('[a-f0-9]{64}',a['revision']):return
    dest=root/'sampling'/str(int(a['id']))/a['revision']
    if dest.is_dir():
        for p in dest.glob('*.jpg'):
            if seconds(p) is not None:p.unlink(missing_ok=True)
        try:dest.rmdir()
        except OSError:pass
