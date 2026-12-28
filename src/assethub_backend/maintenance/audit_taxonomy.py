"""Read-only historical impact preview. No catalog edits, cache access, media or inference."""
import argparse
import json
from assethub_backend.catalog.native import read_db
from assethub_backend.taxonomy.resolve import resolve_item, dictionary_version


def preview(row, version):
    header = dict(id=row['id'], revision=row['revision'], target=version)
    if row['deleted'] is not None:
        return dict(header, status='deleted')
    if row['state'] != 'ready':
        return dict(header, status='not_ready')
    doc = json.loads(row['doc'])
    if doc.get('source') == '人工校对':
        return dict(header, status='manual')
    decisions = []
    for shot in doc.get('shots', []):
        for scope in ('products','wearables'):
            for index, obj in enumerate(shot.get(scope) or [],1):
                for component, p in enumerate((obj, *obj.get('components',[]))):
                    meta = dict(frame=shot['n'],scope=scope,index=index,component=component)
                    previous = p.get('category_gid')
                    name = p.get('raw_item') or p.get('item')
                    if not name or p.get('components'):
                        decisions.append(dict(meta,status='review_set' if p.get('components') else 'no_evidence'))
                        continue
                    result = resolve_item(name, p, version=version)
                    proposed = result['category_gid']
                    if previous and previous != proposed:
                        status = 'conflict'
                    elif not proposed:
                        status = 'pending'
                    elif p.get('dictionary_version')==version and previous==proposed and p.get('attributes')==result['attributes']:
                        status = 'unchanged'
                    else:
                        status = 'candidate'
                    decisions.append(dict(meta,status=status,previous=previous,proposed=proposed,reason=result['reason']))
    return dict(header, status='inspected' if decisions else 'no_evidence',objects=decisions)


def rows(after,limit):
    version = dictionary_version()
    if version.startswith('local-'):
        raise RuntimeError('Publish a verified taxonomy snapshot first')
    while limit:
        with read_db() as c:
            c.execute("""SELECT id,revision,deleted,state,
                         IF(deleted IS NULL AND state='ready',doc,NULL) AS doc
                         FROM asset WHERE id>%s ORDER BY id LIMIT %s""",(after,min(limit,100)))
            batch = c.fetchall()
        if not batch:return
        for row in batch:
            yield preview(row,version)
            after = row['id']
            limit -= 1


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--after',type=int,default=0)
    parser.add_argument('--limit',type=int,default=100)
    args=parser.parse_args()
    if args.after<0 or not 1<=args.limit<=10000:
        parser.error('Expected a nonnegative start ID and limit between 1 and 10000')
    for item in rows(args.after,args.limit):
        print(json.dumps(item))
