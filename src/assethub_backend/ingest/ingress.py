"""Local web uploads only. No directory discovery or user-controlled paths."""
from assethub_backend.storage import runtime_paths as runtime
import errno,json,hashlib,subprocess,os,tempfile,shutil,re
from pathlib import Path
from PIL import Image
from fastapi import HTTPException
from assethub_backend.catalog import native
from assethub_backend.media import media_contract as mc
from assethub_backend.taxonomy import normalize as norm
from contextlib import contextmanager
from filelock import FileLock, Timeout
import logging
import uuid

IMAGES={'jpeg','jpg','webp','png','gif','bmp','tiff','tif','heic','avif'}
VIDEO={'mov','mp4','m4v'}
LIMIT=2*1024**3

def prepare_video(path,base):
    # Validate the container and video stream before writing any catalog row.
    command=[runtime.FFPROBE,'-v','error','-protocol_whitelist','file','-f','mov','-select_streams','v:0',
        '-show_entries','stream=width,height:format=duration','-of','json',str(path)]
    probe=json.loads(subprocess.check_output(command,stderr=subprocess.DEVNULL,timeout=15))
    if not probe.get('streams'):
        raise mc.PreviewError('未找到视频画面轨道')
    duration=float(probe['format']['duration'])
    stream=probe['streams'][0]
    if not 0<duration<=14400:
        raise mc.PreviewError('视频时长无效或超过 4 小时')
    if not 0<stream['width']*stream['height']<=40000000:
        raise mc.PreviewError('视频分辨率无效或超过 4000 万像素')
    subprocess.run([runtime.FFMPEG,'-v','error','-nostdin','-protocol_whitelist','file','-threads','2','-f','mov','-i',str(path),
        '-map','0:v:0','-frames:v','1','-vf','scale=768:768:force_original_aspect_ratio=decrease','-threads','1','-q:v','3',str(base/'preview.jpg')],
        stderr=subprocess.DEVNULL,check=True,timeout=25)
    return duration

def attach(c,ref,revision,src,digest,size,doc):
    from assethub_backend.ingest.bind_source import clues
    storage = src.get('storage', 1)
    rel,mtime,meta=src['path'],src['mtime'],src['meta']
    # Never lock unrelated paths or gaps during concurrent source inserts.
    c.execute("SELECT source_id,asset_id,sha256 FROM asset_source WHERE storage_id=%s AND relative_path=%s AND BINARY relative_path=BINARY %s AND status='available'",(storage,rel,rel))
    matches=c.fetchall()
    row=next((b for b in matches if b['asset_id']==ref and b['sha256']==digest),None)
    for old in matches:
        if old['sha256']!=digest:
            c.execute("UPDATE asset_source SET status='changed' WHERE source_id=%s AND status='available'",(old['source_id'],))
    if not row:
        c.execute("""INSERT INTO asset_source(asset_id,revision,storage_id,relative_path,original_filename,file_size,sha256,modified_at,status,provenance)
          VALUES (%s,%s,%s,%s,%s,%s,%s,FROM_UNIXTIME(%s),'available',%s)""",
          (ref,revision,storage,rel,Path(rel).name,size,digest,mtime,native.dump(meta)))
    else:
        c.execute("UPDATE asset_source SET status='available',modified_at=FROM_UNIXTIME(%s),provenance=%s WHERE source_id=%s",(mtime,native.dump(meta),row['source_id']))
    evidence=clues(rel,meta,storage)
    doc.setdefault('clues',{}).update(evidence)
    c.execute("UPDATE asset SET doc=%s WHERE id=%s",(native.dump(doc),ref))

def check_admission(result):
    reasons={'size_chart':'尺码表','outfit':'穿搭或试穿','multiple_products':'多个商品'}
    reason=result.get('reason')
    if reason=='review_required':
        raise HTTPException(422,'本地模式无法判断单品，请启用商品预检后重试')
    if reason in reasons:
        raise HTTPException(422,'图片预检未通过：'+reasons[reason])
    if result.get('decision')!='allow':
        raise HTTPException(422,'图片预检未通过，未入库')


def check_existing(doc):
    for shot in doc.get('shots',[]):
        fields=shot.get('fields',{})
        purpose=fields.get('素材用途',[])
        products=shot.get('products') or []
        if '尺码表' in purpose:check_admission(dict(reason='size_chart'))
        if (set(purpose)&{'穿搭展示','上脚展示'} or set(fields.get('展示方式',[]))&{'上身','上脚'}
            or '试穿' in fields.get('拍摄类型',[])):check_admission(dict(reason='outfit'))
        variants=False
        if fields.get('商品构成')==['同款双色']:
            from assethub_backend.analysis.merch import color_variants
            variants=color_variants(products)
        if (len(products)>1 and not variants) or any(p.get('quantity') in ('多件','多双') for p in products):
            check_admission(dict(reason='multiple_products'))


