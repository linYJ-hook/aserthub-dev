from pathlib import Path
import json,io,zipfile,re,hmac,hashlib,time
from fastapi import Request,HTTPException,UploadFile,Depends
from fastapi.responses import FileResponse,HTMLResponse,Response,RedirectResponse
from starlette.concurrency import run_in_threadpool
import native,ingress,media_contract
BASE=Path(__file__).parent
STATIC=BASE/'web'
CLI=BASE.parent/'studioLab-cli'
SKILL=BASE.parent/'studioLab-skill'
KEY=Path('/var/lib/assethub-native/owner')
def signature(stamp):
    return hmac.new(KEY.read_bytes(),stamp.encode(),hashlib.sha256).hexdigest()
def owner(r):
    stamp,_,sig=r.cookies.get('ah_owner','').partition('.')
    return bool(re.fullmatch('[0-9]{10}',stamp) and time.time()<int(stamp) and hmac.compare_digest(signature(stamp),sig))
def manage(request:Request):
    if request.headers.get('origin')!='http://'+request.headers.get('host','') or not owner(request):
        raise HTTPException(403,'请从本机 AssetHub 管理入口打开')
def validate(rows,a):
    tax=media_contract.dictionary()
    tags=set(a['tags'])
    if not isinstance(rows,list) or len(rows)>192:raise HTTPException(422)
    for row in rows:
        if not isinstance(row,list) or len(row) not in (4,5):raise HTTPException(422)
        kind,color,person,frame=row[:4]
        if not isinstance(kind,str) or not isinstance(color,str) or kind not in tags or (color and color not in tags) or kind==color or any(type(n)!=int or n<1 or n>999 for n in (person,frame)):raise HTTPException(422)
        if frame not in {s['n'] for s in a['shots']}|({1} if not a['shots'] else set()):raise HTTPException(422)
        group=next((g for g,names in tax['categories'].items() if media_contract.normalize(tax,'单品',kind) in names),None)
        tone=media_contract.normalize(tax,'颜色',color)
        if not group or tone and tone not in tax['colors'] and not any(tone in v for v in tax['colors'].values()):raise HTTPException(422)
        if len(row)==5:
            if not isinstance(row[4],dict):raise HTTPException(422)
            for k,v in row[4].items():
                values=tax['colors'].get(tone,[]) if k=='细分色' else tax['attributes'].get(k,[])
                if v not in values or (k in tax['applies'] and group not in tax['applies'][k]):raise HTTPException(422)

def mutate(action,form):
    with native.db() as c:
        if action=='relations':
            ref=int(form['id'])
            c.execute("SELECT doc FROM asset WHERE id=%s AND deleted IS NULL AND state='ready' FOR UPDATE",(ref,))
            found=c.fetchone()
            if not found:raise HTTPException(409)
            doc=json.loads(found['doc'])
            rows=json.loads(form['rows'])
            validate(rows,doc)
            doc.update(links=rows,source='人工校对')
            c.execute('UPDATE asset SET doc=%s WHERE id=%s',(native.dump(doc),ref))
            native.event(c,ref,'relations')
            return dict(rows=rows)
        if action not in ('confirm-trash','restore') or form.get('confirmation')!=('trash' if action=='confirm-trash' else 'restore'):raise HTTPException(400)
        ids=json.loads(form['trash_ids'])
        if not isinstance(ids,list) or not 1<=len(ids)<=100 or not all(type(i)==int and i>0 for i in ids):raise HTTPException(422)
        changed=[]
        for ref in sorted(set(ids)):
            if action=='restore':c.execute('UPDATE asset SET deleted=NULL WHERE id=%s AND deleted IS NOT NULL',(ref,))
            else:c.execute("UPDATE asset SET deleted=NOW(6) WHERE id=%s AND deleted IS NULL AND state NOT IN ('queued','processing')",(ref,))
            if c.rowcount:
                native.event(c,ref,action)
                changed.append(ref)
        return dict(deleted=changed,synced=False)

def package(name,setup,limit,output):
    choices={'cli':'CLI','skill':'Codex','workbuddy':'WorkBuddy'}
    if name not in choices or not 1<=limit<=100 or output not in ('.','downloads','assets'):raise HTTPException(400)
    if setup:
        full='AssetHub-'+choices[name]+'-Setup'
        suffix='-'+str(limit)+'-'+('current' if output=='.' else output) if name=='cli' else ''
        return FileResponse(CLI/'windows'/(full+'.exe'),filename=full+suffix+'.exe')
    root={'cli':CLI,'skill':SKILL,'workbuddy':SKILL/'workbuddy'}[name]
    files={'cli':['assethub.py','assethub.cmd','README.md','install.ps1'],'skill':['assethub/SKILL.md','install-skill.ps1'],'workbuddy':['assethub/SKILL.md']}[name]
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w',zipfile.ZIP_DEFLATED) as z:
        for f in files:z.write(root/f,f)
        if name=='cli':z.writestr('assethub.settings.json',native.dump(dict(limit=limit,output=output)))
    return Response(buf.getvalue(),media_type='application/zip',headers={'Content-Disposition':f'attachment; filename="AssetHub-{name}.zip"'})

