"""Native AssetHub catalog."""
from assethub_backend.storage import runtime_paths as runtime
from contextlib import contextmanager
from pathlib import Path
import json,os,hashlib
import pymysql

MEDIA=runtime.MEDIA
def dump(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
from assethub_backend.storage.resources_local import db
def read_db():
    return db(readonly=True)

def trial():
    return not (runtime.DATA/'legacy-search.flag').exists()


def files(row):
    base=MEDIA/str(row['id'])
    return dict(original=base/('original.'+row['ext']),preview=base/'preview.jpg',thumb=base/'thumb.jpg',video=base/'proxy.mp4')

def event(c,ref,action):
    from assethub_backend.catalog.search_index import update
    if not action.startswith('import:'):
        update(c,ref)
    c.execute('INSERT INTO changes(asset_id,action) VALUES(%s,%s)',(ref,action))

def storage(storage_id=1):
    with db() as c:
        c.execute('SELECT * FROM asset_storage WHERE id=%s',(storage_id,))
        return c.fetchone()

def bindings(c,rows):
    grouped={r['id']:[] for r in rows}
    if not grouped:return grouped
    c.execute("""SELECT s.*,d.unc_root,d.mount_root FROM asset_source s LEFT JOIN asset_storage d ON d.id=s.storage_id JOIN asset a ON a.id=s.asset_id AND a.revision=s.revision
                 WHERE a.deleted IS NULL AND a.id IN %s ORDER BY source_id""",(tuple(grouped),))
    for b in c.fetchall():
        ref=b.pop('asset_id')
        b.pop('revision')
        b['provenance']=json.loads(b['provenance'] or '{}')
        if b['modified_at']:b['modified_at']=str(b['modified_at'])
        if b['storage_id'] in (2,3):b['relative_path']=None
        grouped[ref].append(b)
    return grouped

def document(row):
    doc=json.loads(row['doc'])
    doc.pop('classification_history',None)
    return dict(doc,id=row['id'],revision=row['revision'],type=row['kind'],ext=row['ext'])

def catalog(ref=0,mode=''):
    if isinstance(mode,tuple):
        from assethub_backend.catalog.search_index import api_page,filtered_documents
        if mode[0]=='visible':
            _,q,excluded=mode
            sql="SELECT 1 FROM asset WHERE deleted IS NULL AND state='ready'"
            args=[]
            if q.type:
                sql+=' AND kind=%s'
                args.append(q.type)
            if excluded:
                sql+=' AND id NOT IN %s'
                args.append(tuple(excluded))
            with read_db() as c:
                c.execute(sql+' LIMIT 1',args)
                return bool(c.fetchone())
        if mode[0]=='filtered':
            with read_db() as c:
                return [document(row) for row in filtered_documents(c,*mode[1:])]
        with read_db() as c:
            if mode[0]=='relations':
                _,q,rows,seed,keys,excluded=mode
                mode=(q,rows,excluded,seed,keys)
            total,ids,pairs,*filtered=api_page(c,*mode)
            items=[]
            if ids:
                if getattr(mode[0],'mode','legacy')!='legacy':
                    # Discovery hydrates the merged IDs once in visible_batch.
                    c.execute("SELECT id,revision FROM asset WHERE deleted IS NULL AND state='ready' AND id IN %s ORDER BY id DESC",(tuple(ids),))
                    items=list(c.fetchall())
                else:
                    c.execute('SELECT id,kind,ext,revision,doc FROM asset WHERE deleted IS NULL AND id IN %s ORDER BY id DESC',(tuple(ids),))
                    items=[document(row) for row in c.fetchall()]
                    for item in items:item.pop('filename',None)
        for item in items:
            if item['id'] in pairs and 'type' in item:
                role='photo' if item['type']=='image' else 'motion'
                item['live_photo']=dict(role=role,peer=pairs[item['id']])
        return dict(total=total,items=items,filtered=filtered[0] if filtered else 0)
    ids=[int(i) for i in str(ref).split(':')] if ref else []
    if len(ids)>100 or any(i<=0 for i in ids):raise ValueError('invalid ids')
    if not ids and mode in ('batch','visible_batch','boards','paths','sources','download','preview'):raise ValueError('IDs required')
    with read_db() as c:
        c.execute("SELECT id,kind,ext,revision,doc,digest,duration,state FROM asset WHERE deleted IS NULL"+
                  (" AND state='ready'" if mode=='visible_batch' else "")+
                  (" AND id IN %s" if ids else "")+" ORDER BY id DESC",(tuple(ids),) if ids else ())
        rows=c.fetchall()
        if not rows:return []
        first=rows[0]
        paths=files(first)
        if mode in ('sources','paths') or mode.startswith('download'):
            grouped=bindings(c,rows)
            if mode=='paths':
                return [dict(id=r['id'],type=r['kind'],bindings=[
                    b for b in grouped[r['id']] if b['unc_root'] and b['status']=='available'
                ]) for r in rows]
            choices=grouped[first['id']]
            if mode=='sources':
                for binding in choices:
                    binding.pop('mount_root',None)
                if paths['original'].is_file():
                    choices.insert(0,dict(source_id=0,storage_id=3,original_filename=json.loads(first['doc']).get('filename','original.'+first['ext']),
                        file_size=paths['original'].stat().st_size,status='available'))
                return dict(id=first['id'],sources=choices)
            chosen=int(mode.split(':')[1]) if ':' in mode else None
            if chosen!=0:
                b=next((b for b in choices if b['status']=='available' and
                        (b['unc_root'] if chosen is None else b['source_id']==chosen)),None)
                if b:
                    b.update(asset_key=first['revision'],current_key=first['revision'])
                    if b['storage_id']==2:b['relative_path']=str(first['id'])+'/'+b['sha256']
                    ext=Path(b['original_filename']).suffix.lower().lstrip('.')
                    return dict(binding=b,ext=ext if ext in ('jpg','jpeg','png','webp','heic','mov','mp4','avif','gif','bmp','tif','tiff') else first['ext'])
                if chosen is not None:return []
            return dict(path=str(paths['original']),ext=first['ext'])
        if mode=='preview':return dict(path=str(paths['preview']),ext='jpg')
        if mode=='versions':return [dict(id=r['id'],revision=r['revision']) for r in rows]
        result=[]
        for r in rows:
            a=document(r)
            a.pop('filename',None)
            if mode in ('index','boards'):
                paths=files(r)
                a['preview']=str(paths['preview'])
                if r['kind']=='video' and paths['video'].is_file():a['video']=str(paths['video'])
            if mode=='web':a.update(duration=r['duration'],state=r['state'])
            result.append(a)
        return result
