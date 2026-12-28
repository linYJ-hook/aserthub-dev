"""Explicit read-only MySQL/Qdrant audit. Never used by search or startup."""
from collections import Counter
import json

from assethub_backend.catalog.native import read_db
from assethub_backend.index.vectors import qdrant
from assethub_backend.providers.bailian import EMBED


def lookup(ids):
    if not ids:
        return {}
    with read_db() as c:
        c.execute("""SELECT a.id, a.revision, a.deleted, a.state,
                     t.status, t.revision AS task_revision, t.points
                     FROM asset a LEFT JOIN ah_task_vectors t ON t.ref=a.id
                     WHERE a.id IN %s""", (tuple(ids),))
        return {row['id']:row for row in c.fetchall()}


def tasks():
    after = 0
    while True:
        with read_db() as c:
            c.execute("""SELECT t.ref, t.revision AS task_revision, t.points,
                         a.revision, a.deleted, a.state
                         FROM ah_task_vectors t LEFT JOIN asset a ON a.id=t.ref
                         WHERE t.status='ready' AND t.ref>%s ORDER BY t.ref LIMIT 100""", (after,))
            rows = c.fetchall()
        if not rows:
            break
        yield rows
        after = rows[-1]['ref']


def audit(request=qdrant, assets=lookup, ready=tasks):
    counts = Counter()
    examples = {}

    def issue(reason, ref):
        counts[reason] += 1
        sample = examples.setdefault(reason, [])
        if len(sample)<10 and type(ref) is int and ref not in sample:
            sample.append(ref)

    body = dict(limit=100,with_vector=False,
                with_payload=['asset_id','revision','frame','model','trashed'])
    while True:
        result = request('/scroll',body.copy())
        points = result['points']
        counts['scanned_points'] += len(points)
        ids = {(p.get('payload') or {}).get('asset_id') for p in points
               if type((p.get('payload') or {}).get('asset_id')) is int}
        rows = assets(ids)
        for point in points:
            data = point.get('payload') or {}
            ref, frame = data.get('asset_id'), data.get('frame')
            if type(ref) is not int or type(frame) is not int or not 1<=frame<=8 or ref*1000+frame != point['id']:
                issue('invalid_identity',ref)
                continue
            row = rows.get(ref)
            if not row:
                issue('missing_asset',ref)
                continue
            if row['deleted'] is not None or row['state']!='ready':
                issue('invisible_asset',ref)
            if not row['status']:
                issue('missing_task',ref)
            elif row['status']!='ready':
                issue('inactive_task',ref)
            elif frame>row['points']:
                issue('extra_frame',ref)
            if data.get('revision')!=row['revision']:
                issue('stale_point',ref)
            if data.get('model')!=EMBED:
                issue('wrong_model',ref)
            if data.get('trashed'):
                issue('trashed_point',ref)
        offset = result.get('next_page_offset')
        if offset is None:
            break
        if offset == body.get('offset'):
            raise RuntimeError('Qdrant did not advance')
        body['offset'] = offset

    for group in ready():
        counts['ready_tasks'] += len(group)
        expected = []
        for row in group:
            ref = row['ref']
            if row['deleted'] is not None or row['state']!='ready' or row['revision']!=row['task_revision']:
                issue('stale_task',ref)
            elif not 1<=row['points']<=8:
                issue('invalid_task_count',ref)
            else:
                expected.extend(ref*1000+i for i in range(1,row['points']+1))
        for pos in range(0,len(expected),100):
            ids = expected[pos:pos+100]
            found = request('',dict(ids=ids,with_vector=False,with_payload=False))
            for pid in sorted(set(ids)-{p['id'] for p in found}):
                issue('missing_point',pid//1000)
    return dict(counts=dict(counts),sample_asset_ids=examples)


if __name__ == '__main__':
    print(json.dumps(audit(),sort_keys=True))
