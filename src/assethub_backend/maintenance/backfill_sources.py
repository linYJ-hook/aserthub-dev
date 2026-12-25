"""Repair missing listing evidence without re-importing or running AI."""
import argparse
import json
from collections import Counter
from pathlib import Path

from assethub_backend.catalog import native
from assethub_backend.ingest.bind_source import clues
from assethub_backend.ingest.provenance import provenance, registered_roots
from assethub_backend.ingest.shared_original import read_verified


def repair(row,roots,apply,batch):
    root=Path(row['mount_root'])
    path=row['relative_path']
    old=json.loads(row['provenance'] or '{}')
    if old.get('manifest_key'):return 'complete'
    meta=provenance(root,path,row['file_size'],roots,batch)
    if meta.get('manifest_conflict'):return 'conflict'
    if not meta:return 'unmatched'
    if old.get('source_product_id') and old['source_product_id']!=meta.get('source_product_id'):
        return 'conflict'
    try:
        read_verified(root,path,row)
    except (ValueError,OSError):
        return 'unverified'
    if not apply:return 'verified'
    ref=row['asset_id']
    with native.db() as c:
        c.execute('''SELECT a.doc,s.provenance FROM asset a JOIN asset_source s
            ON a.id=s.asset_id AND a.revision=s.revision WHERE a.id=%s AND s.source_id=%s
            AND s.sha256=%s AND s.status='available' AND a.deleted IS NULL FOR UPDATE''',
            (ref,row['source_id'],row['sha256']))
        current=c.fetchone()
        if not current or current['provenance']!=row['provenance']:return 'changed'
        doc=json.loads(current['doc'])
        evidence=doc.setdefault('clues',{})
        for key,reason in clues(path,old,row['storage_id']).items():
            if reason=='清单目录':evidence.pop(key,None)
        evidence.update(clues(path,meta,row['storage_id']))
        c.execute('UPDATE asset_source SET provenance=%s WHERE source_id=%s',
                  (native.dump(old|meta),row['source_id']))
        c.execute('UPDATE asset SET doc=%s WHERE id=%s',(native.dump(doc),ref))
        native.event(c,ref,'bind')
    return 'updated'


def run(apply=False):
    batch=object()
    roots=registered_roots()
    counts=Counter()
    after=0
    while True:
        with native.db() as c:
            c.execute('''SELECT s.*,d.mount_root FROM asset_source s JOIN asset_storage d
                ON s.storage_id=d.id JOIN asset a ON a.id=s.asset_id AND a.revision=s.revision
                WHERE a.deleted IS NULL AND s.status='available' AND s.storage_id NOT IN (2,3)
                AND s.source_id>%s ORDER BY s.source_id LIMIT 200''',(after,))
            rows=c.fetchall()
        if not rows:return counts
        for row in rows:
            counts[repair(row,roots,apply,batch)]+=1
            after=row['source_id']


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--apply',action='store_true')
    print(run(parser.parse_args().apply))
