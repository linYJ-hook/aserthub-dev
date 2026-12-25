"""Reproducible local evaluation. No uploads, external model requests or original file reads."""
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urlencode
from statistics import median
import argparse, math, time, json, subprocess, shutil
ROOT=Path(__file__).resolve().parent
BASE='http://127.0.0.1:8788/api/v1/'
cases={
 'black': dict(item='背心',color='黑色',type='image',scope='product',composition='单品'),
 'plain': dict(item='背心',color='黑色',palette='纯色',print_type='无印花'),
 'empty': dict(item='牛仔裤'),
 'same': dict(same_style=100108),
 'exclude': dict(item='背心',exclude='100108',distinct='style'),
 'similar': dict(similar=100108)
}
def query(**kw):
    with urlopen(BASE+'assets?'+urlencode(kw),timeout=30) as response:return json.load(response)
def ids(r):return [a['id'] for a in r['items']]
def bench(fn,n):
    fn()
    samples=[]
    for _ in range(n):
        start=time.perf_counter()
        fn()
        samples.append(round(1000*(time.perf_counter()-start),2))
    return dict(median=round(median(samples),2),p95=sorted(samples)[math.ceil(.95*n)-1],ms=samples)
def run(folder,n):
    fixtures=json.loads((folder/'fixtures.json').read_text(encoding='utf8'))
    lookup={r['id']:r for r in fixtures}
    page=query(limit=100)
    if page['total']!=len(fixtures) or set(ids(page))!=lookup.keys():
        raise ValueError('Catalog changed. Use a separately reviewed fixture set for this catalog.')
    results={k:ids(query(limit=100,**params)) for k,params in cases.items()}
    metrics={k:bench(lambda:query(limit=5,**params),n) for k,params in cases.items()}
    exe=shutil.which('assethub')
    if exe:
        def cli(*args):
            return subprocess.run([exe,*args,'--json'],capture_output=True,check=True,timeout=35)
        def flow():
            cli('tags','list')
            args='search --type image --scope product --composition 单品 --item 背心 --color 黑色 --limit 5'.split()
            cli(*args)
            cli(*args,'--board')
            cli('collect',*map(str,results['black'][:5]))
        metrics['cli_flow']=bench(flow,n)
    pairs=set()
    pages={}
    for ref,row in lookup.items():
        pairs.update((ref,j) for j in ids(query(same_style=ref,limit=100)))
        pages[ref]=ids(query(item=row['item'],distinct='style',exclude=str(ref),limit=5))
    relevant={(i,j) for i in lookup for j in lookup if i!=j and lookup[i]['family']==lookup[j]['family']}
    groups={ref:[lookup[x]['family'] for x in page] for ref,page in pages.items()}
    return dict(questions=results,metrics=metrics,pages=pages,
        check=dict(queries=len(pages),ref_returned=sum(i in page for i,page in pages.items()),
        wrong_item=sum(lookup[j]['item']!=lookup[i]['item'] for i,page in pages.items() for j in page),
        known_repeat=sum(any((i,j) in pairs for j in page) for i,page in pages.items()),
        known_internal=sum(any((i,j) in pairs for i in page for j in page) for page in pages.values()),
        family_repeat=sum(lookup[i]['family'] in gs for i,gs in groups.items()),
        family_internal=sum(len(gs)!=len(set(gs)) for gs in groups.values()),
        useful_slots=sum(len(set(gs)-{lookup[i]['family']}) for i,gs in groups.items()),
        short=sum(len(v)<5 for v in pages.values()),same_hits=len(pairs&relevant),same_total=len(pairs),same_expected=len(relevant)),
        false_positive=sorted(pairs-relevant),missed=sorted(relevant-pairs))
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('name')
    parser.add_argument('--rounds',type=int,default=20)
    args=parser.parse_args()
    report=run(ROOT,args.rounds)
    print(report['check'])
    for k,v in report['metrics'].items():print(k,v['median'],v['p95'])
    (ROOT/(args.name+'.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
