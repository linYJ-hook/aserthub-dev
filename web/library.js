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
const extraProduct={model_number:"商品型号","label_brand":"单品品牌","accent":"辅色","palette":"配色","shoe_type":"鞋款","upper_height":"鞋帮高度","fastening":"闭合方式","toe":"鞋头","outsole":"鞋底颜色","upper":"鞋面主色","logo_at":"标识位置","quantity":"展示数量","usage":"适用场景"};
const productMap={...extraProduct,...design.fields,item:'单品',color:'颜色',shade:'细分色',category:'品类',style_family:'款式',print_type:'印花类型',print_text:'印花文字',placement:'印花位置',pattern:'图案',neckline:'领型',sleeve:'袖长',fit:'版型',material:'材质',waist:'腰型',length:'裤长'};
const data=[], fields=['商品构成','素材用途','镜头用途','包装状态','包装品牌','商品品牌','全片品牌',"拍摄类型","展示方式","背景类型","辅助道具","商品完整度","人物出现","水印","可见文字","标签校验",...Object.values(extraProduct),'细节部位',...Object.values(design.fields),'款式','印花类型','印花文字','印花位置','品类','单品','颜色',...Object.keys(extra),'风格','季节','方向','场景','景别','拍摄角度','动作','画面色调','主体','适用场合','格式','其他'];
let filters={},clauses=[['','']],media='',query='',pending=true,failed=false;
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
    const attributes=p=>{
      const attrs={};
      for(const [k,name] of Object.entries(productMap))if(p[k]){attrs[name]=p[k];add(name,p[k]);}
      return attrs;
    };
    const merchandise=(s.products||[]).map(attributes);
    const components=(s.products||[]).map(p=>(p.components||[]).map(attributes));
    const searchable=[...merchandise,...components.flat()];
    if(!groups.商品构成.length)add('商品构成','未确认');
    return {...s,groups,people,merchandise,components,searchable};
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
  if(!words.every(w=>['#'+x.id,x.title,x.type,x.ext,...x.tags,...x.frames.flatMap(s=>Object.values(s.groups).flat()),...x.shots.flatMap(s=>(s.products||[]).flatMap(p=>[p,...(p.components||[])]).map(p=>p.cut)),...x.links.map(([k,c])=>c+k)].join(' ').toLowerCase().includes(w)))return [];
  return x.frames.filter(s=>Object.entries(f).every(([k,vs])=>!vs.length||vs.some(v=>s.groups[k]?.includes(v)))
    &&(s.merchandise.length
       ? s.searchable.some(it=>Object.values(productMap).every(k=>!f[k]?.length||f[k].includes(it[k]))&&dress([it],cs))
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
  const count=row.slice(3).filter(Boolean).length;
  const field=(j,values,name)=>'<label>'+name+select(i,j,values,'不限'+name)+'</label>';
  return '<div class="garment-fields">'+field(2,Object.keys(tax.categories),'品类')+
    field(0,opts,'单品')+field(1,hues(),'颜色')+
    '<div class="garment-actions"><button class="detail-toggle" aria-expanded="'+show+'" onclick="expand('+i+')">'+
    (show?'收起细节':'更多细节')+(count?' · '+count:'')+'</button>'+
    (row.some(Boolean)||clauses.length>1?'<button class="link" onclick="removePair('+i+')">'+(clauses.length>1?'移除':'清空')+'</button>':'')+'</div></div>'+
    (show?'<div class="attrs">'+Object.entries(extra).filter(([k])=>fits(k,kind)).map(([k,v])=>
      '<label>'+k+select(i,dimensions.indexOf(k),k==='细分色'&&color?tax.colors[color]||[]:v,'不限'+k)+'</label>').join('')+'</div>':'');
}
function expand(i){
  expanded.has(i)?expanded.delete(i):expanded.add(i);
  $('pairs').innerHTML=clauses.map(clause).join('');
  $('pairs').querySelectorAll('.detail-toggle')[i].focus({preventScroll:true});
}
function toggle(k,v){let a=filters[k]||[];filters[k]=a.includes(v)?a.filter(x=>x!==v):[...a,v];render()}
function reset(draw=true){clearTax();expanded.clear();filters={};media='';clauses=[['','']];query=$('q').value='';$('order').selectedIndex=0;if(draw)render()}
function preset(n){reset(false)
 if(n===1)clauses=[['牛仔裤','黑色']]
 if(n===2)clauses=[['衬衫','白色'],['牛仔裤','蓝色']]
 if(n===3){media='视频';filters={景别:['全身'],动作:['行走']}}
 if(n===4){filters={场景:['室内'],景别:['特写'],单品:unique([...kinds(),...Object.keys(facetCounts.单品||{})]).filter(v=>/鞋|靴/.test(v))}}
 render()
}
function removePair(i){expanded.clear();clauses.splice(i,1);if(!clauses.length)clauses=[['','']];render()}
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
  $('trash').disabled=!n||busy||pending||failed;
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
let pageCounts={}, facetCounts={}, generation=0, controller;
const relatedItems=new Map();
async function render(append=false){
  const more=append===true;
  const offset=more?data.length:0;
  const current=++generation;
  controller?.abort();
  controller=new AbortController();
  pending=true;
  $('more').disabled=true;
  $('trash').disabled=$('allVisible').disabled=true;
  $('count').textContent='加载中…';
  $('pairs').innerHTML=clauses.map(clause).join('');
  const body={
    query:query.toLowerCase().split(/\s+/).map(w=>synonyms.get(w)||w).join(' '),
    filters, media, offset, order:$('order').selectedIndex,
    clauses:conditions().map(row=>Object.fromEntries(row.flatMap((v,i)=>v?[[dimensions[i],v]]:[])))
  };
  try{
    const response=await fetch('/browse',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:controller.signal});
    if(!response.ok)throw Error();
    const page=await response.json();
    if(current!==generation)return;
    if(!more){
      data.length=0;
      facetCounts=page.facets;
      relatedItems.clear();
    }
    pageCounts=page.counts;
    const existing=new Set(data.map(x=>x.id));
    for(const item of page.items)if(!existing.has(item.id))data.push(prepare(item));
    failed=false;
  }catch(error){
    if(current!==generation)return;
    failed=true;
  }
  pending=false;
  $('more').disabled=false;
  draw();
}
function draw(){
  const closed=[...document.querySelectorAll('#facets details:not([open])')].map(d=>d.dataset.key);
  $('facets').innerHTML=fields.map(k=>{
    const vals=unique([...(k==='素材用途'?tax.facets[k]:[]),...Object.keys(facetCounts[k]||{}),...(filters[k]||[])]);
    if(!vals.length)return '';
    return '<details data-key="'+k+'" '+(closed.includes(k)?'':'open')+'><summary>'+k+'</summary><div class="opts">'+vals.map(v=>button(k,v,facetCounts[k]?.[v]||0)).join('')+'</div></details>';
  }).join('')+'<p class="muted">同组任选，跨组同时满足。数量随其他条件联动。</p>';
  $('pairs').innerHTML=clauses.map(clause).join('');
  $('tabs').innerHTML=['','图片','视频'].map(m=>'<button data-media="'+m+'" class="'+(media===m?'on':'')+'">'+(m||'全部')+' '+(pageCounts[m]||0)+'</button>').join('');
  let list=data.map(x=>{const hits=matches(x);return [x,hits.length?hits:x.frames]});
  $('count').textContent=(pageCounts[media]||0)+' 份素材'+(pending?' · 加载中':'');
  const chips=Object.entries(filters).flatMap(([k,vs])=>vs.map(v=>button(k,v,null)));
  clauses.forEach((row,i)=>{if(row.some(Boolean))chips.push('<button class="chip" onclick="removePair('+i+')">'+esc(label(row))+' ×</button>')});
  $('chips').innerHTML=chips.join('')+(chips.length||media||query?'<button class="link" onclick="reset()">清空全部</button>':'');
  const excluded=conditions().length?data.filter(x=>!matches(x).length&&matches(x,filters,media,[]).length&&conditions().every(pair=>pair.every(v=>!v||x.tags.includes(v)))):[];
  $('notice').innerHTML=failed?'<p class="warn">加载不完整，请刷新后重试。</p>':excluded.length?'<p class="warn">'+excluded.length+' 份素材有相关标签，但缺少符合条件的同人同帧关联。<button class="link" onclick="show('+excluded[0].id+')">查看原因 ↗</button></p>':'';
  selectable=list.filter(([x])=>x.deletable).map(([x])=>x.id);
  const current=new Set(selectable);
  for(const id of selectedIds)if(!current.has(id))selectedIds.delete(id);
  $('grid').innerHTML=list.map(([x,hits])=>{
    const s=hits[0],tags=unique([...s.groups.商品构成,...s.groups.颜色,...s.groups.款式,...s.groups.印花文字,...s.groups.素材用途,...s.groups.单品,...s.groups.场景,...s.groups.景别,...s.groups.风格,...s.groups.其他,...s.groups.画面色调]);
    const pick=x.deletable?'<label class="pick"><input type="checkbox" aria-label="选择素材 #'+x.id+'" value="'+x.id+'"></label>':'';
    return '<div class="entry">'+pick+'<button class="card" data-id="'+x.id+'">'+art(x,s)+'<span class="caption"><b>'+esc(x.title)+'</b><small>'+esc([x.type,...s.groups.方向,x.source,x.type==='视频'&&x.shots.length?hits.length+' 帧命中':''].filter(Boolean).join(' · '))+'</small>'+conditions().map(row=>'<span class="tag match">'+esc(label(row))+'</span>').join('')+tags.slice(0,4).map(v=>'<span class="tag">'+esc(v)+'</span>').join('')+'</span></button></div>';
  }).join('')||'<div class="empty">'+(pending?'正在加载…':'没有符合条件的素材 <button class="link" onclick="reset()">清空全部</button>')+'</div>';
  selectionStatus();
  $('more').hidden=data.length>=(pageCounts[media]||0);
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
function strictPieces(x,n,index){
  const hits=[];
  for(const y of relatedItems.get(x.id)||[]){
    const products=y.shots.flatMap(f=>f.products||[]);
    const matches=(y.strict_matches?.[n+'/'+index]||[]).map(j=>products[j]);
    if(matches.length)hits.push({y,colors:unique(matches.map(q=>q.shade||q.color)),multi:products.length>1});
  }
  hits.sort((a,b)=>Number(a.multi)-Number(b.multi)||a.y.id-b.y.id);
  if(!hits.length)return '';
  return '<details class="style-match" '+(index===0?'open':'')+'><summary>同款图片 · '+hits.length+' 张</summary><div class="pieces">'+hits.map(({y,colors,multi})=>
    '<button type="button" onclick="show('+Number(y.id)+')"><img loading="lazy" src="'+esc(y.thumb)+'" alt="">#'+Number(y.id)+' '+esc(colors.join('、'))+(multi?' · 合照':'')+'</button>').join('')+'</div></details>';
}
const reasonLabels={
  invalid_enum:'未匹配到字典选项',invalid_text:'格式不符合要求',not_applicable:'不适用于该品类',
  not_visible:'未见清晰证据',unrecognized:'已露出但无法辨认',conflict:'属性互相冲突'
};
function qualityNotes(reasons,record={}){
  const issues=Object.entries(reasons||{}).filter(([key])=>!record[key]);
  if(!issues.length)return '';
  return '<div class="missing"><strong>待核对</strong>'+issues.map(([k,r])=>
    '<span>'+esc(productMap[k]||k)+' · '+esc(reasonLabels[r]||r)+(record.rejected_values?.[k]?'（原值 '+esc(record.rejected_values[k])+'）':'')+'</span>').join('')+'</div>';
}
function productDetails(p,heading){
  const detail=p.taxonomy_detail||{},values=detail.values||[];
  const status=p.classification_status;
  const badge={classified:'已匹配细类',parent:'仅匹配父级',pending:'待分类'}[status]||'历史记录';
  const explanations={
    ambiguous:'候选分类不唯一或缺少区分依据',conflict:'分类依据有冲突，未强行细分',
    snapshot_unavailable:'未加载官方字典',unmapped:'没有匹配的受控分类',local_parent:'仅确认本地品类',
    non_apparel_or_unknown_set:'套装整体未分类，请查看组件',parent:'缺少区分子类的依据'
  };
  const evidence=(detail.evidence||[]).map(k=>{
    const option=values.find(v=>v.field===k);
    return (productMap[k]||option?.name||'款式')+' · '+(p[k]||option?.value||p.raw_item);
  });
  const hint=evidence.length?'判断依据　'+evidence.join('、'):
    (p.reason==='parent'&&status==='classified'?'':explanations[p.reason])||(status==='parent'?'尚无充分依据细分':!status?'保留原有标签，尚未进行官方分类':'');
  const title=unique([p.label_brand,p.shade||p.color,p.item||p.raw_item||p.category]).join(' · ');
  const pairs=rows=>'<dl class="factGrid">'+rows.map(([k,v])=>
    '<div><dt>'+esc(k)+'</dt><dd>'+esc(v)+'</dd></div>').join('')+'</dl>';
  const local=Object.entries({...productMap,cut:'款式细节'}).filter(([k])=>p[k]).map(([k,v])=>[v,p[k]]);
  if(p.raw_item&&p.item&&p.raw_item!==p.item)local.push(['原始单品名',p.raw_item]);
  const path=detail.path||p.category_gid?.split('/').pop()||'暂未关联官方分类';
  const tech=[p.category_gid,p.dictionary_version,p.rule_version,...values.map(v=>v.name+' · '+v.official+' / '+v.handle)].filter(Boolean);
  return '<section class="productSheet"><div class="sheetTitle"><strong>'+esc(heading+title)+'</strong><span class="'+(status==='classified'?'matched':'partial')+'">'+badge+'</span></div>'+
    '<div class="official"><h4>Shopify 官方分类</h4><b>'+esc(path.replaceAll(' > ',' › '))+'</b>'+
    (detail.name_en?' <small>'+esc(detail.name_en)+'</small>':'')+
    (hint?'<p>'+esc(hint)+'</p>':'')+
    (values.length?'<h4>官方属性 · '+values.length+'</h4>'+pairs(values.map(v=>[v.name,v.value])):
     p.attributes?.length?'<p>已映射 '+p.attributes.length+' 项，历史记录未保存名称</p>':'')+'</div>'+
    '<h4>AssetHub 商品属性</h4>'+pairs(local)+qualityNotes(p.field_reasons,p)+
    (tech.length?'<details><summary>分类编号、字典版本与官方原值</summary>'+tech.map(t=>'<div>'+esc(t)+'</div>').join('')+'</details>':'')+'</section>';
}

async function show(id,n){
  const x=data.find(d=>d.id===id)||[...relatedItems.values()].flat().find(d=>d.id===id);
  if(!x)return;
  if(!relatedItems.has(id)&&x.shots.some(s=>s.products?.length)&&Object.values(x.clues||{}).some(v=>design.sources.includes(v))){
    try{
      const rows=[];
      let after=0;
      while(true){
        const res=await fetch('/related/'+id+'?after='+after);
        if(!res.ok)throw Error('related');
        const page=await res.json();
        rows.push(...page.filter(y=>Object.keys(y.strict_matches||{}).length).map(prepare));
        if(page.length<100||page.at(-1).id<=after)break;
        after=page.at(-1).id;
      }
      relatedItems.set(id,rows);
    }catch{relatedItems.delete(id)}
  }
  const hits=matches(x);
  const s=x.frames.find(f=>f.n===n)||hits[0]||x.frames[0];
  const index=x.type==='视频'&&x.shots.length?'<div class="flex">'+x.frames.map(f=>'<button class="'+(s===f?'dark':'')+'" onclick="show('+id+','+f.n+')">'+(f.seconds!=null?'<img loading="lazy" style="display:block;width:92px;height:84px;object-fit:contain" alt="" src="'+esc(x.thumb+'&frame='+f.n)+'">':'')+'帧 '+f.n+(f.seconds!=null?' · '+f.seconds+' 秒':'')+(hits.includes(f)?' ✓':'')+'</button>').join('')+'</div>':'';
  let info='<p class="muted">'+x.source+' · '+(!hits.includes(s)?'当前帧没有满足全部条件的同人服饰关联':conditions().length?(s.merchandise.length?'命中独立商品':'命中同一人物的服饰组合'):'当前素材标签')+'</p>';
  for(const [p,items] of s.people){
    info+='<h3>人物 '+p+(conditions().length&&dress(items,conditions())?' · 匹配':'')+'</h3>'+items.map(it=>'<div class="line"><span>'+esc(it.单品)+'</span><b>'+esc([it.颜色||'颜色未确认',...Object.keys(extra).map(k=>it[k])].filter(Boolean).join(' · '))+'</b></div>').join('');
  }
  if(s.merchandise.length){
    info+='<h3>独立商品 · '+s.merchandise.length+' 件</h3>';
    for(const [idx,it] of s.merchandise.entries()){
      info+=productDetails(s.products[idx],'')+strictPieces(x,s.n,idx);
      info+='<button onclick="findAssets({same_style:'+id+',frame:'+s.n+',product_index:'+(idx+1)+'})">找同款与相似素材</button>';
      for(const [j,part] of (s.products[idx].components||[]).entries()){
        info+=productDetails(part,'组件 '+(j+1)+' · ');
      }
    }
  }
  for(const p of s.observations||[])info+=productDetails(p,'局部观察 · ');
  for(const p of s.wearables||[])if(p.classification_status)info+=productDetails(p,'人物 '+p.person+' · ');
  if(!s.people.size&&!s.merchandise.length&&!s.observations?.length)info+='<p class="muted">该画面未提取单品或穿搭对象。</p>';
  info+='<h3>素材标签与筛选</h3>'+qualityNotes(s.field_reasons);
  info+=fields.filter(k=>s.groups[k].length).map(k=>'<div class="line"><span>'+k+'</span><div>'+s.groups[k].map(v=>button(k,v,'↗')).join('')+'</div></div>').join('');
  if(x.edit)info+='<details id="ingest-history"><summary>入库日志</summary><div class="muted">加载中…</div></details>';
  modal('#'+id+'　'+x.title,index+art(x,s,true)+info+(x.state==='failed'&&x.edit?'<button onclick="retryAsset('+id+')">重试分析</button>':'')+'<p><a class="link" href="/api/v1/assets/'+id+'/path" target="_blank">共享原件地址 ↗</a> · <a class="link" href="/api/v1/assets/'+id+'/download" download>下载原件</a></p>');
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
}
document.addEventListener('click',e=>{
  const b=e.target.closest('button');
  if(!b)return;
  if(b.dataset.key){$('dlg').close();toggle(b.dataset.key,b.dataset.value)}
  if(b.dataset.id)show(+b.dataset.id);
  if('media' in b.dataset){media=b.dataset.media;render()}
});
$('dlg').onclose=()=>{$('body').textContent=''};
$('more').onclick=()=>render(true);
let debounce;
$('q').oninput=e=>{query=e.target.value.trim();clearTimeout(debounce);debounce=setTimeout(render,200)};$('order').onchange=render
render();

// Explicit discovery is separate from the editable SQL browser.
let taxRequest=0, lookupRequest=0, nextSearch;
function clearTax(){
  taxRequest++;
  $('taxWord').value=$('taxNote').textContent='';
  $('discoverNote').textContent='';
  $('taxCategory').replaceChildren(new Option('不限分类',''));
  $('taxAttr').replaceChildren(new Option('不限属性',''));
  $('descend').checked=$('external').checked=$('onlyVerified').checked=false;
}
async function lookupTax(attributes=false){
  const id=++taxRequest, gid=$('taxCategory').value;
  $('taxAttr').replaceChildren(new Option('不限属性',''));
  if(!attributes)$('taxCategory').replaceChildren(new Option('不限分类',''));
  $('taxNote').textContent='';
  if(attributes&&!gid)return;
  const params=attributes?{category_gid:gid}:{q:$('taxWord').value.trim()};
  try{
    const response=await fetch('/api/v1/taxonomy/'+(attributes?'attributes':'categories')+'?'+new URLSearchParams({...params,limit:24}));
    if(!response.ok)throw Error();
    const result=await response.json();
    if(id!==taxRequest)return;
    for(const row of result.items){
      if(!attributes)$('taxCategory').add(new Option(row.path||row.name,row.gid));
      else if(row.enabled)for(const v of row.values)$('taxAttr').add(new Option(row.name+' · '+v.name,row.gid+'='+v.gid));
    }
    $('taxNote').textContent=!result.total?'暂无匹配或未加载字典':result.truncated||result.items.some(r=>r.values_truncated)?'仅显示部分候选，可用 CLI 分页查询':'已加载 '+result.items.length+' 项，仅展示已启用属性的值';
  }catch{if(id===taxRequest)$('taxNote').textContent='字典读取失败'}
}
$('loadTax').onclick=()=>lookupTax();
$('taxCategory').onchange=()=>lookupTax(true);
function discoveryInput(){
  const request={query:$('q').value.trim(),mode:$('route').value,strict:$('onlyVerified').checked};
  if(media)request.type=({'图片':'image','视频':'video','其他':'other'})[media];
  if(/^#\d+$/.test(request.query)){request.asset_id=Number(request.query.slice(1));request.query=''}
  if($('taxCategory').value){
    request.category_gid=$('taxCategory').value;
    request.descendants=$('descend').checked;
    if($('taxAttr').value)request.attributes=[$('taxAttr').value];
  }
  const labels={...productMap,
    composition:'商品构成',purpose:'素材用途',intent:'镜头用途',packaging:'包装状态',packaging_brand:'包装品牌',product_brand:'商品品牌',
    clip_brand:'全片品牌',shoot:'拍摄类型',display:'展示方式',background:'背景类型',prop:'辅助道具',visibility:'商品完整度',human:'人物出现',
    watermark:'水印',lettering:'可见文字',quality:'标签校验',detail:'细节部位',style:'风格',season:'季节',orientation:'方向',
    scene:'场景',shot:'景别',angle:'拍摄角度',action:'动作',subject:'主体',occasion:'适用场合',
    fit:'版型',material:'材质',neckline:'领型',sleeve:'袖长',waist:'腰型',length:'裤长',pattern:'图案'};
  delete labels.style_family;
  const keys=Object.fromEntries(Object.entries(labels).map(([k,v])=>[v,k]));
  const put=(target,k,v)=>{
    const key=keys[k];
    if(!key||target[key]&&target[key]!==v)throw Error('请在下方浏览列表使用该筛选组合，或调整「'+k+'」条件');
    target[key]=v;
  };
  for(const [k,values] of Object.entries(filters)){
    if(values.length>1)throw Error('多选条件可在浏览列表使用，检索时请为「'+k+'」选择一个值');
    if(values.length)put(request,k,values[0]);
  }
  conditions().forEach((row,i)=>{
    const target=i?{}:request;
    row.forEach((v,n)=>{if(v)put(target,dimensions[n],v)});
    if(i)(request.wear??=[]).push(Object.entries(target).map(([k,v])=>k+'='+v).join(','));
  });
  if(!request.query&&!Object.keys(request).some(k=>!['query','mode','strict','type'].includes(k)))throw Error('请先输入关键词或选择检索条件');
  return request;
}
async function findAssets(seed){
  const current=++lookupRequest;
  const note=$('discoverNote');
  try{
    const req=seed||discoveryInput();
    if(!seed&&req.mode==='auto')req.allow_external=$('external').checked;
    $('external').checked=false;
    note.textContent='正在检索…';
    const response=await fetch('/api/v1/search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(req)});
    const result=await response.json();
    if(current!==lookupRequest)return;
    if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'请检查检索条件');
    const reasons={cache_miss:'向量未缓存，未调用外部模型',vector_unavailable:'向量服务不可用',no_safe_target:'未生成安全检索词',unindexed:'参考图尚未索引',budget:'预算限制'};
    note.textContent=[result.status==='empty_scope'?'范围内暂无可用素材':'本页明确匹配 '+result.items.length+' 份',
      ...result.degraded.map(k=>reasons[k]||k),result.truncated?'仅显示部分候选':''].filter(Boolean).join(' · ');
    let html='<p>'+esc(note.textContent)+'</p>';
    for(const [key,title] of [['items','明确匹配'],['suspected','疑似同款'],['references','相似或信息不全，仅供参考']]){
      if(!result[key].length)continue;
      html+='<h3>'+title+'</h3><div class="flex">';
      for(const row of result[key]){
        const frame=row.frames[0];
        const preview='/api/v1/assets/'+row.id+'/preview'+(row.type==='video'?'?frame='+frame.n:'');
        html+='<div style="width:146px"><a target="_blank" rel="noopener" href="'+preview+'"><img loading="lazy" alt="#'+row.id+'" width="140" height="145" style="object-fit:contain" src="'+preview+'"></a><br><a href="/api/v1/assets/'+row.id+'/download" download>#'+row.id+' 下载</a> '+(frame.seconds!=null?esc(frame.seconds)+' 秒':'')+'<br><small>'+esc(row.sources.join(' + '))+(row.missing.length?' · 缺 '+esc(row.missing.join('、')):'')+'</small></div>';
      }
      html+='</div>';
    }
    if(result.next_cursor){
      nextSearch={...req,cursor:result.next_cursor};
      html+='<button onclick="findAssets(nextSearch)">下一页</button>';
    }
    modal('素材检索',html);
  }catch(e){
    if(current!==lookupRequest)return;
    note.textContent='检索失败 · '+e.message;
    if($('dlg').open)modal('素材检索',esc(note.textContent));
  }
}
$('discover').onclick=()=>findAssets();
$('q').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();findAssets()}};