@contextmanager
def reserve(key,timeout=30):
    # All Windows workers share the same media root. OS locks die with the worker.
    root=native.MEDIA/'.locks'
    root.mkdir(exist_ok=True)
    lock=FileLock(str(root/(key[:4]+'.lock')))
    try:
        lock.acquire(timeout=timeout)
    except Timeout:
        raise HTTPException(409,'相同素材正在处理') from None
    try:
        yield
    finally:
        lock.release()


def recover():
    """Check only interrupted publications. Never delete uncommitted originals."""
    with native.db() as c:
        c.execute('SELECT id FROM asset LIMIT 1')
        c.fetchone()
    root=native.MEDIA/'.publishing'
    if not root.exists():return
    for marker in root.glob('*.pending'):
        m=re.fullmatch(r'([0-9a-f]{64})-([1-9][0-9]*)-([0-9a-f]{64})[.]pending',marker.name)
        if not m:continue
        key,ref,digest=m.groups()
        try:
            with reserve(key,0):
                if not marker.exists():continue
                with native.db() as c:
                    c.execute('SELECT digest FROM asset WHERE id=%s',(int(ref),))
                    row=c.fetchone()
                dest=native.MEDIA/ref
                if row:
                    if row['digest']!=digest or not dest.is_dir():
                        logging.error('Publication needs manual review: %s',ref)
                        continue
                elif dest.exists():
                    hold=native.MEDIA/'.recovery'
                    hold.mkdir(exist_ok=True)
                    dest.rename(hold/(ref+'-'+uuid.uuid4().hex))
                    logging.warning('Uncommitted media preserved for review: %s',ref)
                marker.unlink(missing_ok=True)
        except HTTPException:
            continue


def existing(c,kind,key):
    column='digest' if kind=='video' else 'visual'
    c.execute('SELECT id,ext,digest,revision,doc FROM asset WHERE deleted IS NULL AND kind=%s AND '
              +column+'=%s ORDER BY id LIMIT 1',(kind,key))
    return c.fetchone()


def prepare_payload(file,base,ext,shared):
    video=ext in VIDEO
    path=base/('original.'+ext)
    sha=hashlib.sha256()
    with path.open('xb') as out:
        while block:=file.read(1024*1024):
            if out.tell()+len(block)>(LIMIT if video else 64*1024**2):raise HTTPException(413,'文件过大')
            out.write(block)
            sha.update(block)
    digest=sha.hexdigest()
    if shared:
        shared['digest']=digest
        if 'mtime_ns' in shared:
            info=os.fstat(file.fileno())
            if path.stat().st_size!=shared['size'] or info.st_mtime_ns!=shared['mtime_ns']:
                raise HTTPException(409,'Source changed')
    try:
        visual=None;duration=None;raw=None
        if video:duration=prepare_video(path,base)
        else:
            raw=mc.canonical(path.read_bytes(),upload=True)
            visual=hashlib.sha256(raw).hexdigest()
            (base/'preview.jpg').write_bytes(raw)
        with Image.open(base/'preview.jpg') as img:
            img.thumbnail((384,384))
            img.convert('RGB').save(base/'thumb.jpg',quality=82)
    except mc.PreviewError as exc:
        reason=str(exc)
    except subprocess.TimeoutExpired as exc:
        reason=f'视频处理超时（{exc.timeout} 秒）'
    except subprocess.CalledProcessError as exc:
        reason='无法读取视频信息' if exc.cmd[0]==runtime.FFPROBE else '视频首帧解码失败'
    except FileNotFoundError as exc:
        if exc.filename in (runtime.FFMPEG,runtime.FFPROBE,runtime.CONVERT):
            reason='找不到 '+Path(exc.filename).name
        else:
            reason='未生成预览文件，请检查视频首帧' if video else '找不到临时图片文件'
    except PermissionError:
        reason='没有读写临时预览文件的权限'
    except Image.UnidentifiedImageError:
        reason='无法读取生成的 JPEG 预览'
    except OSError as exc:
        reason='本机磁盘空间不足' if exc.errno==errno.ENOSPC else '预览文件读写失败'
    except (TypeError,IndexError,ValueError,KeyError):
        reason='无法解析视频时长或分辨率' if video else '无法识别图片格式，请检查文件头'
    else:
        return path,digest,visual,duration,raw
    raise HTTPException(422,'无法生成素材预览：'+reason)


def preflight(file,ext,size,mtime_ns):
    # Reuse the local staging pipeline without admission, publication or catalog writes.
    with tempfile.TemporaryDirectory(dir=native.MEDIA) as tmp:
        _,digest,_,_,_=prepare_payload(file,Path(tmp),ext,dict(size=size,mtime_ns=mtime_ns))
        return digest


