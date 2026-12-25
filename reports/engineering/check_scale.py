"""Local synthetic directory and mixed read benchmarks. No model calls."""
import sys,time,statistics,json
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from urllib.request import urlopen
from urllib.parse import urlencode
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tests'/'ai'))
from test_incremental import Incremental


def directories():
    test=Incremental()
    test.setUp()
    try:
        for i in range(50):
            folder=test.root/str(i)
            folder.mkdir()
            for j in range(100):
                (folder/f'{j}.jpg').touch()
        assert len(test.scan(cap=10000)[1])==5000
        for quick in [False,True]:
            start=time.perf_counter()
            count,paths=test.scan(cap=10000,quick=quick)
            assert not paths and count==(50 if quick else 0)
            print('5000 unchanged files',quick,count,'dirs skipped',round(time.perf_counter()-start,2),'seconds')
        new=test.root/'new-batch'
        new.mkdir()
        (new/'new.jpg').touch()
        assert test.scan(cap=1)==(50,['new-batch/new.jpg'])
        print('new batch first OK')
    finally:
        test.doCleanups()


def search(params):
    start=time.perf_counter()
    with urlopen('http://127.0.0.1:8788/api/v1/assets?'+urlencode(params),timeout=30) as res:
        page=json.load(res)
    return (time.perf_counter()-start)*1000,(page['total'],[x['id'] for x in page['items']])


def mixed():
    refs=search(dict(limit=100))[1][1]
    cases=[dict(similar=i,limit=5) for i in refs[:10]]+[dict(exclude=str(i),distinct='style',limit=5) for i in refs[:10]]
    expected=[search(q)[1] for q in cases]
    for workers in (1,5,10):
        with ThreadPoolExecutor(workers) as pool:
            samples=list(pool.map(search,cases*2))
        assert [row[1] for row in samples]==expected*2
        times=sorted(row[0] for row in samples)
        print('mixed',workers,'workers',len(times),'requests median',round(statistics.median(times),1),'P95',round(times[37],1),'ms')

if __name__=='__main__':
    directories()
    mixed()
