"""Shared preview and frame metadata contract for AssetHub API and indexer."""
from assethub_backend.storage import runtime_paths as runtime
from collections import defaultdict
from pathlib import Path
import subprocess,json,hashlib,tempfile,os
from contextlib import closing
DICT=Path(__file__).with_name('wardrobe.json')
CLOTH = dict(category='品类', item='单品', color='颜色', shade='细分色', fit='版型',
             material='材质', neckline='领型', sleeve='袖长', waist='腰型', length='裤长', pattern='图案')
PRODUCT=dict(label_brand='单品品牌',accent='辅色',palette='配色',shoe_type='鞋款',upper_height='鞋帮高度',fastening='闭合方式',toe='鞋头',outsole='鞋底颜色',upper='鞋面主色',logo_at='标识位置',quantity='展示数量',usage='适用场景',strap='肩带',depth='领深',closure='开合',shaping='腰部设计',lacing='交叉绑带',tails='下摆垂带',waistband='裤腰设计',cut='款式',print_type='印花类型',print_text='印花文字',placement='印花位置')
FRAME = dict(composition='商品构成',shoot='拍摄类型',display='展示方式',background='背景类型',prop='辅助道具',visibility='商品完整度',human='人物出现',watermark='水印',lettering='可见文字',quality='标签校验',packaging='包装状态',intent='镜头用途',brand='品牌',packaging_brand='包装品牌',product_brand='商品品牌',clip_brand='全片品牌',detail='细节部位',purpose='素材用途',scene='场景', shot='景别', action='动作', style='风格', angle='拍摄角度',
             season='季节', subject='画面主体', occasion='适用场合')



def dictionary():
    return json.loads(DICT.read_text(encoding='utf8'))


PACKAGING=('闭合','已打开','拆封中','已装箱','无包装')
BRANDS={'ALOYOGA':'ALO','TNF':'THENORTHFACE','北面':'THENORTHFACE','冠军':'CHAMPION','斯图西':'STUSSY',
        'ABATHINGAPE':'BAPE','BAPESTA':'BAPE','LOUISVUITTON':'路易威登','LV':'路易威登','CONVERSE':'匡威','NIKE':'耐克','ADIDAS':'阿迪达斯'}
def normalize(tax,key,v):
    if key in ('单品品牌','品牌','包装品牌','商品品牌','全片品牌'):
        value=''.join(v.split()).upper()
        return BRANDS.get(value,value)
    return tax['aliases'].get(key,{}).get(v,v)


def describe(asset,tax):
    asset=dict(asset)
    asset.pop('revision',None)
    asset.pop('clues',None)
    frames={}
    def frame(n):
        return frames.setdefault(n,dict(n=n,seconds=None,fields={},outfit=[],products=[]))
    for shot in asset.pop('shots'):
        f=frame(shot['n'])
        f['products']=shot.get('products') or []
        f['seconds']=shot.get('seconds')
        f['fields']={k:[normalize(tax,k,v) for v in vs] for k,vs in (shot['fields'] or {}).items()}
        labels=f['fields']
        names=list(dict.fromkeys(labels.get('包装品牌',[])+labels.get('商品品牌',[])))
        if names:labels['品牌']=names
        if asset.get('type')=='video' and names and '全片品牌' not in labels:labels['全片品牌']=names
    for kind,color,person,n,*extra in asset.pop('links'):
        kind=normalize(tax,'单品',kind)
        color=normalize(tax,'颜色',color)
        attrs=dict(extra[0]) if extra else {}
        for base,shades in tax['colors'].items():
            if color in shades:
                attrs['细分色'],color=color,base
                break
        attrs.update(单品=kind,颜色=color,品类=next((k for k,vs in tax['categories'].items() if kind in vs),''))
        frame(n)['outfit'].append(dict(person=person,**{k:attrs[v] for k,v in CLOTH.items() if attrs.get(v)}))
    if not frames:
        frame(1)
    for f in frames.values():f['fields'].setdefault('商品构成',['未确认'])
    asset['frames']=[frames[n] for n in sorted(frames)]
    asset['orientation']=next((k for k in ('横屏','竖屏','方形') if k in asset['tags']),None)
    url='/api/v1/assets/'+str(asset['id'])
    if asset.get('type')=='video':
        for f in asset['frames']:
            if f.get('seconds') is not None:f['preview_url']=url+'/preview?frame='+str(f['n'])
    asset.update(preview_url=url+'/preview',download_url=url+'/download')
    return asset



# Only known, locally normalized JPEGs may skip encoding. Never look up original files.
REGISTRY=runtime.AI / 'preview-fingerprints.db'

def registered(raw):
    from assethub_backend.storage import task_store
    if (not REGISTRY.exists() and not task_store.enabled(REGISTRY)) or len(raw)>2_000_000 or not raw.startswith(b'\xff\xd8\xff'):
        return False
    try:
        with closing(task_store.connect(REGISTRY)) as db:
            return bool(db.execute('SELECT 1 FROM canonical WHERE digest=?',(hashlib.sha256(raw).digest(),)).fetchone())
    except task_store.ERRORS:return False