def upload(file,admit,shared=None):
    name=Path(file.filename.replace(chr(92),'/')).name
    ext=Path(name).suffix.lstrip('.').lower()
    if ext not in IMAGES|VIDEO or len(name)>255:raise HTTPException(415,'不支持此格式')
    video=ext in VIDEO
    if not video and re.search(r'尺码对照表|尺码表|尺寸对照表|size[ _-]*(chart|guide)',Path(name).stem,re.I):
        raise HTTPException(422,'图片预检未通过：尺码表')
    kind='video' if video else 'image'
    with tempfile.TemporaryDirectory(dir=native.MEDIA) as tmp:
        base=Path(tmp)/"payload"
        base.mkdir()
        path,digest,visual,duration,raw=prepare_payload(file.file,base,ext,shared)
        if shared and shared.get('expected') and shared['expected']!=(visual or digest):
            raise HTTPException(409,'Source changed')
        key=visual or digest
        size=path.stat().st_size
        with reserve(key):
            with native.db() as c:
                match=existing(c,kind,key)
            if not match:
                snapshot=norm.stamp()
                if not video:
                    result=admit(raw)
                    check_admission(result)
                    norm.check_version(result)
                    norm.check_version(snapshot)
                if video and shared:
                    tmp=base/'proxy.mp4'
                    subprocess.run([runtime.FFMPEG,'-v','error','-nostdin','-threads','2','-protocol_whitelist','file','-f','mov','-i',str(path),
                '-map','0:v:0','-map','0:a:0?','-vf','scale=768:768:force_original_aspect_ratio=decrease:force_divisible_by=2',
                '-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast','-crf','25','-threads','2','-c:a','aac',
                '-movflags','+faststart',str(tmp)],stderr=subprocess.DEVNULL,check=True,timeout=1200)
            with native.db() as c:
                prior=match
                match=existing(c,kind,key)
                if prior and not match:raise HTTPException(409,'Asset changed')
                if match:
                    ref=match['id']
                    if not video:check_existing(json.loads(match['doc']))
                    if shared:
                        c.execute("SELECT doc FROM asset WHERE id=%s AND deleted IS NULL FOR UPDATE",(ref,))
                        latest=c.fetchone()
                        if not latest:raise HTTPException(409,'Asset changed')
                        match['doc']=latest['doc']
                    if shared:
                        attach(c,ref,match['revision'],shared,digest,path.stat().st_size,json.loads(match['doc']))
                    elif digest!=match['digest']:
                        c.execute("SELECT source_id FROM asset_source WHERE asset_id=%s AND sha256=%s",(ref,digest))
                        if not c.fetchone():
                            dest=native.MEDIA/str(ref)/digest
                            if not dest.exists():os.link(path,dest)
                            c.execute("""INSERT INTO asset_source(asset_id,revision,storage_id,relative_path,original_filename,
                              file_size,sha256,status) VALUES(%s,%s,2,%s,%s,%s,%s,'available')""",
                              (ref,match['revision'],str(ref)+'/'+digest,name,path.stat().st_size,digest))
                    action='duplicate:'+str(shared['item']) if shared else 'duplicate'
                    native.event(c,ref,action)
                    return dict(id=ref,status='duplicate')
                doc=dict(title=name,filename=name,tags=[],shots=[],links=[],clues={},source='处理中')
                c.execute("""INSERT INTO asset(kind,ext,revision,digest,visual,doc,duration,state)
                          VALUES(%s,%s,%s,%s,%s,%s,%s,'queued')""",(kind,ext,digest,digest,visual,native.dump(doc),duration))
                ref=c.lastrowid
                job=dict(ref=ref,stored=digest,revision=digest,fields=[1,8],**snapshot)
                if not video and result.get('dictionary_version'):
                    job['admission']=result
                if shared:
                    from assethub_backend.index.writeback import live_key
                    attach(c,ref,digest,shared,digest,size,doc)
                    job.update(shared=True,live=live_key(path),batch_item=shared['item'])
                    path.unlink()
                if visual:job['preview_sha']=visual
                c.execute('UPDATE asset SET pending=%s WHERE id=%s',(native.dump(job),ref))
                native.event(c,ref,'upload')
                if shared:native.event(c,ref,'import:'+str(shared['item']))
                journal=native.MEDIA/'.publishing'
                journal.mkdir(exist_ok=True)
                marker=journal/f'{key}-{ref}-{digest}.pending'
                marker.touch(exist_ok=False)
                base.rename(native.MEDIA/str(ref))
            # A commit failure can be ambiguous. Reconcile on startup, never
            # delete the destination when the database response is lost.
            try:marker.unlink(missing_ok=True)
            except OSError:logging.warning('Deferred journal cleanup for %s',ref)
        return dict(id=ref,status='queued')
