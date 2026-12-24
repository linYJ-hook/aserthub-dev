'use strict';
const $=id=>document.getElementById(id);
const key='assethub.connect.'+document.body.dataset.user;
const hint=$('hint').textContent;
function settings(){
  if(!$('limit').checkValidity()){
    $('hint').textContent='请输入 1 到 100 的整数。';
    return null;
  }
  const values={limit:$('limit').value,output:$('output').value};
  $('legacy').href='?'+new URLSearchParams({package:'cli',...values});
  $('hint').textContent=hint;
  try{localStorage.setItem(key,JSON.stringify(values))}catch{$('hint').textContent='本次配置将随下载包保存。'}
  return values;
}
try{
  const saved=JSON.parse(localStorage.getItem(key));
  if(saved&&['.','assets','downloads'].includes(saved.output)){
    $('limit').value=saved.limit;
    $('output').value=saved.output;
  }
}catch{}
$('limit').oninput=$('output').onchange=settings;
$('reset').onclick=()=>{$('limit').value=10;$('output').value='.';settings()};
$('cli').onclick=()=>{
  const values=settings();
  if(!values)return $('limit').reportValidity();
  const a=document.createElement('a');
  a.download='';
  a.href='?'+new URLSearchParams({package:'cli',setup:1,...values});
  a.click();
};
settings();
for(const [button,host,pkg] of [['codex','Codex','skill'],['workbuddy','WorkBuddy','workbuddy']]){
  $(button).onclick=()=>{
    $('title').textContent='下载 '+host+' Skill';
    $('setupfile').textContent='AssetHub-'+host+'-Setup.exe';
    $('instructions').textContent=button==='codex'?'请先安装 CLI。若已在 CLI 安装器中勾选 Codex Skill，无需重复安装。':'请先安装 AssetHub CLI。安装技能后重启 WorkBuddy，在本机新会话中使用。';
    $('download').href='?package='+pkg+'&setup=1';
    $('skillzip').href='?package='+pkg;
    $('confirm').showModal();
  };
}
$('close').onclick=()=>$('confirm').close();
$('confirm').querySelectorAll('a').forEach(a=>a.onclick=()=>$('confirm').close());
async function check(){
  const status=$('status');
  status.className='';
  status.textContent='正在检测…';
  $('check').disabled=true;
  try{
    const r=await fetch('?check=1',{cache:'no-store'});
    const data=await r.json();
    if(!data.ok)throw Error();
    status.className='ok';
    status.textContent='已连接 · 字典 v'+data.dictionary;
  }catch{
    status.className='failed';
    status.textContent='连接失败，请检查服务或重新登录';
  }finally{$('check').disabled=false}
}
$('check').onclick=check;
check();
for(const btn of document.querySelectorAll('[data-copy]')){
  const orig=btn.textContent;
  btn.onclick=async()=>{
    const target=btn.dataset.copy==='prompt'?document.querySelector('.sample'):$(btn.dataset.copy);
    try{
      await navigator.clipboard.writeText(target.textContent.replace(/^“|”$/g,''));
      btn.textContent='已复制';
    }catch{
      const range=document.createRange();range.selectNodeContents(target);
      const sel=window.getSelection();sel.removeAllRanges();sel.addRange(range);
      btn.textContent='请按 Ctrl+C';
    }
    setTimeout(()=>btn.textContent=orig,2000);
  };
}
