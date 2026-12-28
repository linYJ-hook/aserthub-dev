from run100 import *
preferences.reload()
assert b.engine()=='bailian' and b.REGION=='cn-beijing' and billing.DAY<=5000000
a,terms,jobs=build()
assert 'send' not in sys.argv
for j in jobs:request(j)
def alt(t):return '帮我找'+t+('拍摄' if t in angles else '')+'的图片和视频'
order=[(d,'text',t,[dict(text=alt(t))]) for d in [1024,2560] for t in terms]
random.Random(19).shuffle(order)
times=root/'timings.json'
measure=json.loads(times.read_text()) if times.exists() else {}
if 'measure' in sys.argv:
 sys.argv.append('send')
 acquire=b.throughput.acquire
 def timed():
  global waited
  tic=time.perf_counter()
  acquire()
  waited=1000*(time.perf_counter()-tic)
 b.throughput.acquire=timed
 for j in order:
  waited=None
  o=request(j)
  if waited is not None:
   measure[str(o['ticket'])]=[o['ms']-waited,waited]
   times.write_text(json.dumps(measure))
  assert str(o['ticket']) in measure
print('cold query P50/P95, wait P50/P95')
for d in [1024,2560]:
 print(d,np.percentile([measure[str(request(j)['ticket'])] for j in order if j[0]==d],[50,95],axis=0))
