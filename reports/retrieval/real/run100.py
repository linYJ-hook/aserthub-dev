import os,sys,json,random,hashlib,time,io,base64,collections,threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import numpy as np
from PIL import Image
import cv2
sys.path.insert(0,'src')
from assethub_backend.catalog import native
from assethub_backend.operations import preferences,billing
from assethub_backend.providers import bailian as b
from assethub_backend.storage import runtime_paths as rt
root=Path(os.environ['LOCALAPPDATA'])/'AssetHub/evaluation/real100-v1'
root.mkdir(parents=True,exist_ok=True)
cats='运动鞋 帆布鞋 拖鞋 鞋子 T恤 短裤 袜子 背心 卫衣 衬衫 牛仔裤 长裤 夹克 运动裤 羽绒服 围巾 双肩包 球衣 包 手提包 POLO衫 化妆包 戒指'.split()
angles='正面 侧面 背面 俯拍 平视 特写 近景 全身 中景'.split()
def sample():
 with native.read_db() as c:
  c.execute("SELECT id,revision,kind,ext,doc,digest FROM asset WHERE deleted IS NOT NULL AND state='ready' ORDER BY id")
  rows=list(c.fetchall())
 random.Random(821).shuffle(rows)
 seen=set();counts=collections.Counter()
 for r in rows:
  k=r['kind'];d=json.loads(r['doc'])
  if counts[k]>={'image':80,'video':20}[k] or r['digest'] in seen:continue
  for s in d['shots']:
   f=s['fields'];labels=[x for x in cats if x in f.get('画面主体',[])]
   if not labels:continue
   caption=labels+[v for a in ['场景','风格','动作','素材用途'] for v in f.get(a,[]) if v in b.OPTIONS.get(a,[])]
   attrs=[x for x in angles if x in f.get('拍摄角度',[])+f.get('景别',[])]
   paths=native.files(r)
   if k=='image':im=Image.open(paths['preview']).convert('RGB')
   else:
    cap=cv2.VideoCapture(str(paths['video']));cap.set(cv2.CAP_PROP_POS_MSEC,1000*s['seconds'])
    ok,frame=cap.read();cap.release()
    if not ok:continue
    im=Image.fromarray(frame[:,:,::-1])
   im.thumbnail((640,640));out=io.BytesIO();Image.frombytes('RGB',im.size,im.tobytes()).save(out,'JPEG',quality=88)
   yield dict(id=r['id'],rev=str(r['revision']),kind=k,labels=labels,attrs=attrs,caption='、'.join(caption),sec=s.get('seconds'),image='data:image/jpeg;base64,'+base64.b64encode(out.getvalue()).decode())
   counts[k]+=1;seen.add(r['digest']);break
def build():
 a=list(sample());print(len(a),collections.Counter(x['kind'] for x in a),collections.Counter(y for x in a for y in x['labels']+x['attrs']))
 assert len(a)==100
 queries=[t for t in cats+angles if sum(t in x['labels']+x['attrs'] for x in a)>=2]
 jobs=[]
 for i,x in enumerate(a):
  for dim in [1024,2560]:
   for mode in ['img','mix']:
    parts=[{'image':x['image']}]
    if mode=='mix':parts.append({'text':x['caption']})
    jobs.append((dim,mode,i,parts))
 for t in queries:
  for dim in [1024,2560]:jobs.append((dim,'text',t,[{'text':t+'的商品素材'}]))
 return a,queries,jobs
def request(job):
 dim,mode,i,parts=job
 body=dict(model=b.EMBED,input=dict(contents=parts),parameters=dict(dimension=dim,enable_fusion=mode=='mix'))
 p=root/(hashlib.sha256(json.dumps(body).encode()).hexdigest()+'.json')
 if p.exists():return json.loads(p.read_text())
 if 'send' not in sys.argv:raise FileNotFoundError(p)
 ticket=billing.reserve(rt.AI,0,b.EMBED,int(mode!='text'))
 start=time.perf_counter()
 result=json.loads(b.send(body,b.VECTOR_PATH))
 ms=1000*(time.perf_counter()-start)
 u=result['usage'];billing.record(rt.AI,ticket,u,b.EMBED,b.REGION)
 e=result['output']['embeddings'];v=e[0]['embedding']
 assert len(e)==1 and len(v)==dim and np.isfinite(v).all()
 obj=dict(v=v,usage=u,ms=ms,ticket=ticket,typ=e[0].get('type'))
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(obj));tmp.replace(p)
 return obj
if __name__=='__main__':
 preferences.reload()
 assert b.engine()=='bailian' and b.REGION=='cn-beijing' and billing.DAY<=5000000
 a,q,jobs=build()
 if 'probe' in sys.argv:
  for j in jobs[:4]:
   o=request(j);print(len(o['v']),o['usage'],o['typ'],o['ms'])
 elif 'send' in sys.argv:
  with ThreadPoolExecutor(max_workers=5) as pool:
   for i in range(0,len(jobs),10):
    list(pool.map(request,jobs[i:i+10]));print(i+10,len(jobs),flush=True)
