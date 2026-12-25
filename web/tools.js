(()=>{
const id=x=>document.getElementById(x);
function panel(title){id('operation').textContent=title;id('panel').replaceChildren();id('operations').showModal();return id('panel')}
// Keep progress if the dialog is closed or the recycle bin is opened.
const upload=document.createElement('div');
upload.innerHTML=`
  <input hidden multiple type="file" accept=".jpg,.jpeg,.webp,.png,.gif,.bmp,.tiff,.tif,.heic,.avif,.mov,.mp4,.m4v">
  <button type="button" class="upload-drop">
    <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
      <path d="M12 16V3m-5 5 5-5 5 5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4"/>
    </svg>
    <strong>选择文件或拖到这里</strong>
    <small>支持多选 · 图片 ≤ 64 MB · 视频 ≤ 2 GB</small>
  </button>
  <p class="upload-note">启用百炼时，预览图和视频关键帧会发送至百炼并按用量计费。本地模式仅接收已通过单品审核的图片。</p>
  <ul class="upload-list"></ul>
  <div class="upload-footer">
    <span class="upload-count" role="status"></span>
    <div class="flex"><a hidden href="/library" class="link">刷新素材库</a><button class="dark" disabled>开始上传</button></div>
  </div>`;
const picker=upload.querySelector('input'),drop=upload.querySelector('.upload-drop');
const submit=upload.querySelector('.dark'),list=upload.querySelector('ul'),refresh=upload.querySelector('a');
let entries=[],busy=false;
id('uploadBtn').onclick=()=>panel('上传素材').append(upload);
function draw(){
  let ready=0,done=0;
  list.replaceChildren();
  for(const item of entries){
    const li=document.createElement('li'),name=document.createElement('span'),state=document.createElement('small');
    name.textContent=name.title=item.name;
    state.textContent=item.message;
    if(item.error)state.className='error';
    li.append(name,state);
    if(item.done)done++;
    else if(!item.invalid)ready++;
    if(!busy){
      const remove=document.createElement('button');
      remove.textContent='×';remove.setAttribute('aria-label','移除 '+item.name);
      remove.onclick=()=>{entries=entries.filter(x=>x!==item);draw()};
      li.append(remove);
    }
    list.append(li);
  }
  drop.disabled=busy;
  submit.disabled=busy||!ready;
  submit.textContent=busy?'上传中…':ready&&entries.every(x=>x.done||x.error)?'重试上传':'开始上传';
  refresh.hidden=busy||!done;
  upload.querySelector('.upload-count').textContent=entries.length?
    (busy||done?'已提交 '+done+' / '+entries.length:'已选 '+entries.length+' 个文件'):'尚未选择文件';
}
function addFiles(files){
  if(busy)return;
  entries=entries.filter(x=>!x.done);
  for(const file of files){
    const ext='.'+file.name.split('.').pop().toLowerCase();
    const video=['.mov','.mp4','.m4v'].includes(ext);
    const key=JSON.stringify([file.name,file.size,file.lastModified]);
    if(entries.some(x=>x.key===key))continue;
    const error=!picker.accept.split(',').includes(ext)?'不支持该格式':
      !file.size?'文件为空':file.size>(video?2048:64)*1024**2?'超过大小限制':'';
    entries.push({file,key,name:file.name,message:error||'等待上传',invalid:!!error,error:!!error});
  }
  draw();
}
picker.onchange=()=>{addFiles(picker.files);picker.value=''};
drop.onclick=()=>picker.click();
drop.ondragover=e=>{e.preventDefault();if(!busy)drop.classList.add('over')};
drop.ondragleave=()=>drop.classList.remove('over');
drop.ondrop=e=>{e.preventDefault();drop.classList.remove('over');addFiles(e.dataTransfer.files)};
submit.onclick=async()=>{
  busy=true;
  for(const item of entries){
    if(item.invalid||item.done)continue;
    item.message='处理中…';item.error=false;draw();
    const data=new FormData();data.set('file',item.file);
    try{
      const r=await fetch('/upload',{method:'POST',body:data}),a=await r.json();
      item.done=r.ok;
      item.message=r.ok?'#'+a.id+(a.status==='duplicate'?' 已有素材':' 已进入分析队列'):(a.detail||'上传失败');
      if(r.ok)item.file=null;
    }catch{item.message='上传失败，请重试'}
    item.error=!item.done;
  }
  busy=false;draw();
};
draw();
id('recycle').onclick=async()=>{
  const host=panel('回收站');
  const r=await fetch('/trash');if(!r.ok){host.textContent='回收站加载失败，请刷新后重试';return}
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
