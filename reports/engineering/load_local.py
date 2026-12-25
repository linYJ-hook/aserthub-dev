"""Read-only local search benchmark using existing images."""
from concurrent.futures import ThreadPoolExecutor
import json, statistics, time, math
from urllib.request import urlopen
from urllib.parse import urlencode

def run(args):
    start=time.perf_counter()
    with urlopen('http://127.0.0.1:8788/api/v1/assets?'+urlencode(args),timeout=30) as response:
        data=json.load(response)
    return (time.perf_counter()-start)*1000,(data['total'],[x['id'] for x in data['items']])

for args in [dict(item='背心',color='黑色',limit=5),dict(similar=100108,limit=5),dict(item='背心',exclude=100108,distinct='style',limit=5)]:
    expected=run(args)[1]
    for workers in (1,5,10):
        with ThreadPoolExecutor(workers) as pool:
            samples=list(pool.map(run,[args]*20))
        assert all(s[1]==expected for s in samples)
        times=sorted(t for t,_ in samples)
        print(args,workers,round(statistics.median(times),1),round(times[math.ceil(len(times)*.95)-1],1),expected)