def register(api,ai,history):
    @api.post('/owner')
    async def login(request:Request):
        if request.headers.get('origin')!='http://'+request.headers['host'] or not hmac.compare_digest(request.headers.get('x-owner','').encode(),KEY.read_bytes().strip()):raise HTTPException(403)
        stamp=str(int(time.time()+43200))
        result=Response(status_code=204)
        result.set_cookie('ah_owner',stamp+'.'+signature(stamp),httponly=True,samesite='strict',max_age=43200)
        return result
    @api.get('/connect')
    def connect(request:Request,package_name:str='',limit:int=10,output:str='.'):
        q=request.query_params
        if 'check' in q:return dict(ok=True,dictionary=media_contract.dictionary()['version'])
        if 'package' in q:return package(q['package'],'setup' in q,limit,output)
        return FileResponse(STATIC/'connect.html')
    @api.get('/ui/{file}')
    def ui(file:str):
        if file not in ('library.js','library.css','connect.js','connect.css','tools.js'):raise HTTPException(404)
        return FileResponse(STATIC/file)
    @api.get('/imports')
    def imports(request:Request):
        if not owner(request):raise HTTPException(403,'请使用本机管理入口')
        return FileResponse(STATIC/'imports.html')
    @api.post('/imports',dependencies=[Depends(manage)])
    def batch(payload:dict):
        return ai('/batches',payload)
    @api.get('/library')
    def library(request:Request):
        page=(STATIC/'library.html').read_text()
        return HTMLResponse(page.replace('@@OWNER@@','1' if owner(request) else '0').replace('@@DICT@@',native.dump(media_contract.dictionary()).replace('<',r'\u003c')))
    @api.get('/catalog')
    def browse(request:Request,offset:int=0,events:int=0,image:int=0,clip:int=0,edge:int=384,frame:int|None=None):
        if events:
            if not owner(request):raise HTTPException(403)
            return history(events)
        if image or clip:
            ref=image or clip
            if ref<1:raise HTTPException(404)
            rows=native.catalog(ref,'index')
            if not rows:raise HTTPException(404)
            if frame is not None:return RedirectResponse(f'/api/v1/assets/{ref}/preview?frame={frame}')
            path=native.files(rows[0])['video' if clip else 'thumb' if edge==384 else 'preview']
            if not path.is_file():raise HTTPException(404)
            return FileResponse(path)
        if offset<0:raise HTTPException(400)
        edit=owner(request)
        with native.db() as c:
            c.execute('SELECT id FROM asset WHERE deleted IS NULL ORDER BY id DESC LIMIT 101 OFFSET %s',(offset,))
            ids=[str(r['id']) for r in c.fetchall()]
        data=native.catalog(':'.join(ids[:100]),'web') if ids else []
        for a in data:
            i=a['id']
            ready=a['state']=='ready'
            a.update(thumb=f'/catalog?image={i}&edge=384',detail=f'/catalog?image={i}&edge=768',
                ext=a['ext'].upper(),edit=edit,deletable=edit and a['state'] not in ('queued','processing'),
                clip=f'/catalog?clip={i}' if a['type']=='video' and native.files(dict(id=i,ext='mov'))['video'].is_file() else '')
            if not ready:a['source']={'processing':'处理中','queued':'待处理','failed':'处理失败'}.get(a['state'],'未完成')
        return dict(items=data,next=offset+100 if len(ids)>100 else None)
    @api.post('/catalog',dependencies=[Depends(manage)])
    async def edit_catalog(request:Request):
        async with request.form(max_fields=10,max_files=0) as form:
            try:return await run_in_threadpool(mutate,request.headers.get('x-assethub'),form)
            except (KeyError,ValueError,TypeError):raise HTTPException(422)
    @api.get('/trash')
    def trash(request:Request):
        if not owner(request):raise HTTPException(403)
        with native.db() as c:
            c.execute('SELECT id,doc FROM asset WHERE deleted IS NOT NULL ORDER BY deleted DESC LIMIT 100')
            return [dict(id=r['id'],title=json.loads(r['doc'])['title']) for r in c.fetchall()]
    @api.post('/upload',dependencies=[Depends(manage)])
    def upload(file:UploadFile):
        return ingress.upload(file,ai)
    @api.post('/retry/{ref}',dependencies=[Depends(manage)])
    def retry(ref:int):
        if ref<1 or not native.catalog(ref):raise HTTPException(404)
        return ai(f'/jobs/{ref}/retry',{'retry':True})
