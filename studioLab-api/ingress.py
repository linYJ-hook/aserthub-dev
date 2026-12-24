"""Local web uploads only. No directory discovery or user-controlled paths."""
import base64,json,hashlib,subprocess,os,tempfile,shutil
from pathlib import Path
from PIL import Image
from fastapi import HTTPException
import native,media_contract as mc

IMAGES={'jpeg','jpg','webp','png','gif','bmp','tiff','tif','heic','avif'}
VIDEO={'mov','mp4','m4v'}
LIMIT=2*1024**3

def prepare_video(path,base):
    # Validate the container and video stream before writing any catalog row.
    command=['/usr/bin/ffprobe','-v','error','-protocol_whitelist','file','-f','mov','-select_streams','v:0',
        '-show_entries','stream=width,height:format=duration','-of','json',str(path)]
    probe=json.loads(subprocess.check_output(command,stderr=subprocess.DEVNULL,timeout=15))
    duration=float(probe['format']['duration'])
    stream=probe['streams'][0]
    if not 0<duration<=14400 or not 0<stream['width']*stream['height']<=40000000:raise ValueError()
    subprocess.run(['/usr/bin/ffmpeg','-v','error','-nostdin','-protocol_whitelist','file','-threads','2','-f','mov','-i',str(path),
        '-map','0:v:0','-frames:v','1','-vf','scale=768:768:force_original_aspect_ratio=decrease','-threads','1','-q:v','3',str(base/'preview.jpg')],
        stderr=subprocess.DEVNULL,check=True,timeout=25)
    return duration

def attach(c,ref,revision,src,digest,size,doc):
    from bind_source import clues
    rel,mtime,meta=src['path'],src['mtime'],src['meta']
    # Never lock unrelated paths or gaps during concurrent source inserts.
    c.execute("SELECT source_id,asset_id,sha256 FROM asset_source WHERE storage_id=1 AND BINARY relative_path=BINARY %s AND status='available'",(rel,))
    matches=c.fetchall()
    row=next((b for b in matches if b['asset_id']==ref and b['sha256']==digest),None)
    for old in matches:
        if old['sha256']!=digest:
            c.execute("UPDATE asset_source SET status='changed' WHERE source_id=%s AND status='available'",(old['source_id'],))
    if not row:
        c.execute("""INSERT INTO asset_source(asset_id,revision,storage_id,relative_path,original_filename,file_size,sha256,modified_at,status,provenance)
          VALUES (%s,%s,1,%s,%s,%s,%s,FROM_UNIXTIME(%s),'available',%s)""",
          (ref,revision,rel,Path(rel).name,size,digest,mtime,native.dump(meta)))
    else:
        c.execute("UPDATE asset_source SET status='available',modified_at=FROM_UNIXTIME(%s),provenance=%s WHERE source_id=%s",(mtime,native.dump(meta),row['source_id']))
    doc.setdefault('clues',{}).update(clues(rel,meta))
    c.execute("UPDATE asset SET doc=%s WHERE id=%s",(native.dump(doc),ref))

def upload(file,ai,shared=None):
    name=Path(file.filename.replace(chr(92),'/')).name
    ext=Path(name).suffix.lstrip('.').lower()
    if ext not in IMAGES|VIDEO or len(name)>255:raise HTTPException(415,'不支持此格式')
    video=ext in VIDEO
    kind='video' if video else 'image'
    with tempfile.TemporaryDirectory(dir=native.MEDIA) as tmp:
        base=Path(tmp)
        path=base/('original.'+ext)
        sha=hashlib.sha256()
        with path.open('xb') as out:
            while block:=file.file.read(1024*1024):
                if out.tell()+len(block)>(LIMIT if video else 64*1024**2):raise HTTPException(413,'文件过大')
                out.write(block)
                sha.update(block)
        digest=sha.hexdigest()
        try:
            visual=None;duration=None
            if video:duration=prepare_video(path,base)
            else:
                raw=mc.canonical(path.read_bytes(),upload=True)
                visual=hashlib.sha256(raw).hexdigest()
                (base/'preview.jpg').write_bytes(raw)
            with Image.open(base/'preview.jpg') as img:
                img.thumbnail((384,384))
                img.convert('RGB').save(base/'thumb.jpg',quality=82)
        except (TypeError,IndexError,ValueError,KeyError,OSError,subprocess.SubprocessError):
            raise HTTPException(422,'无法生成素材预览')
        if shared and shared.get('expected') and shared['expected']!=(visual or digest):
            raise HTTPException(409,'Source changed')
        with native.db() as c:
            # Connection-scoped lock serializes same-content submissions through commit.
            c.execute("SELECT GET_LOCK(%s,30) ok",(visual or digest,))
            if not c.fetchone()['ok']:raise HTTPException(409,'相同素材正在处理')
            c.execute("SELECT id,ext,digest,revision,doc FROM asset WHERE deleted IS NULL AND kind=%s AND "+
                      ('digest=%s' if video else 'visual=%s')+" ORDER BY id LIMIT 1",(kind,visual or digest))
            match=c.fetchone()
            if match:
                ref=match['id']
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
                native.event(c,ref,'duplicate')
                return dict(id=ref,status='duplicate')
            if not video:
                if ai('/images/admit',{'jpeg':base64.b64encode(raw).decode()}).get('decision')!='allow':
                    raise HTTPException(422,'图片预检未通过，未入库')
            doc=dict(title=name,filename=name,tags=[],shots=[],links=[],clues={},source='处理中')
            c.execute("""INSERT INTO asset(kind,ext,revision,digest,visual,doc,duration,state)
                      VALUES(%s,%s,%s,%s,%s,%s,%s,'queued')""",(kind,ext,digest,digest,visual,native.dump(doc),duration))
            ref=c.lastrowid
            job=dict(ref=ref,stored=digest,revision=digest,fields=[1,8])
            if shared:
                from writeback import live_key
                attach(c,ref,digest,shared,digest,path.stat().st_size,doc)
                job.update(shared=True,live=live_key(path),batch_item=shared['item'])
                if video:
                    tmp=base/'proxy.mp4'
                    subprocess.run(['/usr/bin/ffmpeg','-v','error','-nostdin','-threads','2','-protocol_whitelist','file','-f','mov','-i',str(path),
                '-map','0:v:0','-map','0:a:0?','-vf','scale=768:768:force_original_aspect_ratio=decrease:force_divisible_by=2',
                '-c:v','libx264','-pix_fmt','yuv420p','-preset','veryfast','-crf','25','-threads','2','-c:a','aac',
                '-movflags','+faststart',str(tmp)],stderr=subprocess.DEVNULL,check=True,timeout=1200)
                path.unlink()
            if visual:job['preview_sha']=visual
            c.execute('UPDATE asset SET pending=%s WHERE id=%s',(native.dump(job),ref))
            native.event(c,ref,'upload')
            if shared:native.event(c,ref,'import:'+str(shared['item']))
            dest=native.MEDIA/str(ref)
            dest.mkdir()
            for p in base.iterdir():os.replace(p,dest/p.name)
        return dict(id=ref,status='queued')
