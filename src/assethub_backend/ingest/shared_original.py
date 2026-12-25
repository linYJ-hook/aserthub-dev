"""Read a single explicitly bound file. No discovery or path input from HTTP."""
from assethub_backend.storage import runtime_paths as runtime
import os
import stat
import hashlib
import tempfile
from contextlib import ExitStack
from pathlib import Path
from fastapi import HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

ROOT = Path(os.environ.get('ASSETHUB_SHARE_ROOT', '')) if runtime.WINDOWS else Path('/mnt/assethub-materials')

def open_source(stack, root, parts):
    if runtime.WINDOWS:
        import ctypes
        import msvcrt
        path = root.resolve(strict=True)
        for part in parts:
            path = path / part
            if path.is_reserved() or path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError('invalid source path')
        file = stack.enter_context(path.open('rb'))
        # Verify the opened handle too, in case a directory changed during open.
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(file.fileno()))
        buffer = ctypes.create_unicode_buffer(32768)
        length = ctypes.windll.kernel32.GetFinalPathNameByHandleW(handle, buffer, len(buffer), 0)
        if not 0 < length < len(buffer):
            raise OSError('unavailable source path')
        final = buffer.value.removeprefix('\\\\?\\')
        if final.startswith('UNC\\'):
            final = '\\\\' + final[4:]
        if Path(final) != path:
            raise ValueError('source path changed')
        return file

    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(root, flags | os.O_DIRECTORY)
    stack.callback(os.close, fd)
    for part in parts[:-1]:
        fd = os.open(part, flags | os.O_DIRECTORY, dir_fd=fd)
        stack.callback(os.close, fd)
    return stack.enter_context(os.fdopen(os.open(parts[-1], flags, dir_fd=fd), 'rb'))

def read_verified(root,relative,expected=None,dest=None):
    parts=relative.split('/')
    if any(p in ('','.','..') or p.endswith((' ','.')) or any(c in p for c in ':\\\0') for p in parts):
        raise ValueError('invalid relative path')
    with ExitStack() as stack:
        file = open_source(stack, root, parts)
        info=os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or not info.st_size or (expected and info.st_size!=int(expected['file_size'])):
            raise ValueError('wrong size')
        digest=hashlib.sha256()
        while block:=file.read(1024*1024):
            digest.update(block)
            if dest is not None: dest.write(block)
        if expected and digest.hexdigest()!=expected['sha256']:
            raise ValueError('wrong digest')
        return digest.hexdigest(),info.st_size,int(info.st_mtime)

def check_mount(root=None):
    root = ROOT if root is None else root
    if runtime.WINDOWS:
        if not root.is_absolute() or not root.is_dir() or root.is_junction() or root.is_symlink():
            raise OSError('ASSETHUB_SHARE_ROOT unavailable')
        return
    if not root.is_mount() or not os.statvfs(root).f_flag & os.ST_RDONLY:
        raise OSError('read-only share unavailable')

def original(ref,meta):
    row=meta['binding']
    storage=str(row['storage_id'])
    if not storage.isdecimal() or row['status']!='available' or row['asset_key']!=row['current_key']:
        raise HTTPException(409,'Source binding needs verification')
    try:
        root=ROOT
        if row.get('mount_root') and storage not in ('2','3'):
            root = Path(row['mount_root'])
            check_mount(root)
        elif storage=='1':check_mount()
        elif storage=='2':
            if row['relative_path']!=f"{ref}/{row['sha256']}": raise ValueError('invalid upload binding')
            root=runtime.MEDIA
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
