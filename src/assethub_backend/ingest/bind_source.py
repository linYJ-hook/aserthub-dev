"""Bind one verified path to an existing asset. No folder discovery."""
import hashlib,json,os,re,sys,tempfile
from pathlib import Path
from assethub_backend.ingest.provenance import provenance
from assethub_backend.catalog import native
from assethub_backend.media import media_contract
from assethub_backend.ingest.shared_original import ROOT,check_mount,read_verified

def clues(path,meta,storage=1):
    file=Path(path)
    directory=file.parent.as_posix()
    out={}
    def add(key,reason):
        out[hashlib.sha256(key.encode()).hexdigest()]=reason
    if meta.get('manifest') and not meta.get('manifest_key') and directory!='.':
        add('manifest/'+str(file.parent.parent),'清单目录')
    m=re.match(r'^([0-9]{7,18})_(?:主图|SKU|详情图|视频)(?:_|$)',file.stem,re.I)
    if m:add(f'file/{directory}/{m[1]}','文件编号')
    def style(s):
        return (re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9-]{3,64}',s) and re.search('[A-Za-z]',s)
                and re.search('[0-9]',s) and not re.fullmatch(r'(IMG|VID|DSC|PXL|MVIMG|CAM|DJI)[-0-9]+',s,re.I))
    m=re.fullmatch(r'([^_ ]+)[_ ](?:主图|正面|背面|侧面|鞋底|细节|上脚|开箱|装箱|视频)(?:[_ -]?\d+)?',file.stem)
    if m and style(m[1]):add(f'style/{directory}/{m[1]}','款名与视角')
    m=re.fullmatch(r'(.+)/(QC|开箱|单独细节展示|上脚|装箱)/([^/]+)',directory)
    if m and (style(m[3]) or (m[1].endswith('/鞋子开箱') and m[2]!='装箱'
            and re.fullmatch(r'[a-zA-Z0-9\u3400-\u9fff_-]{3,48}',m[3])
            and not re.search(r'其他|杂项|合集|混合|未分类|开箱|^IMG|^VID|^DSC|^CAM|^\d+$',m[3],re.I))):
        add(f'shoot/{m[1]}/{m[3]}','拍摄目录')
    if storage!=1:
        out={hashlib.sha256(f'{storage}/{key}'.encode()).hexdigest():v for key,v in out.items()}
    if meta.get('manifest') and meta.get('manifest_key'):
        out[meta['manifest_key']]='清单目录'
    return out

def bind(ref,path):
    check_mount()
    visual=None
    with tempfile.TemporaryFile() as buf:
        image=Path(path).suffix.lower() in ('.jpg','.jpeg','.png','.webp','.gif','.bmp','.tif','.tiff','.avif','.heic')
        sha,size,mtime=read_verified(ROOT,path,dest=buf if image else None)
        if image and size<=128*1024**2:
            buf.seek(0)
            visual=hashlib.sha256(media_contract.canonical(buf.read(),upload=True)).hexdigest()
    meta=provenance(ROOT,path,size)
    with native.db() as c:
        c.execute('SELECT * FROM asset WHERE id=%s AND deleted IS NULL FOR UPDATE',(ref,))
        row=c.fetchone()
        if not row:raise ValueError('Unknown asset')
        original=native.files(row)['original']
        if original.exists():
            with original.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=row['digest']:raise ValueError('Stored original changed')
        if sha!=row['digest'] and not (row['kind']=='image' and visual and visual==row['visual']):
            raise ValueError('Preview or original mismatch')
        c.execute('SELECT source_id,sha256 FROM asset_source WHERE asset_id=%s AND storage_id=1 AND BINARY relative_path=BINARY %s',(ref,path))
        old=c.fetchone()
        if old:
            if old['sha256']!=sha:raise ValueError('Source changed')
            c.execute('UPDATE asset_source SET provenance=%s WHERE source_id=%s',(native.dump(meta),old['source_id']))
        else:
            c.execute("""INSERT INTO asset_source(asset_id,revision,storage_id,relative_path,original_filename,
                file_size,sha256,modified_at,status,provenance) VALUES(%s,%s,1,%s,%s,%s,%s,FROM_UNIXTIME(%s),'available',%s)""",
                (ref,row['revision'],path,Path(path).name,size,sha,mtime,native.dump(meta)))
        doc=json.loads(row['doc'])
        doc.setdefault('clues',{}).update(clues(path,meta))
        c.execute('UPDATE asset SET doc=%s WHERE id=%s',(native.dump(doc),ref))
        native.event(c,ref,'bind')

if __name__=='__main__':
    if (os.name != 'nt' and os.getuid()!=33) or len(sys.argv)!=3:sys.exit('Run as www-data: bind_source.py ID relative/path')
    bind(int(sys.argv[1]),sys.argv[2].replace(chr(92),'/'))
    print('Bound #'+sys.argv[1])
