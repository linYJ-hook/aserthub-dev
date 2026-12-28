from assethub_backend.storage import runtime_paths as runtime
import re
import json
import hashlib
from assethub_backend.media import filmstrip
from fastapi.responses import Response
import base64
from starlette.concurrency import run_in_threadpool
from assethub_backend.ingest import shared_original
import subprocess
from collections import defaultdict
from threading import Lock
from concurrent.futures import Future
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from assethub_backend.catalog import native
from assethub_backend.http import operations
from assethub_backend.http.operations import rank_vectors
STORE=native.MEDIA
api = FastAPI(title='AssetHub', version='1.0', docs_url=None, redoc_url=None)
api.include_router(operations.router)
from assethub_backend.media.media_contract import CLOTH, PRODUCT, FRAME, searchable_products, dictionary, normalize, describe, canonical, payload_filter

@api.middleware('http')
async def local(request: Request, call_next):
    if (not request.client or request.client.host not in ('127.0.0.1', '::1')
        or request.headers.get('host') not in ('127.0.0.1:8788','localhost:8788','127.0.0.1:8282','localhost:8282')
        or (request.headers.get('origin') and request.headers.get('origin')!='http://'+request.headers.get('host','')) or (request.headers.get('sec-fetch-site','none') not in ('none','same-origin')
        and not (request.method=='GET' and request.headers.get('sec-fetch-mode')=='navigate'
                 and request.url.path in ('/','/library','/connect','/directories','/settings','/imports'))
        and not (request.headers.get('sec-fetch-site')=='same-site'
                 and request.headers.get('sec-fetch-mode')=='navigate'
                 and request.url.path in ('/health','/openapi.json','/api/v1/tags')))):
        return JSONResponse({'detail':'Local clients only'},status_code=403)
    if request.method=='POST' and request.url.path=='/upload' and (not request.headers.get('content-length','').isdigit() or int(request.headers['content-length'])>2*1024**3+65536):return Response(status_code=413)
    response = await call_next(request)
    response.headers['X-Frame-Options']='DENY'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Cache-Control']='private, no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    return response


def catalog(ref=0,mode=''):
    try:return native.catalog(ref,mode)
    except (OSError,native.pymysql.Error,ValueError):
        raise HTTPException(503,'AssetHub catalog unavailable') from None

def live_pairs(assets):
    groups=defaultdict(lambda:defaultdict(list))
    for row in assets:
        for shot in row.get('shots',[]):
            if shot.get('live_key'):
                groups[shot['live_key']][row['type']].append(row)
                break
    for group in groups.values():
        if len(group['image'])==len(group['video'])==1:
            photo,motion=group['image'][0],group['video'][0]
            photo['live_photo']=dict(role='photo',peer=motion['id'])
            motion['live_photo']=dict(role='motion',peer=photo['id'])
    return assets


from assethub_backend.search.selection import paginate,parse_ids,original_link

class Search(BaseModel):
    mode:Literal['legacy','auto','exact','registered']='legacy'
    allow_external:bool=False
    strict:bool=False
    min_score:float|None=Field(default=None,ge=0,le=1)
    cursor:str=''
    prefer:list[str]=Field(default_factory=list,max_length=12)
    asset_id:int|None=Field(default=None,gt=0,le=2147483647)
    category_gid:str=''
    descendants:bool=False
    attributes:list[str]=Field(default_factory=list,max_length=12)
    sku:str=''
    exclude:str=Field(default="",max_length=1099)
    distinct:Literal["file","product","style"]|None=None
    model_config=ConfigDict(extra='forbid',str_max_length=200,str_strip_whitespace=True)
    type: Literal['image','video','other']|None=None
    query:str=''
    semantic:str=''
    similar:int|None=Field(default=None,gt=0)
    frame:int=Field(default=1,ge=1,le=8)
    orientation:str=''
    intent:str=''
    brand:str=''
    packaging_brand:str=''
    product_brand:str=''
    clip_brand:str=''
    live_photo:Literal['paired','photo','motion']|None=None
    live_pair:int|None=Field(default=None,gt=0)
    label_brand:str=''
    model_number:str=''
    accent:str=''
    palette:str=''
    shoe_type:str=''
    upper_height:str=''
    fastening:str=''
    toe:str=''
    outsole:str=''
    upper:str=''
    logo_at:str=''
    quantity:str=''
    usage:str=''
    shoot:str=''
    display:str=''
    background:str=''
    prop:str=''
    visibility:str=''
    human:str=''
    watermark:str=''
    lettering:str=''
    quality:str=''
    packaging:str=''
    purpose:str=''
    same_style:int|None=Field(default=None,gt=0,description='Seed asset for strict same-style lookup, excluding the seed')
    product_index:int|None=Field(default=None,ge=1,description='1-based product in reference frame order')
    related:int|None=Field(default=None,gt=0)
    scene:str=''
    shot:str=''
    action:str=''
    style:str=''
    angle:str=''
    subject:str=''
    season:str=''
    occasion:str=''
    category:str=''
    item:str=''
    color:str=''
    shade:str=''
    fit:str=''
    material:str=''
    neckline:str=''
    sleeve:str=''
    waist:str=''
    length:str=''
    pattern:str=''
    board:bool=False
    full:bool=False
    composition:str=''
    scope:Literal['any','product','outfit']='any'
    strap:str=''
    depth:str=''
    closure:str=''
    shaping:str=''
    lacing:str=''
    tails:str=''
    waistband:str=''
    detail:str=''
    cut:str=''
    print_type:str=''
    print_text:str=''
    placement:str=''
    wear:list[str]=Field(default_factory=list,max_length=4)
    offset:int=Field(default=0,ge=0)
    limit:int=Field(default=10,ge=1,le=100)


