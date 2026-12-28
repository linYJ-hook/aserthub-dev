"""Run both clients against a local test server on a random port, without real services."""
from pathlib import Path
import os, sys, socket, threading, time, json, subprocess, tempfile
from unittest.mock import patch
import uvicorn

root=Path(__file__).resolve().parents[3]

def test(work):
    os.environ.update(LOCALAPPDATA=str(work),STUDIOLAB_VISION='local',DASHSCOPE_API_KEY='')
    sys.path.insert(0,str(root/'src'))
    from assethub_backend.http import app
    from assethub_backend.http.workspace import STATIC
    requests=[]
    ranks=[]
    def catalog(ref=0,mode=''):
        if mode=='visible_batch':return []
        if mode[0]=='visible':return True
        assert not mode[0].allow_external
        return dict(total=0,items=[])
    def rank(req):
        assert req['cache_only']
        ranks.append(req)
        return dict(points=[],has_more=False)
    async def proxy(scope,receive,send):
        assert scope['type']=='http'
        scope['headers']=[(k,v if k!=b'host' else b'127.0.0.1:8788') for k,v in scope['headers']]
        requests.append(scope['path'])
        await app.api(scope,receive,send)
    with socket.socket() as sock,patch.object(app,'rank_vectors',rank),patch.object(app,'catalog',catalog):
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(proxy,lifespan='off',log_level='error',ws='none'))
        thread=threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True)
        thread.start()
        for _ in range(100):
            if server.started:break
            time.sleep(.03)
        assert server.started
        try:
            for src in ('assethub.py','windows/Cli.cs'):
                source=(root/'cli'/src).read_text(encoding='utf8')
                assert source.count('8788')==1
                target=work/Path(src).name
                target.write_text(source.replace('8788',str(port)),encoding='utf8')
                if src.endswith('.cs'):
                    csc=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
                    subprocess.run([csc,'/nologo','/codepage:65001','/r:System.Web.Extensions.dll',target],cwd=work,check=True)
                    cmd=[work/'Cli.exe']
                else:
                    cmd=[sys.executable,'-X','utf8',target]
                def invoke(*args):
                    n=len(requests)
                    out=subprocess.check_output([*cmd,*args,'--json'],cwd=work,timeout=12)
                    assert len(requests)==n+1
                    return json.loads(out.decode('utf-8-sig'))
                assert invoke('tags','summary')['taxonomy']['available']
                category=invoke('categories','--q','衬衫')['items'][0]
                assert invoke('attributes','--category-gid',category['gid'])['total']
                n=len(ranks)
                data=invoke('search','--item','衬衫','--color','黑色','--prefer','style=休闲','--strict')
                assert data['status']=='ok' and 'references' in data and len(ranks)==n+1,data
                invoke('search','--mode','exact','--item','衬衫')
                invoke('search','--mode','exact','--scope','outfit','--model-number','AJ1','--label-brand','NIKE')
                assert len(ranks)==n+1
                print(src,'PASS')
            script=(STATIC/'library.js').read_text(encoding='utf8').split('// Explicit discovery')[1]
            script=script[script.index('let taxRequest'):]
            # Run actual UI request builder with deterministic fixtures.
            (work/'frontend.js').write_text("""
const controls={}, $=key=>controls[key]??={value:'',checked:false},esc=String;
const productMap={item:'单品',color:'颜色'},media='图片',filters={},dimensions=['单品','颜色'];
const conditions=()=>[['衬衫','黑色']], modal=(title,html)=>{if(!html.includes('仅供参考'))throw Error('lost reference')};
let calls=0;
const fetch=async(url,opts)=>{
 const req=JSON.parse(opts.body);
 if(url!='/api/v1/search'||req.mode!='auto'||req.allow_external||req.item!='衬衫'||req.color!='黑色')throw Error();
 calls++;
 return {ok:true,json:async()=>({items:[],suspected:[],references:[{id:1,frames:[{}],sources:['vector'],missing:['color']}],degraded:[]})};
};
"""+script+"""
$('route').value='auto';
if(calls)throw Error();
findAssets().then(()=>{if(calls!==1||$('discoverNote').textContent.includes('失败'))throw Error('bad request')});
""",encoding='utf8')
            subprocess.run(['node',work/'frontend.js'],check=True)
            print('web request and groups PASS')
        finally:
            server.should_exit=True
            thread.join(4)

if __name__=='__main__':
    with tempfile.TemporaryDirectory() as temp:test(Path(temp))
