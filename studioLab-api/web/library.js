'use strict';
const $=id=>document.getElementById(id), esc=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const colors={黑色:'#2b3035',蓝色:'#5277a0',白色:'#fbfaf5',灰色:'#919696',米色:'#decaab',棕色:'#956445',绿色:'#537a62',红色:'#b44738'}
const tax=JSON.parse($('wardrobe').textContent);
const reverse=m=>new Map(Object.entries(m).flatMap(([k,list])=>list.map(v=>[v,k])));
const category=reverse(tax.categories), baseColor=reverse(tax.colors);
const canon=(k,v)=>tax.aliases[k]?.[v]||v;
const synonyms=new Map(Object.values(tax.aliases).flatMap(m=>Object.entries(m)).map(([a,b])=>[a.toLowerCase(),b.toLowerCase()]));
const extra={细分色:[...baseColor.keys()],...tax.attributes};
const dimensions=['单品','颜色','品类',...Object.keys(extra)];
const fits=(k,kind)=>!kind||(!tax.applies[k]||tax.applies[k].includes(category.get(kind)))&&
  (!['领型','袖长'].includes(k)||!['裤装','裙装'].includes(category.get(kind))||['连体裤','连衣裙'].includes(kind));
const label=row=>[row[2],row[1],row[0],...row.slice(3)].filter(Boolean).join(' · ');
let expanded=new Set();
const vocabulary = {
  场景:'室内 室外 户外 街头 商场 影棚 自然 家居 办公室 海边 街景',
  主体:'人物 男性 女性 多人 单人 腿部 手部 脚部 面部 模特 静物 商品',
  动作:'站立 坐姿 行走 奔跑 蹲姿 转身 平铺',
  构图:'方形 横向 纵向 竖向 横版 竖版 横图 竖图 正方形 横屏 竖屏',
  光色:'明亮 偏暗 偏亮 中等亮度 高亮度 低亮度 冷色调 暖色调 灰色调 中性色调 多色调'
};
const dict = new Map(Object.entries(vocabulary).flatMap(([k,v])=>v.split(' ').map(t=>[t,k])));

