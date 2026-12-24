import json, os, tempfile
from filmstrip import ROOT
from media_contract import dictionary,describe
INDEX=ROOT/'groups.json'
TAX=dictionary()

DESIGN=dictionary()['design']
STYLE_FIELDS=tuple(DESIGN['printed'])
STYLE_OPTIONAL=tuple(DESIGN['optional'])
STYLE_SOURCES=set(DESIGN['sources'])


def style_fields(product):
    plain=product.get('print_type')=='无印花'
    required=DESIGN['plain'].get(product.get('item')) if plain else STYLE_FIELDS
    if not required or (plain and (product.get('print_text') or product.get('pattern') not in (None,'纯色'))):
        return None
    fields={}
    for key in required:
        val=product.get(key)
        if not isinstance(val,str) or not val.strip() or val.strip().lower() in (
                '其他','未知','不详','无','none','unknown','n/a','-'):
            return None
        if key in DESIGN['fields'] and val not in DESIGN['options'][DESIGN['fields'][key]]:
            return None
        fields[key]=val.strip()
    if not plain:fields['print_text']=' '.join(fields['print_text'].split()).upper()
    return fields


def same_design(seed,product):
    key=style_fields(seed)
    return bool(key and key==style_fields(product) and all(
        not seed.get(k) or not product.get(k) or seed[k]==product[k]
        for k in STYLE_OPTIONAL))



def roles(f):
    uses=set(f['fields'].get('素材用途',[])+f['fields'].get('镜头用途',[]))
    labels=[label for label,terms in [('开箱',{'开箱','开盒','拆封','取出商品'}),('细节',{'细节展示','局部特写','细节特写'}),('全景',{'商品展示','全景展示','完整展示'}),('穿搭',{'穿搭展示','上脚展示'})] if uses & terms]
    return labels or ['其他']

def entry(a):
    frames=describe(a,TAX)['frames']
    return dict(rev=a['revision'],roles={str(f['n']):roles(f) for f in frames},
                designs=[style_fields(p) for f in frames for p in f['products']])

def build(rows):
    data=dict(buckets={},assets={})
    for a in rows:
        if not a.get('clues'):continue
        data['assets'][str(a['id'])]=entry(a)
        for key in a['clues']:data['buckets'].setdefault(key,[]).append(a['id'])
    ROOT.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w',dir=ROOT,delete=False) as tmp:
        json.dump(data,tmp,ensure_ascii=False)
    os.replace(tmp.name,INDEX)

def related(seed,catalog,compact):
    try:data=json.loads(INDEX.read_bytes())
    except FileNotFoundError:data={'buckets':{},'assets':{}}
    clues=seed.get('clues') or {}
    ids=sorted(set(i for key in clues for i in data['buckets'].get(key,[]))-{seed['id']})
    out=dict(reference=seed['id'],indexed=data['assets'].get(str(seed['id']))==entry(seed),strict={},candidates={})
    products=[p for f in seed['shots'] for p in f.get('products',[])]
    for pos in range(0,len(ids),100):
        for row in catalog(':'.join(map(str,ids[pos:pos+100])),'batch'):
            shared=set(clues).intersection(row.get('clues') or {})
            cached=data['assets'].get(str(row['id']))
            if not shared or cached!=entry(row):continue
            asset=describe(row,TAX)
            strict=(len(products)==1 and any(clues[k] in STYLE_SOURCES for k in shared)
                    and style_fields(products[0]) in cached['designs'] and style_fields(products[0]))
            for f in asset['frames']:
                kind='strict' if strict and len(f['products'])==1 and same_design(products[0],f['products'][0]) else 'candidates'
                for role in cached['roles'][str(f['n'])]:
                    out[kind].setdefault(role,[]).append(compact(dict(asset,frames=[f])))
    return out
