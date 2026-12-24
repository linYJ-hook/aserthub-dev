"""Native AssetHub catalog."""
from contextlib import contextmanager
from pathlib import Path
import json,os,hashlib
import pymysql

MEDIA=Path('/var/lib/assethub-native/media')
def dump(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
@contextmanager
def db():
    cfg=json.loads(Path('/etc/assethub-native.json').read_text())
    con=pymysql.connect(**cfg,charset='utf8mb4',cursorclass=pymysql.cursors.DictCursor,connect_timeout=4,read_timeout=15)
    try:
        with con.cursor() as c:yield c
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:con.close()

def files(row):
    base=MEDIA/str(row['id'])
    return dict(original=base/('original.'+row['ext']),preview=base/'preview.jpg',thumb=base/'thumb.jpg',video=base/'proxy.mp4')

def event(c,ref,action):
    c.execute('INSERT INTO changes(asset_id,action) VALUES(%s,%s)',(ref,action))

def storage():
    with db() as c:
        c.execute('SELECT * FROM asset_storage WHERE id=1')
        return c.fetchone()

def bindings(c,rows):
    grouped={r['id']:[] for r in rows}
    if not grouped:return grouped
    c.execute("""SELECT s.* FROM asset_source s JOIN asset a ON a.id=s.asset_id AND a.revision=s.revision
                 WHERE a.deleted IS NULL AND a.id IN %s ORDER BY source_id""",(tuple(grouped),))
    for b in c.fetchall():
        ref=b.pop('asset_id')
        b.pop('revision')
        b['provenance']=json.loads(b['provenance'] or '{}')
        if b['modified_at']:b['modified_at']=str(b['modified_at'])
        if b['storage_id']!=1:b['relative_path']=None
        grouped[ref].append(b)
    return grouped

def document(row):
    return dict(json.loads(row['doc']),id=row['id'],revision=row['revision'],type=row['kind'],ext=row['ext'])

def catalog(ref=0,mode=''):
    ids=[int(i) for i in str(ref).split(':')] if ref else []
    if len(ids)>100 or any(i<=0 for i in ids):raise ValueError('invalid ids')
    if not ids and mode in ('batch','boards','paths','sources','download','preview'):raise ValueError('IDs required')
    with db() as c:
        c.execute("SELECT id,kind,ext,revision,doc,digest,duration,state FROM asset WHERE deleted IS NULL"+
                  (" AND id IN %s" if ids else "")+" ORDER BY id DESC",(tuple(ids),) if ids else ())
        rows=c.fetchall()
        if not rows:return []
        first=rows[0]
        paths=files(first)
        if mode in ('sources','paths') or mode.startswith('download'):
            grouped=bindings(c,rows)
            if mode=='paths':
                c.execute('SELECT unc_root FROM asset_storage WHERE id=1')
                root=c.fetchone()['unc_root']
                return [dict(id=r['id'],type=r['kind'],unc_root=root,bindings=[b for b in grouped[r['id']] if b['storage_id']==1 and b['status']=='available']) for r in rows]
            choices=grouped[first['id']]
            if mode=='sources':
                if paths['original'].is_file():
                    choices.insert(0,dict(source_id=0,storage_id=3,original_filename=json.loads(first['doc']).get('filename','original.'+first['ext']),
                        file_size=paths['original'].stat().st_size,status='available'))
                return dict(id=first['id'],sources=choices)
            chosen=int(mode.split(':')[1]) if ':' in mode else None
            if chosen!=0:
                b=next((b for b in choices if b['status']=='available' and
                        (b['storage_id']==1 if chosen is None else b['source_id']==chosen)),None)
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
