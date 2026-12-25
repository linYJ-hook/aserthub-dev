"""Offline observations. Run with the API virtualenv. No live database, model or vector calls."""
from contextlib import ExitStack

from pathlib import Path
from unittest.mock import MagicMock, patch
import json
import subprocess
import sys

root = Path(__file__).resolve().parents[2]

def pages():
    from assethub_backend.index import vectors
    def hit(i):
        payload = dict(asset_id=i, frame=1, revision='r',
                       model='obsolete' if i == 1 else vectors.sf.EMBED)
        return dict(id=i * 1000 + 1, payload=payload, score=1-i/200)
    def qdrant(route, body):
        if not route:
            return [dict(hit(999), vector={'visual':[1.]})]
        assert route == '/query'
        start = body['offset']
        return dict(points=[hit(i) for i in range(1,102)][start:start+body['limit']])
    with patch.object(vectors,'qdrant',side_effect=qdrant):
        return [vectors.rank(None, dict(filter={},similar=999,revision='r',frame=1,
                                          limit=100,offset=i)) for i in (0,100)]

def inspect():
    from assethub_backend.http import app
    from assethub_backend.catalog import native
    sys.path.insert(0, str(root / 'tests' / 'api'))
    from test_style_lookup import asset, product
    from assethub_backend.storage import resources_local as resources
    with patch.object(resources,'connect',side_effect=MagicMock) as connect:
        pool=resources.make_pool(timeout=.01)
        with patch.object(resources,'pool',pool), ExitStack() as stack:
            refused=0
            for _ in range(16):
                try:stack.enter_context(native.read_db())
                except native.pymysql.OperationalError:refused+=1
            print('simultaneous mock connections',connect.call_count,'timed out',refused)
            assert connect.call_count==refused==8
        assert pool.checkedin()==8
        pool.dispose()
    exe=sys.executable
    responses=json.loads(subprocess.check_output([str(exe),str(Path(__file__).resolve()),'pages'],
                                                  cwd=root))
    def catalog(ref,mode=''):
        return [dict(asset(int(i),product()),revision='r') for i in str(ref).split(':')]
    with patch.object(app,'catalog',side_effect=catalog),patch.object(app,'rank_vectors',side_effect=responses) as ai:
        result=app.search_assets(app.Search(similar=999,limit=100))
        print('valid hits per page',[len(r['points']) for r in responses])
        assert result['total']==100 and ai.call_count==2
        print('pages requested',ai.call_count,'API total',result['total'],'expected',100)

if __name__=='__main__':
    if sys.argv[1:]==['pages']:
        print(json.dumps(pages()))
    else:
        inspect()