def clauses(q,tax):
    rows=[{k:getattr(q,k) for k in CLOTH if getattr(q,k)}]
    product={k:getattr(q,k) for k in PRODUCT if getattr(q,k)}
    if (q.wear and (q.scope=='product' or product)) or (product and q.scope=='outfit' and q.mode=='legacy'):
        raise HTTPException(422,'Product filters cannot be combined with outfit constraints')
    if 'label_brand' in product:product['label_brand']=normalize(tax,'单品品牌',product['label_brand'])
    if 'model_number' in product:
        from assethub_backend.taxonomy.normalize import model_number
        code=model_number(product['model_number'])
        if not code:raise HTTPException(422,'Invalid product model number')
        product['model_number']=code
    if 'print_text' in product:product['print_text']=' '.join(product['print_text'].split()).upper()
    rows[0].update(product)
    for expr in q.wear:
        row={}
        for pair in expr.split(','):
            k,_,value=pair.partition('=')
            if k not in CLOTH or k in row or not value.strip():
                raise HTTPException(422,'wear requires item=衬衫,color=白色')
            row[k]=value.strip()
        rows.append(row)
    rows=[r for r in rows if r]
    if len(rows)>4:
        raise HTTPException(422,'At most four garments')
    for r in rows:
        for k,v in r.items():
            if k in CLOTH:r[k]=normalize(tax,CLOTH[k],v)
        if any(r.get('color') in shades for shades in tax['colors'].values()):
            r['shade']=r.pop('color')
    return rows


def dress(items,rows):
    if not rows:
        return True
    return any(all(it.get(k)==v for k,v in rows[0].items())
               and dress(items[:i]+items[i+1:],rows[1:]) for i,it in enumerate(items))


def match(asset,q,tax,rows):
    if (q.type and asset['type']!=q.type) or (q.orientation and asset['orientation']!=q.orientation):
        return []
    text=' '.join([str(asset['id']),'#'+str(asset['id']),asset['title'],*asset['tags'],
                   *(v for f in asset['frames'] for item in f['outfit']+searchable_products(f.get('products',[])) for v in item.values() if isinstance(v,str))]).lower()
    if not all(w.lower() in text for w in q.query.split()):
        return []
    hits=[]
    for f in asset['frames']:
        if any(getattr(q,k) and normalize(tax,label,getattr(q,k)) not in f['fields'].get(label,[])
               for k,label in FRAME.items()):
            continue
        people=defaultdict(list)
        for item in f['outfit']:
            people[item['person']].append(item)
        products=f.get('products',[])
        matched=[p for p in products if not rows or (len(rows)==1 and dress(searchable_products([p]),rows))]
        product_hit=bool(matched) and q.scope!='outfit' and not q.wear
        person_hit=q.scope!='product' and any(dress(items,rows) for items in people.values())
        if (rows or q.scope!='any') and not (product_hit or person_hit):continue
        if product_hit and (rows or q.scope=='product'):
            f=dict(f,matched_products=matched)
        hits.append(f)
    return hits


