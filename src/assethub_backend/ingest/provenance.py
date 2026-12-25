"""Read only a bounded sidecar for one explicitly verified NAS file."""
import io
import json
import re
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from assethub_backend.ingest.shared_original import read_verified

class Limited(io.BytesIO):
    def write(self,data):
        if self.tell()+len(data)>2_000_000:
            raise ValueError('large manifest')
        return super().write(data)

import hashlib
import os
from pathlib import Path
from functools import lru_cache


def metadata(data,path):
    out={'manifest':True}
    for field,key in [('source_product_id','item_id'),('source_shop_id','shop_id'),('source_price','price'),('source_name','name'),('source_url','source_url')]:
        val=data.get(key)
        if type(val) not in (str,int,float):continue
        value=' '.join(str(val).split())
        if not value or len(value)> (2048 if field=='source_url' else 255):continue
        if field=='source_url':
            u=urlsplit(value)
            if u.scheme not in ('http','https') or not u.hostname or u.username:continue
            if u.hostname=='weidian.com' or u.hostname.endswith('.weidian.com'):out['source_type']='weidian'
        out[field]=value
    if re.search('微店|weidian',path,re.I):out['source_type']='weidian'
    return out


def manifest_index(root,base,name):
    buf=Limited()
    read_verified(root,(base/name).as_posix(),dest=buf)
    data=json.loads(buf.getvalue().decode('utf-8-sig'))
    if not isinstance(data,dict) or not isinstance(data.get('manifest'),list):
        return {},{}
    meta=metadata(data,str(root/base))
    meta['manifest_file']=name
    # Same physical listing can be scanned through overlapping registered roots.
    identity=meta.get('source_product_id') or name
    key=os.path.normcase(str(root/base))+'\0'+identity
    meta['manifest_key']=hashlib.sha256(key.encode()).hexdigest()
    entries={}
    for entry in data['manifest']:
        if isinstance(entry,dict) and isinstance(entry.get('file'),str):
            rel=entry['file'].replace(chr(92),'/').removeprefix('./')
            entries.setdefault(rel,[]).append(entry.get('bytes'))
    return meta,entries


def registered_roots():
    from assethub_backend.catalog import native
    with native.db() as c:
        c.execute('SELECT mount_root FROM asset_storage WHERE id NOT IN (2,3)')
        return [Path(r['mount_root']) for r in c.fetchall() if r['mount_root']]


def directory_index(root,base):
    folder=root/base
    index={}
    current=root
    for part in base.parts:
        current=current/part
        if current.is_symlink() or current.is_junction():return {}
    with os.scandir(folder) as files:
        for entry in files:
            if not entry.name.lower().endswith('.json'):continue
            try:
                st=entry.stat(follow_symlinks=False)
                if not 0<st.st_size<=2_000_000:continue
                meta,paths=manifest_index(root,base,entry.name)
            except (OSError,ValueError,RecursionError):
                continue
            for path,sizes in paths.items():
                index.setdefault(path,[]).append((meta,sizes))
    return index


# Import workers walk folders in order. Keep only recent folders, and never
# reuse a snapshot for a later scan, even if directory timestamps are unchanged.
@lru_cache(maxsize=8)
def snapshot(batch,root,base):
    return directory_index(root,base)


@lru_cache(maxsize=2)
def batch_roots(batch):
    return registered_roots()


def provenance(root,path,size=None,roots=(),batch=None):
    file=PurePosixPath(path)
    if file.is_absolute() or '..' in file.parts or (root/file).parent.name.lower() not in (
            'images','videos','sku_imgs','sku_images','imgs'):
        return {}
    target=root/file
    folder=target.parent.parent
    if not folder.is_relative_to(root):
        root=max((r for r in roots if folder.is_relative_to(r)),
                 key=lambda r:len(r.parts),default=None)
        if root is None:return {}
    base=folder.relative_to(root)
    rel=target.relative_to(folder).as_posix()
    try:
        index=directory_index(root,base) if batch is None else snapshot(batch,root,base)
    except OSError:
        return {}
    matches={meta['manifest_file']:meta for meta,sizes in index.get(rel,())
             if size is None or any(b is None or str(b)==str(size) for b in sizes)}
    if not matches:return {}
    if len({m['manifest_key'] for m in matches.values()})>1:
        return {'manifest_conflict':True}
    return matches[min(matches,key=lambda n:(n.lower()!='info.json',n))]
