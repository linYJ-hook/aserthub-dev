import json,sys
from pathlib import Path
root=Path(__file__).resolve().parent
def read(name):
    return json.loads((root/(name+'.json')).read_text(encoding='utf8'))
a,b=map(read,sys.argv[1:] or ['before','after'])
for key,m in a['metrics'].items():
    if key in b['metrics']:
        n=b['metrics'][key]
        print(key, 'median',m['median'],n['median'],'P95',m['p95'],n['p95'])
for key,value in a['check'].items():
    print(key,value,b['check'][key])
errors=[]
for key in ('black','plain','empty','same','similar'):
    if a['questions'][key]!=b['questions'][key]:errors.append(key+' results changed, review required')
for key in ('ref_returned','wrong_item','known_repeat','known_internal'):
    if b['check'][key]:errors.append(key)
if b['check']['useful_slots']<a['check']['useful_slots']:errors.append('fewer useful styles')
if b['false_positive']:errors.append('review cross-family pairs')
if errors:sys.exit(', '.join(errors))