@api.get('/health')
def health():
    with native.db() as cursor:
        cursor.execute('SELECT COUNT(*) AS n FROM asset WHERE deleted IS NULL')
        return dict(status='ok',dictionary=dictionary()['version'],assets=cursor.fetchone()['n'])


@api.get('/api/v1/tags')
def tags():
    tax=dictionary()
    values=defaultdict(set)
    with native.read_db() as cursor:
        cursor.execute("SELECT DISTINCT scope,label,val FROM asset_tag WHERE scope IN ('observed','product')")
        for row in cursor.fetchall():
            prefix='商品' if row['scope']=='product' else ''
            values[prefix+row['label']].add(row['val'])
    return dict(**tax,scopes=['any','product','outfit'],filters={**CLOTH,**FRAME,**PRODUCT},observed={k:sorted(v) for k,v in values.items()})


# Only overlap identical local reads. No completed result survives the request.
_search_lock=Lock()
_inflight={}

@api.get('/api/v1/assets')
def search(q:Annotated[Search,Query()]):
    if q.board or (q.semantic and q.mode=='legacy'):return render(q)
    key=q.model_dump_json()
    with _search_lock:
        pending=_inflight.get(key)
        leader=pending is None
        if leader:
            pending=_inflight[key]=Future()
    if not leader:
        try:return pending.result(timeout=85)
        except TimeoutError:raise HTTPException(503,'Search timed out') from None
    try:
        result=render(q)
        pending.set_result(result)
        return result
    except BaseException as exc:
        pending.set_exception(exc)
        raise
    finally:
        with _search_lock:
            del _inflight[key]

@api.post('/api/v1/search')
def discovery_search(q:Search):
    if 'mode' not in q.model_fields_set:
        q=q.model_copy(update={'mode':'auto'})
    if q.mode=='legacy':raise HTTPException(422,'Use auto, exact or registered')
    return search(q)

MAX_IMAGE=16*1024*1024

def normalize_reference(raw):
    try:
        return base64.b64encode(canonical(raw)).decode('ascii')
    except TypeError as exc:
        raise HTTPException(415,str(exc)) from None
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None

@api.post('/api/v1/search/image',openapi_extra={'requestBody':{'required':True,'content':{
    t:{'schema':{'type':'string','format':'binary'}} for t in ('image/jpeg','image/png','image/webp','application/octet-stream')}}})
async def by_image(request:Request,q:Annotated[Search,Query()]):
    """Raw reference bytes up to 16 MiB. Only a stripped preview goes to Bailian on cache miss."""
    if q.same_style or q.product_index:raise HTTPException(422,'Style lookup accepts exact filters only')
    if q.similar or q.semantic or 'frame' in request.query_params:
        raise HTTPException(422,'Use one reference: image, similar or semantic')
    if request.headers.get('content-type','').split(';')[0].lower() not in ('image/jpeg','image/png','image/webp','application/octet-stream'):
        raise HTTPException(415,'Send raw image bytes')
    data=bytearray()
    async for chunk in request.stream():
        if len(data)+len(chunk)>MAX_IMAGE:raise HTTPException(413,'Maximum 16 MiB')
        data.extend(chunk)
    image=await run_in_threadpool(normalize_reference,bytes(data))
    return await run_in_threadpool(render,q,image)

# Style lookup is a read-only join over currently visible catalog records.
# No durable groups, similarity threshold, external IDs, or embedding calls.
from assethub_backend.search.grouping import DESIGN,STYLE_FIELDS,STYLE_OPTIONAL,STYLE_SOURCES,style_fields,same_design,related,visual_fields,strict_match,flat_lay,vector_scores,single_image

