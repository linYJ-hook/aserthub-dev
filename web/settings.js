'use strict';
const $=id=>document.getElementById(id);
const schedules=[[0,'手动'],[15,'每 15 分钟'],[30,'每 30 分钟'],[60,'每小时'],[360,'每 6 小时'],[1440,'每 24 小时']];
function frequencies(select,current=0){
  for(const [value,label] of schedules)select.add(new Option(label,value,false,value===current));
}
function message(text,error=false){
  $('message').textContent=text;
  $('message').classList.toggle('error',error);
}
async function request(op,data={}){
  const response=await fetch('/imports',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op,...data})});
  if(!response.ok)throw Error('后台暂不可用，请检查服务。');
  const result=await response.json();
  if(result.error)throw Error(result.error);
  return result;
}
async function run(button,action){
  button.disabled=true;
  message('正在处理…');
  try{await action()}catch(error){message(error.message,true)}
  finally{button.disabled=false}
}
function confirmSchedule(minutes){
  return !minutes||confirm('按所选频率自动扫描并入库。启用百炼时将发送预览和关键帧并产生费用，确认开启？');
}
async function list(check=false){
  const {directories}=await request('directories',{check});
  const rows=$('rows');
  rows.replaceChildren();
  if(!directories.length)rows.textContent='暂无素材目录';
  for(const entry of directories){
    const row=document.createElement('div');
    row.className='entry row';
    const info=document.createElement('div');
    info.className='grow';
    const name=document.createElement('b');
    name.textContent=entry.path;
    const details=document.createElement('small');
    const status=entry.enabled?'已启用':'已停用';
    const next=entry.minutes&&entry.enabled?' · 下次扫描 '+new Date(entry.due*1000).toLocaleString():'';
    const online=check?(entry.online?' · 可读取':' · 离线或无权限'):'';
    details.textContent=status+online+' · '+entry.assets+' 份素材'+next+(entry.error?' · '+entry.error:'');
    info.append(name,details);
    const select=document.createElement('select');
    select.ariaLabel='扫描频率 '+entry.path;
    frequencies(select,entry.minutes);
    select.disabled=!entry.enabled;
    const toggle=document.createElement('button');
    toggle.textContent=entry.enabled?'停用':'启用';
    function configure(button,enabled){
      const minutes=Number(select.value);
      if(enabled&&!confirmSchedule(minutes)){select.value=entry.minutes;return}
      run(button,async()=>{
        await request('configure',{storage:entry.id,minutes,enabled,confirmed:true});
        await list();
        message('目录设置已保存');
      });
    }
    select.onchange=()=>configure(select,true);
    toggle.onclick=()=>configure(toggle,!entry.enabled);
    row.append(info,select,toggle);
    if(entry.enabled){
      const link=document.createElement('a');
      link.href='/imports?storage='+entry.id;
      link.textContent='扫描入库 →';
      row.append(link);
    }
    rows.append(row);
  }
}
async function init(){
  document.querySelector('nav a[href="'+location.pathname+'"]').setAttribute('aria-current','page');
  if(location.pathname==='/directories'){
    $('folders').hidden=false;
    frequencies($('frequency'));
    $('check').onclick=()=>run($('check'),async()=>{await list(true);message('连接检查完成')});
    $('add').onsubmit=e=>{
      e.preventDefault();
      const minutes=Number($('frequency').value);
      if(!confirmSchedule(minutes))return;
      run(e.submitter,async()=>{
        await request('add',{path:$('path').value,minutes,confirmed:true});
        $('add').reset();
        await list();
        message('已添加目录，可进入扫描入库查看预检结果。');
      });
    };
    await list();
    return;
  }
  document.title='系统设置 · AssetHub';
  $('analysis').hidden=false;
  const form=$('settings');
  function update(){
    const cloud=form.elements.mode.value==='bailian';
    $('consentRow').hidden=!cloud;
    $('consent').required=cloud;
  }
  function fill(settings){
    form.elements.mode.value=settings.mode;
    for(const field of ['region','day','month','importer','index','rpm'])$(field).value=settings[field];
    $('analysisLimit').value=settings.analysis;
    $('key').value='';
    $('key').placeholder=settings.has_key?'已配置，留空保留':'输入百炼 API Key';
    $('consent').checked=settings.consent;
    update();
  }
  fill(await request('settings'));
  $('save').disabled=false;
  form.onchange=update;
  form.onsubmit=e=>{
    e.preventDefault();
    run($('save'),async()=>{
      const data=await request('save_settings',{mode:form.elements.mode.value,region:$('region').value,
        importer:Number($('importer').value),analysis:Number($('analysisLimit').value),
        index:Number($('index').value),rpm:Number($('rpm').value),
        day:Number($('day').value),month:Number($('month').value),key:$('key').value,consent:$('consent').checked});
      fill(data);
      message('已保存，下一个任务将使用新设置。');
      window.scrollTo(0,0);
    });
  };
}
init().catch(error=>message(error.message,true));
