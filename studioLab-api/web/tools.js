(()=>{
const id=x=>document.getElementById(x), admin=document.body.dataset.owner==='1';
function panel(title){id('operation').textContent=title;id('panel').replaceChildren();id('operations').showModal();return id('panel')}
async function unlock(key){
  const r=await fetch('/owner',{method:'POST',headers:{'X-Owner':key.trim()}});
  if(r.ok)location.replace('/library');else alert('本机管理码无效');
}
if(location.hash.startsWith('#owner=')){const key=location.hash.slice(7);history.replaceState(null,'','/library');unlock(key)}
if(admin){
  for(const k of ['uploadBtn','recycle']){id(k).hidden=false;id(k).removeAttribute('hidden')}
  id('manage').remove()
}else{
  id('uploadBtn').style.display=id('recycle').style.display='none';
  id('manage').onclick=()=>{
    const host=panel('本机管理');
    host.innerHTML='<p>使用本机 AssetHub 管理入口，或输入本机管理码以启用上传、校对和回收站。</p><input type="password" autocomplete="off" placeholder="本机管理码"><button class="dark">进入管理</button>';
    host.querySelector('button').onclick=()=>unlock(host.querySelector('input').value)
  }
}
id('uploadBtn').onclick=()=>{
  const host=panel('上传素材');
  host.innerHTML='<p>图片最多 64 MB，视频最多 2 GB。图片预览及视频关键帧会发送到北京百炼分析并产生费用。</p><input multiple type="file" accept="image/*,.mov,.mp4,.m4v"><button class="dark">开始上传</button><ul></ul><a href="/library">刷新素材库</a>';
  const submit=host.querySelector('button');
  submit.onclick=async()=>{
    submit.disabled=true;
    for(const file of host.querySelector('input').files){
      const line=document.createElement('li');host.querySelector('ul').append(line);
      line.textContent=file.name+' · 处理中…';
      const data=new FormData();data.set('file',file);
      try{
        const r=await fetch('/upload',{method:'POST',body:data}),a=await r.json();
        line.textContent=file.name+' · '+(r.ok?'#'+a.id+(a.status==='duplicate'?' 已有素材':' 已进入分析队列'):a.detail)
      }catch{line.textContent=file.name+' · 上传失败'}
    }
    submit.disabled=false
  }
}
id('recycle').onclick=async()=>{
  const host=panel('回收站');
  const r=await fetch('/trash');if(!r.ok){host.textContent='请重新进入管理';return}
  const items=await r.json();if(!items.length)host.textContent='暂无已删除素材';
  for(const a of items){
    const p=document.createElement('p'),b=document.createElement('button');
    p.textContent='#'+a.id+' '+a.title+' ';b.textContent='恢复';p.append(b);host.append(p);
    b.onclick=async()=>{
      const data=new FormData();data.set('confirmation','restore');data.set('trash_ids',JSON.stringify([a.id]));
      const res=await fetch('/catalog',{method:'POST',headers:{'X-AssetHub':'restore'},body:data});
      if(res.ok)location.reload();else alert('恢复失败')
    }
  }
}
window.retryAsset=async n=>{
  if(!confirm('确认重新分析该素材？可能产生模型费用。'))return;
  const r=await fetch('/retry/'+n,{method:'POST'});if(r.ok)location.reload();else alert('操作失败')
};
})();