def style_search(q,tax,rows):
    if q.scope=='outfit' or q.wear or q.related:
        raise HTTPException(422,'same_style requires standalone products and cannot combine with related or wear')
    found=catalog(q.same_style)
    if not found:raise HTTPException(404,'Reference not available')
    raw=found[0]
    originals={}
    relation=dict(reference=q.same_style,mode='same_style',status='ok')
    def page(items,status='ok'):
        return paginate(q,items,originals,catalog,relation=dict(relation,status=status))
    products=[p for f in describe(raw,tax)['frames'] for p in f['products']]
    if not products:return page([],'no_products')
    if q.live_photo or q.live_pair:
        raise HTTPException(422,'Live pairs support exact search only')
    if q.product_index and q.product_index>len(products):
        raise HTTPException(422,'product_index exceeds reference product count')
    if len(products)>1 and q.product_index is None:
        # A collage can contain several colorways or entirely different items.
        relation['choices']=[dict(index=i,product=p) for i,p in enumerate(products,1)]
        return page([],'select_product')
    index=q.product_index or 1
    seed=products[index-1]
    relation.update(product_index=index,reference_product=seed)
    relation['rule']='structure' if seed.get('print_type')=='无印花' else 'print'
    fields=style_fields(seed)
    if not fields and flat_lay(raw):
        fields=visual_fields(seed)
        relation['rule']='silhouette'
    vector_only=not fields
    if vector_only and not (single_image(raw) and raw.get('revision') and seed.get('item') and seed.get('category')):
        return page([],'insufficient_tags')
    relation['required_match']=fields
    keys={k for k,v in (raw.get('clues') or {}).items() if v in STYLE_SOURCES}
    if not keys:return page([],'no_source_evidence')
    exact=q.model_copy(update={'scope':'product'})
    items=[]
    pool=catalog(mode=('filtered',exact,rows,keys)) if raw.get('revision') and native.trial() else catalog()
    candidates=[a for a in pool if a['id']!=q.same_style and keys.intersection(a.get('clues') or {})]
    scores=vector_scores(raw,candidates)
    if vector_only and not scores:return page([],'insufficient_tags')
    if scores:
        relation['rule']='visual_and_structure'
        relation['required_match']={k:seed.get(k) for k in ('category','item')}
    for candidate in candidates:
        shared=keys.intersection(candidate.get('clues') or {})
        if not shared or candidate['id']==q.same_style:continue
        asset=describe(candidate,tax)
        hits=[]
        for frame in match(asset,exact,tax,rows):
            matches=[p for p in frame['matched_products'] if strict_match(raw,seed,candidate,p,scores.get(candidate['id']))]
            if matches:hits.append(dict(frame,matched_products=matches))
        if hits:
            originals[candidate['id']]=candidate
            reasons=sorted({candidate['clues'][k] for k in shared})
            items.append(dict(asset,frames=hits,relation_evidence=reasons))
    items.sort(key=lambda a:(sum(len(f['products']) for f in a['frames'])>1,a['id']))
    return page(items,'ok' if items else 'no_match')


def search_assets(q,image=None):
    tax=dictionary()
    rows=clauses(q,tax)
    if (q.live_pair or q.live_photo) and q.mode in ('auto','exact') and not (
            image or q.semantic or q.similar or q.related or q.same_style):
        q=q.model_copy(update={'mode':'legacy'})
    if q.mode!='legacy':
        from assethub_backend.search.discovery import discover
        return discover(q,image,tax,rows,catalog,rank_vectors)
    if q.asset_id or q.category_gid or q.descendants or q.attributes or q.sku or q.cursor or q.prefer:
        raise HTTPException(422,'Use auto or exact mode with discovery filters')
    if (q.semantic and q.similar) or (q.frame!=1 and not q.similar):
        raise HTTPException(422,'Choose semantic text or a similar asset with optional frame')
    ranked=bool(image or q.semantic or q.similar)
    if q.product_index and not q.same_style:
        raise HTTPException(422,'product_index requires same_style')
    if q.same_style:
        if ranked:raise HTTPException(422,'Style lookup accepts exact filters only')
        return style_search(q,tax,rows)
    if q.related and ranked:
        raise HTTPException(422,'Related files support exact filters only')
    if ranked:
        return ranked_search(q,image,tax,rows)
    items=[]
    originals={}
    keys=set()
    if q.related:
        seed=catalog(q.related)
        if not seed:raise HTTPException(404,'Reference not available')
        keys=set(seed[0].get('clues',{}))
    indexed = not (q.related or q.live_pair or q.live_photo or q.exclude or q.distinct)
    if indexed:
        candidates=catalog(mode=(q,rows))
    elif native.trial() and not (q.related or q.live_pair or q.live_photo) and q.distinct in (None,'file'):
        excluded=parse_ids(q.exclude) if q.exclude else []
        candidates=catalog(mode=(q,rows,excluded))
    elif (not q.live_pair and not q.live_photo and native.trial()
          and (not q.related or (keys and seed[0].get('revision')))):
        candidates=catalog(mode=('filtered',q,rows,keys))
    else:
        candidates=catalog() if not q.related or keys else []
    page = candidates if isinstance(candidates,dict) else None
    # Exact grouped queries need raw evidence, but only the returned page
    # needs full descriptions and matched frames.
    compact_groups=not page and q.distinct in ('style','product') and not q.related
    for raw in page['items'] if page else live_pairs(candidates):
        pair=raw.get('live_photo',{})
        if q.live_photo and (not pair or q.live_photo not in ('paired',pair['role'])):continue
        if q.live_pair and q.live_pair!=pair.get('peer'):continue
        shared=keys.intersection(raw.get('clues',{}))
        if q.related and (raw['id']==q.related or not shared):continue
        a=describe(raw,tax)
        if shared:a['relation_evidence']=sorted({raw['clues'][k] for k in shared})
        hits=match(a,q,tax,rows)
        if hits:
            originals[raw['id']]=raw
            items.append({'id':raw['id']} if compact_groups else dict(a,frames=hits))
    if page:
        extra=dict(filtered=page.get('filtered',0),distinct='file') if q.exclude or q.distinct else {}
        return dict(total=page['total'],limit=q.limit,offset=q.offset,items=items,**extra)
    result=paginate(q,items,originals,catalog)
    if compact_groups:
        for item in result['items']:
            asset=describe(originals[item['id']],tax)
            item.update(dict(asset,frames=match(asset,q,tax,rows)))
    return result