for(const [k,values] of Object.entries({...tax.facets,...extra,单品:[...category.keys()],颜色:Object.keys(tax.colors)})){
  for(const v of [...values,...Object.keys(tax.aliases[k]||{})])dict.set(v,k);
}
const design=tax.design;
const extraProduct={"label_brand":"单品品牌","accent":"辅色","palette":"配色","shoe_type":"鞋款","upper_height":"鞋帮高度","fastening":"闭合方式","toe":"鞋头","outsole":"鞋底颜色","upper":"鞋面主色","logo_at":"标识位置","quantity":"展示数量","usage":"适用场景"};
const productMap={...extraProduct,...design.fields,item:'单品',color:'颜色',shade:'细分色',category:'品类',cut:'款式',print_type:'印花类型',print_text:'印花文字',placement:'印花位置',pattern:'图案',neckline:'领型',sleeve:'袖长',fit:'版型',material:'材质',waist:'腰型',length:'裤长'};
const data=[], fields=['商品构成','素材用途','镜头用途','包装状态','包装品牌','商品品牌','全片品牌',"拍摄类型","展示方式","背景类型","辅助道具","商品完整度","人物出现","水印","可见文字","标签校验",...Object.values(extraProduct),'细节部位',...Object.values(design.fields),'款式','印花类型','印花文字','印花位置','品类','单品','颜色',...Object.keys(extra),'风格','季节','方向','场景','景别','拍摄角度','动作','画面色调','主体','适用场合','格式','其他'];
const storeKey='ah-search-v2-'+document.body.dataset.account;
let filters={},clauses=[['','']],media='',query='',saved=[],limit=24,pending=true,failed=false;
const unique=a=>[...new Set(a.filter(Boolean))];
const kinds=()=>[...category.keys()];
const hues=()=>Object.keys(tax.colors);
function prepare(x){
  x.type=x.clip||/^(MP4|MOV|AVI|MKV|WEBM|M4V|MPEG|FLV|WMV)$/.test(x.ext)?'视频':x.tags.includes('图片')||/^(JPE?G|PNG|WEBP|GIF|BMP|TIFF?|AVIF|HEIC)$/.test(x.ext)?'图片':'其他';
  x.title=x.title.trim()||'素材 #'+x.id;
  const map=new Map(x.shots.map(s=>[s.n,s]));
  for(const r of x.links)if(!map.has(r[3]))map.set(r[3],{n:r[3],fields:{}});
  if(!map.size)map.set(1,{n:1,fields:{}});
  const scoped=new Set(x.shots.flatMap(s=>Object.values(s.fields).flat()).concat(x.links.flatMap(r=>[r[0],r[1],...Object.values(r[4]||{})])));
  x.frames=[...map.values()].sort((a,b)=>a.n-b.n).map(s=>{
    const groups=Object.fromEntries(fields.map(k=>[k,[]]));
    const add=(k,v)=>{if(v&&groups[k]&&!groups[k].includes(v))groups[k].push(v)};
    add('格式',x.ext);
    for(const v of x.tags){
      if(v===x.type||v===x.ext||scoped.has(v))continue;
      const k=dict.get(v);
      const name=canon(k,v);
      if(k==='单品')add('品类',category.get(name));
      if(baseColor.has(name)){add('颜色',baseColor.get(name));add('细分色',name);continue}
      add(k==='构图'?'方向':v.endsWith('色调')?'画面色调':k==='光色'?'其他':k||'其他',name);
    }
    for(const [k,arr] of Object.entries(s.fields)){
      for(const v of arr)add(({画面主体:'主体',服装:'单品',配饰:'单品',服装颜色:'颜色'})[k]||k,canon(k,v));
    }
    const people=new Map();
    for(const [raw,tone,p,n,attrs={}] of x.links){
      if(n!==s.n)continue;
      if(!people.has(p))people.set(p,[]);
      const kind=canon('单品',raw), shade=canon('颜色',tone),color=baseColor.get(shade)||shade;
      const item={单品:kind,颜色:color,品类:category.get(kind),...attrs};
      if(baseColor.has(shade))item.细分色=shade;
      for(const [k,v] of Object.entries(item))add(k,v);
      people.get(p).push(item);
      add('单品',kind);add('颜色',color);
    }
    const merchandise=(s.products||[]).map(p=>{
      const attrs={};
      for(const [k,name] of Object.entries(productMap))if(p[k]){attrs[name]=p[k];add(name,p[k]);}
      return attrs;
    });
    if(!groups.商品构成.length)add('商品构成','未确认');
    return {...s,groups,people,merchandise};
  });
  return x;
}
function dress(items,cs){
  if(!cs.length)return true;
  const [row,...rest]=cs;
  return items.some((item,i)=>row.every((v,j)=>!v||item[dimensions[j]]===v)&&dress(items.filter((_,n)=>n!==i),rest));
}
const conditions=()=>clauses.filter(row=>row.some(Boolean));
function matches(x,f=filters,m=media,cs=conditions()){
  if(m&&m!==x.type)return [];
  const idQuery=query.match(/^(?:!list|#)(\d+)$/i);
  if(idQuery&&Number(idQuery[1])!==x.id)return [];
  const words=idQuery?[]:query.toLowerCase().split(/\s+/).map(w=>synonyms.get(w)||w);
  if(!words.every(w=>['#'+x.id,x.title,x.type,x.ext,...x.tags,...x.frames.flatMap(s=>Object.values(s.groups).flat()),...x.links.map(([k,c])=>c+k)].join(' ').toLowerCase().includes(w)))return [];
  return x.frames.filter(s=>Object.entries(f).every(([k,vs])=>!vs.length||vs.some(v=>s.groups[k]?.includes(v)))
    &&(s.merchandise.length
       ? s.merchandise.some(it=>Object.values(productMap).every(k=>!f[k]?.length||f[k].includes(it[k]))&&dress([it],cs))
       : (!cs.length||[...s.people.values()].some(items=>dress(items,cs)))));
}
function select(i,j,list,all){
  return '<select aria-label="'+all+'" onchange="choose('+i+','+j+',this.value)"><option value="">'+all+'</option>'+unique([...list,clauses[i][j]]).map(v=>'<option '+(clauses[i][j]===v?'selected':'')+'>'+esc(v)+'</option>').join('')+'</select>';
}
function choose(i,j,value){
  const row=clauses[i];
  row[j]=value;
  if(j===2&&value&&category.get(row[0])!==value)row[0]='';
  if(j===1&&value&&baseColor.get(row[3])!==value)row[3]='';
  if(j===3&&value)row[1]=baseColor.get(value);
  dimensions.forEach((k,n)=>{if(!fits(k,row[0]))row[n]=''});
  render();
}
function clause(row,i){
  const [kind,color,group]=row;
  const opts=kinds().filter(t=>!group||category.get(t)===group);
  const show=expanded.has(i);
  return '<div class="clause flex"><strong>服饰 '+(i+1)+'</strong>'+select(i,2,Object.keys(tax.categories),'不限品类')+
    select(i,0,opts,'不限单品')+select(i,1,hues(),'不限颜色')+
    '<button class="link" aria-expanded="'+show+'" onclick="expand('+i+')">'+(show?'收起细节':'更多细节')+'</button>'+
    '<button aria-label="移除条件" onclick="removePair('+i+')">×</button></div>'+
    (show?'<div class="attrs">'+Object.entries(extra).filter(([k])=>fits(k,kind)).map(([k,v])=>
      '<label>'+k+select(i,dimensions.indexOf(k),k==='细分色'&&color?tax.colors[color]||[]:v,'不限'+k)+'</label>').join('')+'</div>':'');
}
function expand(i){expanded.has(i)?expanded.delete(i):expanded.add(i);render()}
function toggle(k,v){let a=filters[k]||[];filters[k]=a.includes(v)?a.filter(x=>x!==v):[...a,v];render()}
function reset(draw=true){expanded.clear();filters={};media='';clauses=[['','']];query=$('q').value='';$('saved').value='';$('order').selectedIndex=0;if(draw)render()}
function preset(n){reset(false)
 if(n===1)clauses=[['牛仔裤','黑色']]
 if(n===2)clauses=[['衬衫','白色'],['牛仔裤','蓝色']]
 if(n===3){media='视频';filters={景别:['全身'],动作:['行走']}}
 if(n===4){filters={场景:['室内'],景别:['特写'],单品:unique([...kinds(),...data.flatMap(x=>x.tags)]).filter(v=>/鞋|靴/.test(v))}}
 render()
}
function removePair(i){clauses.splice(i,1);if(!clauses.length)clauses=[['','']];render()}
function button(k,v,n){
  const dot=Object.hasOwn(colors,v)?'<i class="dot" style="background:'+colors[v]+'"></i>':'';
  const label=esc(v);
  return '<button data-key="'+k+'" data-value="'+label+'" class="'+(n===null?'chip':filters[k]?.includes(v)?'on':'')+'" title="'+label+'">'+dot+'<span>'+label+'</span>'+(n===null?' ×':'<em>'+n+'</em>')+'</button>';
}
function art(x,s,detail=false){
  const video=detail&&x.clip;
  const picture=x.clip&&s.seconds!=null?x.thumb+'&frame='+s.n:detail&&x.detail?x.detail:x.thumb;
  const src=video?'<video controls preload="metadata" poster="'+esc(picture)+'" src="'+esc(x.clip)+'#t='+(s.seconds||0)+'"></video>':x.thumb?'<img alt="'+esc(x.title)+'" loading="lazy" src="'+esc(picture)+'">':'暂无预览';
  return '<span class="art">'+src+(detail?'':'<span class="flag">'+(x.type==='视频'?'▶ '+(x.duration?Math.round(x.duration)+' 秒':'视频'):esc(x.ext))+'</span><span class="num">#'+x.id+'</span>')+'</span>';
}
const selectedIds=new Set();
let selectable=[],trashQueue=[],busy=false;
function selectionStatus(){
  const n=selectedIds.size;
  $('allVisible').disabled=pending||failed||!selectable.length||busy;
  $('allVisible').checked=n>0&&n===selectable.length;
  $('allVisible').indeterminate=n>0&&n<selectable.length;
  $('trash').disabled=!n||busy;
  $('trash').textContent=n?'批量删除 ('+n+')':'批量删除';
  document.querySelectorAll('.pick input').forEach(box=>{
    box.checked=selectedIds.has(+box.value);
    box.closest('.entry').classList.toggle('chosen',box.checked);
  });
}
$('grid').addEventListener('change',e=>{
  if(!e.target.matches('.pick input'))return;
  const id=+e.target.value;
  if(e.target.checked)selectedIds.add(id);else selectedIds.delete(id);
  selectionStatus();
});
$('allVisible').onchange=e=>{
  selectedIds.clear();
  if(e.target.checked)selectable.forEach(id=>selectedIds.add(id));
  selectionStatus();
};
$('trash').onclick=()=>{
  if(!selectedIds.size||busy)return;
  trashQueue=[...selectedIds];
  $('trashInfo').textContent='已选中 '+trashQueue.length+' 份素材，请核对标题与编号。';
  $('trashList').innerHTML=data.filter(x=>selectedIds.has(x.id)).map(x=>'<li>#'+x.id+'　'+esc(x.title)+'</li>').join('');
  $('confirmTrash').showModal();
};
$('cancelTrash').onclick=()=>$('confirmTrash').close();
$('confirmTrash').oncancel=e=>{if(busy)e.preventDefault()};
$('commitTrash').onclick=async()=>{
  if(busy||!trashQueue.length||!$('confirmTrash').open)return;
  busy=true;
  $('commitTrash').disabled=$('cancelTrash').disabled=true;
  let count=0,sync=true,interrupted=false;
  try{
    for(let i=0;i<trashQueue.length;i+=100){
      $('commitTrash').textContent='正在删除…';
      const form=new FormData($('token'));
      form.set('trash_ids',JSON.stringify(trashQueue.slice(i,i+100)));
      form.set('confirmation','trash');
      const r=await fetch('/catalog',{method:'POST',headers:{'X-AssetHub':'confirm-trash'},body:form});
      const result=await r.json();
      if(!r.ok||!Array.isArray(result.deleted))throw Error();
      count+=result.deleted.length;
      sync=sync&&result.synced;
      for(const id of result.deleted){
        const idx=data.findIndex(x=>x.id===id);
        if(idx>=0)data.splice(idx,1);
      }
    }
  }catch{interrupted=true}
  $('trashResult').textContent='已移入回收站 '+count+' 份。'+(interrupted?'请求未完成，请刷新核对状态。':count<trashQueue.length?'部分素材权限或状态已改变，未处理。':'')+(sync?'':'向量索引将在后台同步。');
  busy=false;selectedIds.clear();trashQueue=[];
  $('commitTrash').disabled=$('cancelTrash').disabled=false;
  $('commitTrash').textContent='确认删除';
  $('confirmTrash').close();render();
};
function render(){
  const closed=[...document.querySelectorAll('#facets details:not([open])')].map(d=>d.dataset.key);
  $('facets').innerHTML=fields.map(k=>{
    const vals=unique([...(k==='素材用途'?tax.facets[k]:[]),...data.flatMap(x=>x.frames.flatMap(s=>s.groups[k])),...(filters[k]||[])]);
    if(!vals.length)return '';
    return '<details data-key="'+k+'" '+(closed.includes(k)?'':'open')+'><summary>'+k+'</summary><div class="opts">'+vals.map(v=>button(k,v,data.filter(x=>matches(x,{...filters,[k]:[v]}).length).length)).join('')+'</div></details>';
  }).join('')+'<p class="muted">同组任选，跨组同时满足。数量随其他条件联动。</p>';
  $('pairs').innerHTML=clauses.map(clause).join('');
  $('add').disabled=clauses.length>=4;
  $('tabs').innerHTML=['','图片','视频'].map(m=>'<button data-media="'+m+'" class="'+(media===m?'on':'')+'">'+(m||'全部')+' '+data.filter(x=>matches(x,filters,m).length).length+'</button>').join('');
  let list=data.map(x=>[x,matches(x)]).filter(([,hits])=>hits.length);
  const sort=$('order').selectedIndex;
  list.sort(([a],[b])=>sort===2?b.duration-a.duration:sort===1?a.id-b.id:b.id-a.id);
  $('count').textContent=list.length+' 份素材'+(pending?' · 加载中':'');
  const chips=Object.entries(filters).flatMap(([k,vs])=>vs.map(v=>button(k,v,null)));
  clauses.forEach((row,i)=>{if(row.some(Boolean))chips.push('<button class="chip" onclick="removePair('+i+')">'+esc(label(row))+' ×</button>')});
  $('chips').innerHTML=chips.join('')+(chips.length||media||query?'<button class="link" onclick="reset()">清空全部</button>':'');
  const excluded=conditions().length?data.filter(x=>!matches(x).length&&matches(x,filters,media,[]).length&&conditions().every(pair=>pair.every(v=>!v||x.tags.includes(v)))):[];
  $('notice').innerHTML=failed?'<p class="warn">加载不完整，请刷新或重新登录。</p>':excluded.length?'<p class="warn">'+excluded.length+' 份素材有相关标签，但缺少符合条件的同人同帧关联。<button class="link" onclick="show('+excluded[0].id+')">查看原因 ↗</button></p>':'';
  selectable=list.filter(([x])=>x.deletable).map(([x])=>x.id);
  const current=new Set(selectable);
  for(const id of selectedIds)if(!current.has(id))selectedIds.delete(id);
  $('grid').innerHTML=list.slice(0,limit).map(([x,hits])=>{
    const s=hits[0],tags=unique([...s.groups.商品构成,...s.groups.颜色,...s.groups.款式,...s.groups.印花文字,...s.groups.素材用途,...s.groups.单品,...s.groups.场景,...s.groups.景别,...s.groups.风格,...s.groups.其他,...s.groups.画面色调]);
    const pick=x.deletable?'<label class="pick"><input type="checkbox" aria-label="选择素材 #'+x.id+'" value="'+x.id+'"></label>':'';
    return '<div class="entry">'+pick+'<button class="card" data-id="'+x.id+'">'+art(x,s)+'<span class="caption"><b>'+esc(x.title)+'</b><small>'+esc([x.type,...s.groups.方向,x.source,x.type==='视频'&&x.shots.length?hits.length+' 帧命中':''].filter(Boolean).join(' · '))+'</small>'+conditions().map(row=>'<span class="tag match">'+esc(label(row))+'</span>').join('')+tags.slice(0,4).map(v=>'<span class="tag">'+esc(v)+'</span>').join('')+'</span></button></div>';
  }).join('')||'<div class="empty">'+(pending?'正在加载…':'没有符合条件的素材 <button class="link" onclick="reset()">清空全部</button>')+'</div>';
  selectionStatus();
  $('more').hidden=list.length<=limit;
}

function modal(title,html){
  $('heading').textContent=title;
  $('body').innerHTML=html;
  if(!$('dlg').open)$('dlg').showModal();
  $('dlg').scrollTop=0;
}
function dictionary(){
  const sections={'服饰品类':tax.categories,'主色与细分色':tax.colors,'服饰细节':tax.attributes,'商品结构与细节':design.options,'画面与风格':tax.facets};
  modal('服饰标签字典 · v'+tax.version,'<p class="muted">材质仅指可见外观。左侧按画面筛选，精确匹配按单件服饰筛选。</p>'+
    Object.entries(sections).map(([name,map])=>'<h3>'+name+'</h3>'+Object.entries(map).map(([k,v])=>'<div class="line"><b>'+esc(k)+'</b><span>'+esc(v.join('、')||'—')+'</span></div>').join('')).join(''));
}
function help(){
  modal('筛选规则','<h3>先查标签，再精确匹配</h3><p>搜索“黑色 牛仔裤”可以找到同时带有这两个词的素材。选择服饰条件“牛仔裤 + 黑色”，只会命中颜色明确属于这条裤子的素材。</p><h3>多件服饰</h3><p>每行匹配一件不同的服饰，所有行必须属于同一个人、同一关键帧。画面色调独立筛选。</p><h3>视频</h3><p>仅检索抽样关键帧，每个视频只计一次。时间指向预览视频的采样点。历史素材可手动补充关联。</p><p>保存的筛选仅在本浏览器当前账号下可用。</p>');
}
function designKey(p){
  const plain=p.print_type==='无印花';
  const required=plain?design.plain[p.item]:design.printed;
  if(!Array.isArray(required)||(plain&&(p.print_text||p.pattern&&p.pattern!=='纯色')))return null;
  const vals=[];
  for(const k of required){
    let v=p[k]?.trim();
    if(!v||['其他','未知','不详','无','none','unknown','n/a','-'].includes(v.toLowerCase()))return null;
    if(design.fields[k]&&!design.options[design.fields[k]].includes(v))return null;
    vals.push(k==='print_text'?v.replace(/\s+/g,' ').toUpperCase():v);
  }
  return JSON.stringify(vals);
}
function strictPieces(x,p,index){
  const key=designKey(p),clues=Object.keys(x.clues||{}).filter(k=>design.sources.includes(x.clues[k]));
  const method=p.print_type==='无印花'?'款式结构':'印花与款式';
  let reason=!key?'关键属性不足，未自动关联':!clues.length?'没有明确的来源线索':'';
  const hits=[];
  if(!reason)for(const y of data){
    if(y.id===x.id||!clues.some(k=>y.clues?.[k]))continue;
    const products=y.frames.flatMap(f=>f.products||[]);
    const matches=products.filter(q=>key===designKey(q)&&design.optional.every(k=>!p[k]||!q[k]||p[k]===q[k]));
    if(matches.length)hits.push({y,colors:unique(matches.map(q=>q.shade||q.color)),multi:products.length>1});
  }
  hits.sort((a,b)=>Number(a.multi)-Number(b.multi)||a.y.id-b.y.id);
  if(!reason&&!hits.length)reason='同一来源下没有满足全部条件的其他图片';
  const heading='严格同款 · '+hits.length+' 张';
  const details=reason||('按共同来源及'+method+'匹配，包含其他颜色。请核对预览。');
  return '<details class="style-match" '+(index===0?'open':'')+'><summary>'+heading+'</summary><small>'+esc(details)+(pending?'（列表加载中）':'')+'</small><div class="pieces">'+hits.map(({y,colors,multi})=>
    '<button type="button" onclick="show('+Number(y.id)+')"><img loading="lazy" src="'+esc(y.thumb)+'" alt="">#'+Number(y.id)+' '+esc(colors.join('、'))+(multi?' · 合照':'')+'</button>').join('')+'</div></details>';
}
function show(id,n){
  const x=data.find(d=>d.id===id), hits=matches(x);
  const s=x.frames.find(f=>f.n===n)||hits[0]||x.frames[0];
  const index=x.type==='视频'&&x.shots.length?'<div class="flex">'+x.frames.map(f=>'<button class="'+(s===f?'dark':'')+'" onclick="show('+id+','+f.n+')">'+(f.seconds!=null?'<img loading="lazy" style="display:block;width:92px;height:84px;object-fit:contain" alt="" src="'+esc(x.thumb+'&frame='+f.n)+'">':'')+'帧 '+f.n+(f.seconds!=null?' · '+f.seconds+' 秒':'')+(hits.includes(f)?' ✓':'')+'</button>').join('')+'</div>':'';
  let info='<p class="muted">'+x.source+' · '+(!hits.includes(s)?'当前帧没有满足全部条件的同人服饰关联':conditions().length?(s.merchandise.length?'命中独立商品':'命中同一人物的服饰组合'):'当前素材标签')+'</p>';
  for(const [p,items] of s.people){
    info+='<h3>人物 '+p+(conditions().length&&dress(items,conditions())?' · 匹配':'')+'</h3>'+items.map(it=>'<div class="line"><span>'+esc(it.单品)+'</span><b>'+esc([it.颜色||'颜色未确认',...Object.keys(extra).map(k=>it[k])].filter(Boolean).join(' · '))+'</b></div>').join('');
  }
  if(s.merchandise.length){
    info+='<h3>独立商品 · '+s.merchandise.length+' 件</h3>';
    for(const [idx,it] of s.merchandise.entries())info+='<div class="line"><span>'+esc([it.细分色||it.颜色,it.单品].filter(Boolean).join(' '))+'</span><b>'+esc([...Object.values(extraProduct).map(k=>it[k]),it.款式,...Object.values(design.fields).map(k=>it[k]),it.印花类型,it.印花文字,it.印花位置].filter(Boolean).join(' · '))+'</b></div>'+strictPieces(x,s.products[idx],idx);
  }
  if(!s.people.size&&!s.merchandise.length)info+='<p class="muted">该画面未提取单品或穿搭对象。</p>';
  info+=fields.filter(k=>s.groups[k].length).map(k=>'<div class="line"><span>'+k+'</span><div>'+s.groups[k].map(v=>button(k,v,'↗')).join('')+'</div></div>').join('');
  const keys=Object.keys(x.clues||{});
  if(keys.length){
    const related=data.filter(y=>y.id!==id&&keys.some(k=>y.clues?.[k]));
    if(related.length)info+='<details><summary>来源关联候选 · '+related.length+' 份</summary><p>依据清单、文件编号或明确的拍摄目录。可能包含其他款式和品类。</p><div class="flex">'+related.map(y=>
      '<button onclick="show('+Number(y.id)+')">#'+Number(y.id)+' '+esc(y.title)+' · '+esc(x.clues[keys.find(k=>y.clues?.[k])])+'</button>').join('')+'</div></details>';
  }
  const edit=x.edit&&x.tags.length?'<details><summary>校对服饰与细节</summary><form id="links"><div id="rows"></div><div class="flex editrow"><button type="button" id="append">添加关联</button><button class="dark">保存关联</button><small role="status"></small></div></form></details>':'';
  if(x.edit)info+='<details id="ingest-history"><summary>入库日志</summary><div class="muted">加载中…</div></details>';
  modal('#'+id+'　'+x.title,index+art(x,s,true)+info+edit+(x.state==='failed'&&x.edit?'<button onclick="retryAsset('+id+')">重试分析</button>':'')+'<p><a class="link" href="/api/v1/assets/'+id+'/path" target="_blank">共享原件地址 ↗</a> · <a class="link" href="/api/v1/assets/'+id+'/download" download>下载原件</a></p>');
  const history=document.getElementById('ingest-history');
  if(history)history.ontoggle=async()=>{
    if(!history.open||history.dataset.loaded)return;
    const box=history.querySelector('div');
    try{
      const r=await fetch('/catalog?events='+id);
      if(!r.ok)throw Error();
      const {events}=await r.json();
      const names={admission:'预检',decision:'审核决定',model:'模型调用',review_cache:'分析缓存',admission_decode:'商品解析',analysis:'入库分析',source_check:'原件检查',labels:'标签统计',completeness:'完整性',index:'向量索引',qdrant:'向量写入',resource_write:'标签写入',color_check:'颜色校验',reanalysis:'重新分析',sampling:'关键帧采样',scene_decode:'镜头解析',preview_digest:'预览校验',commit:'入库更新'};
      box.innerHTML=events.length?events.map(e=>'<details><summary>'+esc(new Date(e.at).toLocaleString()+' · '+(names[e.stage]||e.stage)+' · '+e.status+' · '+e.ms+' ms')+'</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+esc(JSON.stringify(e,null,2))+'</pre></details>').join(''):'暂无运行记录';
      history.dataset.loaded='1';
    }catch{box.textContent='暂时无法读取日志，请重新展开重试。'}
  };
  if(!edit)return;
  function add([kind,color,person,shot,attrs={}]){
    attrs={...attrs};
    const pick=(k,v)=>'<select '+(k==='单品'?'required':'')+' aria-label="'+k+'"><option value="">'+(k==='单品'?'选择单品':'颜色未知')+'</option>'+x.tags.filter(t=>t===v||(k==='单品'?category.has(canon(k,t)):hues().includes(canon(k,t))||baseColor.has(canon(k,t)))).map(t=>'<option '+(t===v?'selected':'')+'>'+esc(t)+'</option>').join('')+'</select>';
    const number=(k,v)=>'<label>'+k+' <input required type="number" min="1" max="999" value="'+v+'"></label>';
    $('rows').insertAdjacentHTML('beforeend','<div class="flex editrow">'+pick('单品',kind)+pick('颜色',color)+number('人物',person)+number('帧',shot)+'<button type="button">×</button></div>');
    const row=$('rows').lastElementChild;
    const [unit,tone]=row.querySelectorAll('select');
    const sub=document.createElement('div');
    sub.className='attrs';
    row.append(sub);
    function redraw(){
      const kind=canon('单品',unit.value), color=canon('颜色',tone.value);
      sub.innerHTML=Object.entries(extra).filter(([k])=>fits(k,kind)).map(([k,vs])=>{
        const choices=k==='细分色'?tax.colors[color]||[]:vs;
        if(!choices.length)return '';
        return '<label>'+k+'<select data-attr="'+k+'"><option value="">未确认</option>'+choices.map(v=>'<option '+(attrs[k]===v?'selected':'')+'>'+esc(v)+'</option>').join('')+'</select></label>';
      }).join('');
    }
    sub.onchange=e=>attrs[e.target.dataset.attr]=e.target.value;
    unit.onchange=tone.onchange=redraw;
    row.querySelector('button').onclick=()=>row.remove();
    redraw();
  }
  x.links.forEach(add);
  $('append').onclick=()=>add(['','',1,s.n]);
  $('links').onsubmit=async e=>{
    e.preventDefault();
    const form=e.currentTarget,status=form.querySelector('small');
    const rows=[...$('rows').children].map(row=>{
      const values=[...row.querySelectorAll('select:not([data-attr]),input')].map(el=>el.type==='number'?Number(el.value):el.value);
      const attrs=Object.fromEntries([...row.querySelectorAll('[data-attr]')].filter(el=>el.value).map(el=>[el.dataset.attr,el.value]));
      if(Object.keys(attrs).length)values.push(attrs);
      return values;
    });
    const body=new FormData($('token'));
    body.set('id',id);body.set('rows',JSON.stringify(rows));
    status.textContent='保存中…';
    try{
      const r=await fetch('/catalog',{method:'POST',headers:{'X-AssetHub':'relations'},body});
      const result=await r.json();
      if(!r.ok||!Array.isArray(result.rows))throw Error();
      x.links=result.rows;x.source='人工校对';prepare(x);render();
      if(form.isConnected)show(id,s.n);
    }catch{status.textContent='保存失败，请刷新后重试'}
  };
}
document.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(!b)return;
  if(b.dataset.key){$('dlg').close();toggle(b.dataset.key,b.dataset.value)}
  if(b.dataset.id)show(+b.dataset.id);
  if('media' in b.dataset){media=b.dataset.media;render()}
});
$('dlg').onclose=()=>{$('body').textContent=''};
$('more').onclick=()=>{limit+=24;render()};
function hydrate(){ $('saved').innerHTML='<option value="">我的筛选</option>'+saved.map((s,i)=>'<option value="'+i+'">'+esc(s.name)+'</option>').join('') }
function save(){let name=prompt('保存当前筛选为');if(!name?.trim())return;saved=saved.filter(x=>x.name!==name);saved.push({name,filters:structuredClone(filters),clauses:structuredClone(clauses),media,query});hydrate();$('saved').value=saved.length-1;try{localStorage.setItem(storeKey,JSON.stringify(saved))}catch{alert('浏览器未开放本地存储，本次页面内可用。')}}
$('saved').onchange=e=>{if(e.target.value==='')return;let x=structuredClone(saved[+e.target.value]);filters={};
 for(const [k,values] of Object.entries(x.filters))filters[k]=values.map(v=>canon(k,v));
 clauses=x.clauses.map(row=>{row[0]=canon('单品',row[0]);row[1]=canon('颜色',row[1]);if(baseColor.has(row[1])){row[3]=row[1];row[1]=baseColor.get(row[1])}return row});media=x.media;query=$('q').value=x.query;render()}
$('q').oninput=e=>{query=e.target.value.trim();render()};$('order').onchange=render
try{saved=JSON.parse(localStorage.getItem(storeKey))||[]}catch{}
hydrate();render();
(async()=>{
  try{
    let offset=0;
    while(offset!==null){
      const r=await fetch('/catalog?offset='+offset);
      if(!r.ok)throw Error();
      const page=await r.json();
      for(const x of page.items)data.push(prepare(x));
      offset=page.next;
      if(offset!==null)render();
    }
  }catch{failed=true}
  pending=false;render();
})();