def prepare(original,destination,expected):
    if original==destination or original.stat().st_size>16*1024*1024:return False
    content=original.read_bytes()
    if hashlib.sha256(content).hexdigest()!=expected:raise ValueError('changed source')
    try:raw=canonical(content)
    except (ValueError,TypeError):return False
    return install_preview(raw,destination)

def install_preview(raw,destination):
    from assethub_backend.storage import task_store
    with closing(task_store.connect(REGISTRY)) as db,db:
        if not getattr(db,'mysql',False):db.execute('CREATE TABLE IF NOT EXISTS canonical(digest BLOB PRIMARY KEY) WITHOUT ROWID')
        db.execute('INSERT OR IGNORE INTO canonical VALUES (?)',(hashlib.sha256(raw).digest(),))
    with tempfile.NamedTemporaryFile(dir=destination.parent,delete=False) as f:
        f.write(raw)
    try:
        os.chmod(f.name,destination.stat().st_mode & 0o777)
        os.replace(f.name,destination)
    finally:Path(f.name).unlink(missing_ok=True)
    return True

def canonical(raw,upload=False):
    if registered(raw):return raw
    if raw.startswith(b'\xff\xd8\xff'):fmt='jpeg'
    elif raw.startswith(b'\x89PNG\r\n\x1a\n'):fmt='png'
    elif raw[:4]==b'RIFF' and raw[8:12]==b'WEBP':fmt='webp'
    elif upload and raw[:4] in (b'II*\x00',b'MM\x00*'):fmt='tiff'
    elif upload and raw[:4]==b'GIF8':fmt='gif'
    elif upload and raw[:2]==b'BM':fmt='bmp'
    elif upload and raw[4:8]==b'ftyp' and raw[8:12] in (b'heic',b'mif1',b'avif',b'heix'):fmt='heic'
    else:raise TypeError('Expected JPEG, PNG or WebP')
    try:
        cmd=[runtime.CONVERT,'-limit','thread','2','-limit','memory','256MiB',
            '-limit','map','0','-limit','disk','0','-limit','width','12000','-limit','height','12000',
            fmt+':-[0]','-auto-orient','-thumbnail','768x768>','-background','white','-alpha','remove',
            '-strip','-quality','82','jpg:-']
        def render(args):
            return subprocess.run(args,input=raw,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=12,check=True)
        try:
            proc=render(cmd)
        except subprocess.CalledProcessError as err:
            # Preserve existing hashes. Only retry JPEG pixel-cache exhaustion.
            if fmt!='jpeg' or b'cache resources exhausted' not in err.stderr:
                raise
            pos=cmd.index('jpeg:-[0]')
            proc=render(cmd[:pos]+['-define','jpeg:size=1536x1536']+cmd[pos:])
    except subprocess.SubprocessError:
        raise ValueError('Unreadable or oversized image') from None
    if not proc.stdout.startswith(b'\xff\xd8') or len(proc.stdout)>2_000_000:
        raise ValueError('Invalid preview')
    return proc.stdout


def frame_payloads(raw):
    tax=dictionary()
    asset=describe(dict(title='',tags=[],links=[],shots=[]) | raw,tax)
    frames={}
    for f in asset['frames']:
        people=defaultdict(list)
        for garment in f['outfit']:
            people[garment['person']].append(garment)
        fields={k:f['fields'].get(label,[]) for k,label in FRAME.items()}
        frames[f['n']]=dict(**fields,orientation=asset['orientation'],tags=asset['tags'],
            has_products=bool(f['products']),has_outfit=bool(f['outfit']),products=f['products'],garments=f['outfit'],people=[dict(person=k,garments=v) for k,v in people.items()])
    return frames

def metadata_digest(frames):
    return hashlib.sha256(json.dumps(frames,sort_keys=True).encode()).hexdigest()

def match_term(key,value):
    return {'key':key,'match':{'value':value}}

def nested(key,clauses):
    return {'nested':{'key':key,'filter':{'must':clauses}}}

def payload_filter(q,rows,tax):
    must=[match_term(k,getattr(q,k)) for k in ['type','orientation'] if getattr(q,k)]
    must.extend(match_term(k,normalize(tax,label,getattr(q,k))) for k,label in FRAME.items() if getattr(q,k))
    scope=getattr(q,'scope','any')
    if not rows and scope!='any':
        must.append(match_term('has_products' if scope=='product' else 'has_outfit',True))
    if rows:
        clothes=[nested('garments',[match_term(k,v) for k,v in r.items()]) for r in rows]
        if len(rows)>1 or scope=='outfit' or getattr(q,'wear',[]):
            must.append(clothes[0] if len(rows)==1 else nested('people',clothes))
        else:
            product=nested('products',[match_term(k,v) for k,v in rows[0].items()])
            must.append(product if scope=='product' or PRODUCT.keys() & rows[0].keys() else {'should':[clothes[0],product]})
    excluded=[match_term('trashed',True)]
    if q.similar:excluded.append(match_term('asset_id',q.similar))
    return {'must':must,'must_not':excluded}

if __name__=='__main__':
    import sys
    data=sys.stdin.buffer.read(128*1024*1024+1)
    if len(data)>128*1024*1024:sys.exit(2)
    sys.stdout.buffer.write(canonical(data,upload=True))