def ranked_search(q,image,tax,rows):
    request=dict(filter=payload_filter(q,rows,tax),semantic=q.semantic,similar=q.similar,frame=q.frame)
    if not q.allow_external:request['cache_only']=True
    if image:request['image']=image
    if q.similar:
        ref=catalog(q.similar)
        if not ref:raise HTTPException(404,'Reference not available')
        request['revision']=ref[0]['revision']
    result={}
    matched=set()
    bounded=not (q.distinct or q.exclude)
    originals={}
    start=0
    cache=None
    # One filtered nearest-neighbour call per page. Read only returned IDs from the catalog.
    while True:
        try:response=rank_vectors(dict(request,offset=start,limit=100))
        except PermissionError:raise HTTPException(409,'Embedding not cached. Explicit consent required.') from None
        if not start:cache=response.get('cache_hit')
        points=response['points']
        more=response.get('has_more',len(points)==100)
        if not points:
            if not more:break
            start+=100
            continue
        candidates={p['id'] for p in points}
        visible={a['id']:a for a in catalog(':'.join(map(str,sorted(candidates))),'batch')}
        for p in points:
            raw=visible.get(p['id'])
            if not raw or raw['id']==q.similar or raw['revision']!=p['revision']:continue
            a=describe(raw,tax)
            # Recheck permissions, stale metadata, keyword matches and distinct garments.
            f=next((f for f in match(a,q,tax,rows) if f['n']==p['frame']),None)
            if f is None:continue
            if bounded:
                matched.add(raw['id'])
            else:
                originals[raw['id']]=raw
            item=result.setdefault(a['id'],dict(a,frames=[],score=p['score']))
            if not any(x['n']==f['n'] for x in item['frames']):
                item['frames'].append(dict(f,score=p['score']))
        # Results arrive in descending score order. Keep only the best
        # offset + limit documents, but count unique matching IDs exactly.
        if bounded and len(result)>q.offset+q.limit:
            top=sorted(result,key=lambda i:(-result[i]['score'],i))[:q.offset+q.limit]
            result={i:result[i] for i in top}
        # A contact sheet never exposes a total or a second page. Only
        # stop at a strict score boundary, so ties keep their usual ordering.
        if (native.trial() and q.board and q.type=='image' and not (q.distinct or q.exclude)
            and len(result)>=q.offset+q.limit and points[-1]['score']<
            sorted((a['score'] for a in result.values()),reverse=True)[q.offset+q.limit-1]):
            break
        if not more:break
        start+=100
    items=sorted(result.values(),key=lambda a:(-a['score'],a['id']))
    extra={'cache_hit':cache} if image else {}
    page=paginate(q,items,originals,catalog,
        ranking='external_image' if image else 'image' if q.similar else 'semantic',unindexed=None,**extra)
    if bounded:page['total']=len(matched)
    return page


