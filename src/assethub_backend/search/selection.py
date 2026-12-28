"""Selection policies. Keep source keys internal and operate before slicing pages."""
import re
from assethub_backend.catalog import native
from assethub_backend.search.grouping import single_image, strict_match, vector_scores
from collections import defaultdict
from urllib.parse import quote
from fastapi import HTTPException
from assethub_backend.search.grouping import STYLE_SOURCES, style_fields, same_design

def parse_ids(value):
    if not re.fullmatch(r'[1-9][0-9]{0,9}(?:,[1-9][0-9]{0,9}){0,99}',value):
        raise HTTPException(422,'Expected 1 to 100 comma-separated positive IDs')
    ids=list(dict.fromkeys(map(int,value.split(','))))
    if max(ids)>2147483647:
        raise HTTPException(422,'ID out of range')
    return ids

def group_keys(row,level):
    # A multi-product shot, video or missing structure cannot prove equivalence.
    if row.get('type')!='image':return [],None
    products=[p for f in row.get('shots',[]) for p in f.get('products',[])]
    if len(products)!=1:return [],None
    p=products[0]
    fields=style_fields(p)
    if not fields:return [],None
    if level=='product':
        if not p.get('color'):return [],None
        fields.update({k:p.get(k) for k in ('color','shade','accent','upper','outsole')})
    signature=tuple(sorted(fields.items()))
    return [(source,signature) for source,kind in (row.get('clues') or {}).items()
            if kind in STYLE_SOURCES],p

def visual_filter(raw,level,blocked,history):
    # Compare only within a trusted source. A suppressed match cannot
    # suppress another candidate by transitivity.
    buckets=defaultdict(dict)
    def keys(row):
        if not single_image(row):return
        p=row['shots'][0]['products'][0]
        colors=()
        if level=='product':
            if not p.get('color'):return
            colors=tuple(p.get(k) for k in ('color','shade','accent','upper','outsole'))
        for source,kind in (row.get('clues') or {}).items():
            if kind in STYLE_SOURCES:
                yield source,p.get('category'),p.get('item'),colors
    for ref,row in raw.items():
        if ref not in blocked:
            for key in keys(row):buckets[key][ref]=row
    suppressed=set()
    def remove(row):
        for key in keys(row):
            buckets[key].pop(row['id'],None)
    def mark(row):
        remove(row)
        peers={i:b for key in keys(row) for i,b in buckets[key].items()}
        if not peers:return
        p=row['shots'][0]['products'][0]
        scores={} if p.get('print_text') else vector_scores(row,peers.values())
        for ref,b in peers.items():
            if strict_match(row,p,b,b['shots'][0]['products'][0],scores.get(ref)):
                suppressed.add(ref)
                remove(b)
    for row in history:mark(row)
    def duplicate(row):
        if row['id'] in suppressed:return True
        mark(row)
        return False
    return duplicate

def paginate(q,items,raw,catalog,**extra):
    excluded=parse_ids(q.exclude) if q.exclude else []
    blocked=set(excluded)
    seen=defaultdict(list)
    def duplicate(row):
        keys,p=group_keys(row,q.distinct)
        if any(same_design(old,p) for key in keys for old in seen[key]):
            return True
        for key in keys:seen[key].append(p)
        return False
    group=q.distinct in ('style','product')
    if group:
        history=catalog(':'.join(map(str,excluded)),'batch') if excluded else []
        if native.trial():
            duplicate=visual_filter(raw,q.distinct,blocked,history)
        else:
            for row in history:duplicate(row)
    kept=[]
    for item in items:
        ref=item['id']
        if ref in blocked:continue
        blocked.add(ref)
        if group and duplicate(raw[ref]):continue
        kept.append(item)
    if q.distinct or q.exclude:
        extra.update(filtered=len(items)-len(kept),distinct=q.distinct or 'file')
    return dict(total=len(kept),limit=q.limit,offset=q.offset,
                items=kept[q.offset:q.offset+q.limit],**extra)

def original_link(item):
    # Paths have already passed the shared_paths allowlist. Escape URI delimiters
    # separately from the Markdown label; never rebuild a path from the title.
    url=quote(item['path'].replace('\\','/'),safe='/._-')
    label=re.sub(r'([\\\[\]*_\x60<>|&])',r'\\\1',item['filename'])
    return f"[{label}](<{url}>)"


def discovery_keys(product, level):
    """Unknown IDs or unknown colorways remain separate, without another vector query."""
    from assethub_backend.search.grouping import registered_keys
    if level not in ('product', 'style'):
        return set()
    keys = registered_keys(product)
    if level == 'style':
        return keys
    colors = tuple(product.get(k) for k in ('color','shade','accent','upper','outsole'))
    return {key if key[1] == 'variant_id' else (*key, colors)
            for key in keys if key[1] == 'variant_id' or colors[0]}


def distinct_discovery(ranked, level, history):
    seen = set()
    for row in history:
        for frame in row['shots']:
            for key in ('products','observations','wearables'):
                for product in frame.get(key) or []:
                    seen.update(discovery_keys(product, level))
    for item in ranked:
        frame = item['frames'][0]
        matches = frame.get('matched_products') or frame.get('matched_wearables') or frame.get('matched_observations') or []
        keys = discovery_keys(matches[0], level) if len(matches) == 1 else set()
        if keys & seen:
            continue
        seen.update(keys)
        yield item
