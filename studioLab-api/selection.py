"""Selection policies. Keep source keys internal and operate before slicing pages."""
import re
from collections import defaultdict
from urllib.parse import quote
from fastapi import HTTPException
from grouping import STYLE_SOURCES, style_fields, same_design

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
    if group and excluded:
        for row in catalog(':'.join(map(str,excluded)),'batch'):
            duplicate(row)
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