@api.get('/api/v1/assets/{ref}/logs')
def ingest_history(ref:int):
    if ref<=0 or not catalog(ref):raise HTTPException(404,'Asset not available')
    return operations.job_events(ref)

@api.get('/api/v1/assets/{ref}/vector')
def vector_status(ref:int):
    if ref<=0 or not catalog(ref):raise HTTPException(404,'Asset not available')
    job=operations.job_status(ref)
    return dict(id=ref,analysis=job.get('status'),vector=job.get('vector',{'status':'not_indexed'}))


# Resolve metadata only. SMB credentials and the actual read stay on the client.

SHARE=r'\\fileserver\assets\素材'
MEDIA_EXT={'jpg','jpeg','png','gif','webp','bmp','heic','heif','tif','tiff','avif',
           'mp4','mov','m4v','mkv','avi','webm','wmv','flv','mpg','mpeg'}

def shared_paths(ids,source=None):
    if not 1<=len(ids)<=100 or any(not 0<i<=2147483647 for i in ids):
        raise HTTPException(422,'Expected 1 to 100 positive asset IDs')
    if source is not None and (len(ids)!=1 or not 0<source<=9223372036854775807):
        raise HTTPException(422,'Select one asset and a positive shared source ID')
    lookup={a['id']:a for a in catalog(':'.join(map(str,dict.fromkeys(ids))),'paths')}
    items=[]
    for ref in ids:
        a=lookup.get(ref)
        item=dict(id=ref,status='unavailable',path=None)
        items.append(item)
        if not a:continue
        item['status']='no_shared_source'
        for row in a['bindings']:
            if source is not None and row['source_id']!=source:continue
            parts=row['relative_path'].split('/')
            if any(not p or p.endswith(('.', ' ')) or any(ord(c)<32 or c in '\\:*?"<>|' for c in p)
                   or p.split('.')[0].upper() in ('CON','PRN','NUL','AUX',*[f'{d}{i}' for d in ('COM','LPT') for i in range(10)])
                   for p in parts):continue
            ext=Path(parts[-1]).suffix.lower().lstrip('.')
            if ext not in MEDIA_EXT:continue
            root=(row.get('unc_root') or a.get('unc_root',SHARE)).rstrip(chr(92))
            item.update(status='ok',root=root,path=root+chr(92)+chr(92).join(parts),filename=parts[-1],
                        type=a['type'],source_id=row['source_id'],bytes=row['file_size'],sha256=row['sha256'])
            break
    return items

@api.get('/api/v1/collect')
def collect(ids:str):
    refs=parse_ids(ids)
    paths=shared_paths(refs)
    tax=dictionary()
    visible={r['id']:describe(r,tax) for r in catalog(':'.join(map(str,refs)),'batch')}
    for item in paths:
        a=visible.get(item['id'])
        if not a:
            ref=item['id']
            item.clear()
            item.update(id=ref,status='unavailable',path=None)
            continue
        item.update(type=a['type'],frames=a['frames'],tags=a['tags'])
        if item['status']=='ok':item['link']=original_link(item)
    return dict(items=paths)

@api.get('/api/v1/assets/paths')
def paths(ids:str,source:int|None=None):
    if not re.fullmatch(r'[1-9][0-9]{0,9}(?:,[1-9][0-9]{0,9}){0,99}',ids):
        raise HTTPException(422,'Expected comma-separated asset IDs')
    return dict(items=shared_paths([int(i) for i in ids.split(',')],source))

@api.get('/api/v1/assets/{ref}/path')
def path(ref:int,source:int|None=None):
    item=shared_paths([ref],source)[0]
    if item['status']!='ok':raise HTTPException(404,item['status'])
    return item

@api.get('/api/v1/assets/{ref}')
def get(ref:int):
    rows=catalog(ref) if ref>0 else []
    if not rows:
        raise HTTPException(404,'Asset not available')
    if any(f.get('live_key') for f in rows[0]['shots']):
        rows=[a for a in live_pairs(catalog()) if a['id']==ref]
        if not rows:raise HTTPException(404,'Asset not available')
    return describe(rows[0],dictionary())


@api.get('/api/v1/assets/{ref}/sources')
def sources(ref:int):
    data=catalog(ref,'sources') if ref>0 else None
    if not data:raise HTTPException(404,'Asset not available')
    return data

