from run100 import *
from assethub_backend.storage.resources_local import local_request
import uuid
assert 'send' not in sys.argv
a,terms,jobs=build()
with native.read_db() as c:
 c.execute("SELECT id,revision,doc FROM asset WHERE deleted IS NOT NULL AND id IN %s",(tuple(x['id'] for x in a),))
 docs={(r['id'],str(r['revision'])):json.loads(r['doc']) for r in c.fetchall()}
clues=[{k for k,v in (docs[x['id'],x['rev']]['clues'] or {}).items() if v in ('拍摄目录','文件编号')} for x in a]
def tests():
 for t in terms:
  yield ('category' if t in cats else 'heldout'),t,{i for i,x in enumerate(a) if t in x['labels']+x['attrs']}
 for i,x in enumerate(a):
  for name,values in [('group',clues),('similar',[set(z['labels']) for z in a])]:
   hits={j for j,y in enumerate(values) if j!=i and y&values[i]}
   if hits:yield name,i,hits
cases=list(tests())
print(collections.Counter(x[0] for x in cases))
arms={str(d)+m:(d,m) for d in [1024,2560] for m in ['img','mix']}
n=5 if 'smoke' in sys.argv else 100
records={tuple(j[:3]):request(j) for j in (jobs[:4*n] if n<100 else jobs)}
def usage(batch):
 t=sum(o['usage']['input_tokens'] for o in batch)
 v=sum(o['usage'].get('image_tokens',0) for o in batch)
 return dict(text=t,image=v,yuan=round((t*.7+v*1.8)/1e6,8),queued_ms=np.round(np.percentile([o['ms'] for o in batch],[50,95]),2).tolist())
assert len({o['ticket'] for o in records.values()})==len(records)
def unit(v):return v/np.linalg.norm(v,axis=-1,keepdims=True)
mat={k:unit(np.array([records[d,m,i]['v'] for i in range(n)])) for k,(d,m) in arms.items()}
if 'alt' in sys.argv:
 timings=json.loads((root/'timings.json').read_text())
 for t in terms:
  for d in [1024,2560]:
   txt='帮我找'+t+('拍摄' if t in angles else '')+'的图片和视频'
   records[d,'text','alt'+t]=request((d,'text',t,[dict(text=txt)]))
 cases += [(g+'Alt','alt'+t,hits) for g,t,hits in cases if type(t)==str]
 terms += ['alt'+t for t in terms]
def vector(k,t):
 d,m=arms[k]
 return records[d,'text' if isinstance(t,str) else 'img',t]['v']
def rank(k,t):
 val=mat[k]@unit(np.asarray(vector(k,t)))
 if type(t)==int:val[t]=-np.inf
 return np.argsort(-val)[:10].tolist()
def metrics(ids,hits):
 return np.asarray([int(ids[0] in hits),len(set(ids[:5])&hits)/5,len(set(ids[:5])&hits)/len(hits),len(set(ids)&hits)/10,len(set(ids)&hits)/len(hits)])
def stats(rows):return np.round(100*np.mean(rows,axis=0),2).tolist()
def bench():
 name='ah_eval100_'+uuid.uuid4().hex
 print(name,flush=True)
 def api(method,suffix,body=None):
  raw=json.dumps(body).encode() if body else None
  response=local_request(6333,method,'/collections/'+name+suffix,raw,{'Content-Type':'application/json'})
  if response.status!=200:raise RuntimeError(response.status,response.data[:100])
  return json.loads(response.data)['result']
 assert api('PUT','',{'vectors':{k:dict(size=d,distance='Cosine') for k,(d,m) in arms.items()}})
 try:
  for start in range(0,n,10):
   api('PUT','/points?wait=true',dict(points=[dict(id=i,vector={k:records[d,m,i]['v'] for k,(d,m) in arms.items()}) for i in range(start,min(start+10,n))]))
  def query(k,t):
   start=time.perf_counter()
   ids=[p['id'] for p in api('POST','/points/query',dict(query=vector(k,t),using=k,limit=10+int(type(t)==int),params=dict(exact=True),with_payload=False))['points'] if p['id']!=t][:10]
   return ids,1000*(time.perf_counter()-start)
  if n<100:
   for k in arms:assert query(k,0)[0]==rank(k,0)[:4]
   return
  samples=collections.defaultdict(list);results={}
  rng=random.Random(14)
  for k in arms:query(k,terms[0])
  for rep in range(5):
   run=[(k,t) for k in arms for t in terms+list(range(n))]
   rng.shuffle(run)
   for k,t in run:
    ids,ms=query(k,t)
    assert len(ids)==10 and ids==results.setdefault((k,t),ids)
    if type(t)==str and t.startswith('alt'):samples[k,'cold'].append(ms+timings[str(records[arms[k][0],'text',t]['ticket'])][0])
    samples[k,'txt' if isinstance(t,str) else 'image'].append(ms)
  return results,samples
 finally:
  assert api('DELETE','')
  print('removed',name)
out=bench()
if not out:sys.exit()
results,samples=out
print('rank differences',sum(ids!=rank(k,t) for (k,t),ids in results.items()))
summary={'total':usage(list(records.values()))}
for d in [1024,2560]:
 summary[str(d)]=usage([records[d,'text',t] for t in terms])
groups=sorted(set(c[0] for c in cases))
raw={}
for k,(d,m) in arms.items():
 part=summary[k]=dict(cost=usage([records[d,m,i] for i in range(n)]))
 for kind in ['txt','image']:
  part[kind]=np.round(np.percentile(samples[k,kind],[50,95]),3).tolist()
 for task in groups+['allText','imageRef','videoRef']:
  rows=[metrics(results[k,t],hits) for g,t,hits in cases if g==task or task=='allText' and type(t)==str or g=='similar' and task==a[t]['kind']+'Ref']
  raw[k,task]=np.array(rows)
  part[task]=[len(rows)]+stats(rows)
 if 'alt' in sys.argv:part['cold']=np.round(np.percentile(samples[k,'cold'],[50,95]),2).tolist()
tickets=tuple(o['ticket'] for o in records.values())
assert len(set(tickets))==len(records)
with native.read_db() as c:
 c.execute("SELECT count(*) n,sum(micros) micros FROM ah_billing_calls WHERE state='estimated' and id IN %s",(tickets,))
 r=c.fetchone()
 assert r['n']==len(records)
 summary['ledger']=[r['n'],int(r['micros'])/1e6]
print(json.dumps(summary,indent=None))
base='1024img'
rng=np.random.default_rng(101)
for g in ['allText','similar','group']:
 for k in list(arms)[1:]:
  diff=raw[k,g][:,4]-raw[base,g][:,4]
  if g=='allText' and 'alt' in sys.argv:diff=diff.reshape(2,-1).mean(axis=0)
  print(g,k,'R10 delta CI',np.round(np.percentile(rng.choice(diff,(5000,len(diff))).mean(1)*100,[2.5,97.5]),2))
dest=Path(__file__).parent
(dest/'results.json').write_text(json.dumps(summary,indent=2))
(root/'ranking.json').write_text(json.dumps(dict(manifest=[{k:v for k,v in x.items() if k!='image'} for x in a],cases=[[g,t,sorted(h)] for g,t,h in cases],rankings=[[k,t,v] for (k,t),v in results.items()],latency=[[k,t,v] for (k,t),v in samples.items()]),ensure_ascii=False),encoding='utf8')
