"""Read a single explicitly bound file. No discovery or path input from HTTP."""
import os
import stat
import hashlib
import tempfile
from contextlib import ExitStack
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

ROOT=Path('/mnt/assethub-materials')

def read_verified(root,relative,expected=None,dest=None):
    parts=relative.split('/')
    if any(p in ('','.','..') or p.endswith((' ','.')) or any(c in p for c in ':\\\0') for p in parts):
        raise ValueError('invalid relative path')
    with ExitStack() as stack:
        flags=os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK
        fd=os.open(root,flags|os.O_DIRECTORY)
        stack.callback(os.close,fd)
        for p in parts[:-1]:
            fd=os.open(p,flags|os.O_DIRECTORY,dir_fd=fd)
            stack.callback(os.close,fd)
        fd=os.open(parts[-1],flags,dir_fd=fd)
        file=stack.enter_context(os.fdopen(fd,'rb'))
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not info.st_size or (expected and info.st_size!=int(expected['file_size'])):
            raise ValueError('wrong size')
        digest=hashlib.sha256()
        while block:=file.read(1024*1024):
            digest.update(block)
            if dest is not None: dest.write(block)
        if expected and digest.hexdigest()!=expected['sha256']:
            raise ValueError('wrong digest')
        return digest.hexdigest(),info.st_size,int(info.st_mtime)

def check_mount():
    if not ROOT.is_mount() or not os.statvfs(ROOT).f_flag & os.ST_RDONLY:
        raise OSError('read-only share unavailable')

def original(ref,meta):
    row=meta['binding']
    storage=str(row['storage_id'])
    if storage not in ('1','2','3') or row['status']!='available' or row['asset_key']!=row['current_key']:
        raise HTTPException(409,'Source binding needs verification')
    try:
        root=ROOT
        if storage=='1':check_mount()
        elif storage=='2':
            if row['relative_path']!=f"{ref}/{row['sha256']}": raise ValueError('invalid upload binding')
            root=Path('/var/lib/assethub-native/media')
        else:raise ValueError('unknown storage')
        tmp=tempfile.TemporaryFile()
        try:
            _,size,_=read_verified(root,row['relative_path'],row,tmp)
            tmp.seek(0)
        except BaseException:
            tmp.close()
            raise
    except ValueError:
        raise HTTPException(409,'Source file changed') from None
    except OSError:
        raise HTTPException(503,'Shared original unavailable') from None
    def chunks():
        with tmp:
            while block:=tmp.read(1024*1024):
                yield block
    return StreamingResponse(chunks(),media_type='application/octet-stream',
        headers={'Content-Length':str(size),'Content-Disposition':f'attachment; filename="asset-{ref}-download.{meta["ext"]}"'},
        background=BackgroundTask(tmp.close))