def compact(a):
    item={k:a[k] for k in ('id','type','preview_url','score','relation_evidence','group','sources','ranks','missing') if k in a}
    keys=('n','seconds','preview_url','score')
    if 'group' in a:keys+=('matched_products','matched_person','matched_wearables','matched_observations')
    item['frames']=[dict({k:f[k] for k in keys if k in f},
                         composition=f['fields'].get('商品构成',['未确认'])[0]) for f in a['frames']]
    return item

def jpeg(ref,mode,fn,*args):
    try:raw=fn(*args)
    except FileNotFoundError:raise HTTPException(404,'Preview unavailable')
    except (ValueError,subprocess.CalledProcessError):raise HTTPException(422,'Frame unavailable at this time')
    except subprocess.TimeoutExpired:raise HTTPException(504,'Preview timeout')
    name=f'asset-{ref}-{mode}-{hashlib.sha256(raw).hexdigest()[:12]}.jpg'
    return Response(raw,media_type='image/jpeg',headers={'Content-Disposition':f'attachment; filename="{name}"'})

def render(q,image=None):
    if q.board and q.full:raise HTTPException(422,'Choose board or full')
    if q.board:q=q.model_copy(update={'limit':min(8,q.limit)})
    result=search_assets(q,image)
    if q.board and result['items']:
        matches={a['id']:{f['n'] for f in a['frames']} for a in result['items']}
        assets={a['id']:a for a in catalog(':'.join(map(str,matches)),'boards')}
        return jpeg(0,'board',filmstrip.board,[assets[i] for i in matches if i in assets],matches)
    if not q.full:
        for group_name in ('items','suspected','references'):
            if group_name in result:result[group_name]=[compact(a) for a in result[group_name]]
    return result

@api.get('/api/v1/assets/{ref}/group')
def group(ref:int):
    seed=catalog(ref) if ref>0 else []
    if not seed:raise HTTPException(404,'Asset not available')
    return related(seed[0],catalog,compact)

@api.get('/api/v1/assets/{ref}/preview')
def preview(ref:int,frame:int|None=None,at:float|None=None,cover:bool=False,source:int|None=None):
    if source is not None or sum([frame is not None,at is not None,cover])>1:
        raise HTTPException(422,'Choose frame, at or cover')
    if cover:return file(ref,'preview')
    rows=catalog(ref,'index') if ref>0 else []
    if not rows:raise HTTPException(404,'Asset not available')
    a=rows[0]
    if a['type']!='video':
        if frame is not None or at is not None:raise HTTPException(422,'Video required')
        return file(ref,'preview')
    if at is not None:return jpeg(ref,'preview',filmstrip.grab,a,at)
    if frame is not None:
        for f in filmstrip.sampled(a):
            if f['n']==frame:
                try:path=filmstrip.point(a,f)
                except FileNotFoundError:raise HTTPException(404,'Preview unavailable')
                if path.is_file():return jpeg(ref,'preview',path.read_bytes)
                return jpeg(ref,'preview',filmstrip.grab,a,f['seconds'],384)
        raise HTTPException(404,'Frame unavailable')
    return jpeg(ref,'preview',filmstrip.board,[a])

@api.get('/api/v1/assets/{ref}/{mode}')
def file(ref:int,mode:Literal['preview','download'],source:int|None=None):
    if source is not None and (source<0 or source>9223372036854775807 or mode!='download'):
        raise HTTPException(422,'Invalid original source')
    meta=catalog(ref,mode if source is None else f'download:{source}') if ref>0 else None
    if not meta:
        raise HTTPException(404,'File not available')
    if mode=='download' and 'binding' in meta:
        try:
            return shared_original.original(ref,meta)
        except HTTPException as exc:
            if source is not None or exc.status_code!=503:raise
            local=catalog(ref,'download:0')
            if not local:raise
            try:
                shared_original.read_verified(STORE,Path(local['path']).relative_to(STORE).as_posix(),meta['binding'])
            except (OSError,ValueError):
                raise exc from None
            meta=local
    path=Path(meta['path']).resolve()
    if not path.is_relative_to(STORE) or not path.is_file():
        raise HTTPException(404,'File not available')
    return FileResponse(path,filename=f"asset-{ref}-{mode}.{meta['ext']}",media_type='image/jpeg' if mode=='preview' else 'application/octet-stream')


@api.get('/',include_in_schema=False)
def home():
    return RedirectResponse('/library', status_code=302)

from assethub_backend.http.workspace import register
register(api,ingest_history)
