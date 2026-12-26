import {mind} from './mind.js'
import {Atlas} from './atlas.jsx'
import React from 'react'
import {createRoot} from 'react-dom/client'
import {Excalidraw,restoreElements,convertToExcalidrawElements,serializeAsJSON} from '@excalidraw/excalidraw'
const $=id=>document.getElementById(id)
const get=async path=>{const r=await fetch(path);if(!r.ok)throw Error();return r.json()}
const project=await get('project')
const name=project.project
const session=new URLSearchParams(location.search).get('session')
const home=project.choices?.find(v=>v.id===session)
const away=session&&session!==project.workspace
$('origin').textContent=!session?'本图权限':away?(home?'仅切图 · 会话未切换':'未绑定 · 仅手动查看'):'当前会话'
$('controls').classList.toggle('away',!!away)
$('access').value=project.mode
$('access').title='仅设置所选画布的 Agent 读写，不改变看板或会话'
$('access').onchange=async()=>{
 const el=$('access'),mode=el.value
 el.disabled=true
 try{
  const r=await fetch('permission',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({workspace:project.workspace,previous:project.mode,mode})})
  if(!r.ok)throw Error()
  project.mode=(await r.json()).mode
 }catch{alert('权限未更新，请刷新后核对。')}
 finally{el.value=project.mode;el.disabled=false}
}
if(project.choices?.length>1){
 const select=$('workspaces')
 for(const item of project.choices)select.add(new Option(item.label,item.id,false,item.id===project.workspace))
 $('project').hidden=true;select.hidden=false
 select.onchange=()=>go(select.value)
 $('home').hidden=!(away&&home)
 $('home').onclick=()=>go(session)
 function go(target){
  select.value=project.workspace
  if(window.atlasEditing){alert("请先保存全景修改");return}
  if(!api||dirty||saving||conflict||$('access').disabled||api.getAppState().editingTextElement){alert('请先等待同步完成，冲突时先导出图稿。');return}
  if([...document.querySelectorAll('article textarea')].some(t=>t.value!==t.defaultValue)&&!confirm('切换会丢失本页的练习草稿。已导出并继续？'))return
  const prefix=location.pathname.replace(/\/w\/[a-f0-9]{20}\/$/,'/')
  location.assign(prefix+'w/'+target+'/'+location.search+location.hash)
 }
}
$('project').textContent=project.choices?.length>1 ? name+' · '+project.workspace.slice(0,6) : name
let scene=await get('scene'),api,last,dirty=false,saving=false,conflict=false,timer,gesture=false,reading=false
const elements=()=>api.getSceneElements()
document.body.classList.add('drawing')
const board=mind({api:()=>api,els:elements,ready:()=>!!api&&last!==undefined&&!conflict&&!api.getAppState().editingTextElement,
 toBoard:()=>{if(!document.body.classList.contains('drawing'))document.querySelector('nav button').click()}})
if(scene.elements.some(e=>e.id==='ess-core')&&innerWidth>=900)board.panel(true)

const signature=els=>JSON.stringify(els.map(e=>[e.id,e.version,e.versionNonce]))
const status=()=>$('sync').textContent='已同步 · v'+scene.revision
const fit=()=>{api.refresh();if(elements().length)api.scrollToContent(elements(),{fitToViewport:true,viewportZoomFactor:.88})}
function showFocus(){
 $('focus').textContent='画布文字摘录（不代表连接关系）\n'+elements().filter(e=>e.text).slice(0,5).map(e=>'· '+e.text).join('\n')
}
function applyScene(d){
 scene=d
 const els=restoreElements(d.elements,null,{repairBindings:true})
 if(Object.keys(d.files).length)api.addFiles(Object.values(d.files))
 api.updateScene({elements:els,captureUpdate:'NEVER'})
 last=signature(els)
 if(!document.querySelector("article").hidden)showFocus()
 status()
}
async function save(){
 if(!dirty||saving||conflict)return
 saving=true;dirty=false
 try{
 const r=await fetch('scene',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({workspace:project.workspace,revision:scene.revision,elements:elements(),files:api.getFiles()})})
 if(!r.ok)throw Error()
 scene.revision=(await r.json()).revision;status()
 }catch{conflict=true;$('warn').hidden=false;$('sync').textContent='未保存'}
 finally{saving=false;if(dirty&&!conflict)save()}
}
function change(els){
 if(!api||last===undefined)return
 board.update()
 const s=signature(els.filter(e=>!e.isDeleted))
 if(last===s)return
 last=s;dirty=true;$('sync').textContent='保存中'
 clearTimeout(timer);timer=setTimeout(save,300)
}
window.addEventListener('pointerdown',()=>gesture=true,true)
for(const t of ['pointerup','pointercancel','blur'])window.addEventListener(t,()=>gesture=false,true)
window.onbeforeunload=e=>{if(window.atlasEditing||dirty||saving||conflict){e.preventDefault();e.returnValue=''}}
$('reload').onclick=()=>{if(confirm('放弃未保存的本地修改并载入最新版？')){window.onbeforeunload=null;location.reload()}}
function busy(){return !api||gesture||dirty||saving||conflict||api.getAppState().editingTextElement}
setInterval(async()=>{
 if(busy()||reading)return
 reading=true
 try{const d=await get('scene')
 $('undoAgent').hidden=!d.canUndoAgent
 if(!$('access').disabled&&d.mode!==project.mode){project.mode=d.mode;$('access').value=d.mode}
 if(!busy()){if(d.revision>scene.revision){const empty=!elements().length;applyScene(d);if(empty)setTimeout(fit,80)}else status()}}
 catch{$('sync').textContent='连接中断'}finally{reading=false}
},1800)
function download(body,file){
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([body]));a.download=file;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500)
}
$('export').onclick=()=>download(serializeAsJSON(elements(),api.getAppState(),api.getFiles(),'local'),'协作画布.excalidraw')
$('fit').onclick=fit
for(const [id,m] of [['minus',.8],['plus',1.25]])$(id).onclick=()=>{
 const {zoom,scrollX,scrollY,width,height}=api.getAppState()
 const value=Math.max(.1,Math.min(8,zoom.value*m)),k=.5*(1/value-1/zoom.value)
 api.updateScene({appState:{zoom:{value},scrollX:scrollX+width*k,scrollY:scrollY+height*k}})
}
$('arrange').onclick=async()=>{
 if(!api||saving||dirty||conflict){alert('等待同步后再试');return}
 const selected=Object.keys(api.getAppState().selectedElementIds).filter(k=>api.getAppState().selectedElementIds[k])
 if(!selected.length){alert('请先框选要整理的节点和已绑定箭头。支持 Ctrl+Z 撤销。');return}
 const before=last
 try {
  const r=await fetch('arrange',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({workspace:project.workspace,elements:elements(),selected})})
  if(!r.ok)throw Error()
  const d=await r.json()
  if(d.error){alert(d.error);return}
  if(last!==before||busy()){alert('图稿有变化，请重新选择。');return}
  const moved=restoreElements(d.elements,null,{repairBindings:true})
  api.updateScene({elements:moved,captureUpdate:'IMMEDIATELY'})
  setTimeout(()=>api.scrollToContent(elements().filter(e=>selected.includes(e.id)),{fitToViewport:true}),120)
 }catch{alert('未完成整理，请检查连接。')}
}
$('flow').onclick=()=>{
 let y=Math.max(0,...elements().map(e=>e.y+e.height+80))
 const list=[]
 for(const [i,text] of ['提出假设','改变一个条件','核对证据'].entries()){
 const x=i*260
 list.push({type:'rectangle',x,y,width:182,height:74,backgroundColor:['#d3f9d8','#ffec99','#a5d8ff'][i],fillStyle:'solid',label:{text,fontFamily:2}})
 if(i<2)list.push({type:'arrow',x:x+186,y:y+37,points:[[0,0],[65,0]]})
 }
 api.updateScene({elements:[...elements(),...convertToExcalidrawElements(list)],captureUpdate:'IMMEDIATELY'})
 setTimeout(fit,90)
}
const prompts=['这个节点有几条独立陈述？删掉一份依据，哪句话应当改变？','找一个你熟悉的系统。它们共享什么依赖？在哪个条件下类比不再成立？','两个条件如果一起变化，试着只换其中一个。两种解释分别预测什么？','先用已知正确与已知错误各一个样本试运行。若检查器无法区分，先隔离检查器。']
$('lens').onchange=()=>$('task').textContent=prompts[$('lens').selectedIndex]
$('lens').onchange()
const parseLinks=()=> $('links').value.split(/\r?\n/).filter(line=>line.trim()).map(line=>line.split(/[\/／]/).map(v=>v.trim()))
function preview(){
 const rows=parseLinks()
 const valid=rows.length>0&&rows.length<=8&&rows.every(r=>r.length===3&&r.every(x=>x.length&&x.length<=24))
 $('sketch').replaceChildren()
 $('draw').disabled=!valid
 $('tip').textContent=valid?'只检查格式。请你确认每条关系是否有依据。':'每行填三项，用 / 分开，每项最多 24 字，最多 8 行。'
 if(!valid)return
 for(const [from,verb,to] of rows){
  const row=document.createElement('div')
  for(const [tag,value] of [['span',from],['b',verb+' →'],['span',to]]){
   const node=document.createElement(tag);node.textContent=value;row.append(node)
  }
  $('sketch').append(row)
 }
}
$('links').oninput=preview
$('draw').onclick=()=>{
 if(!api||!last||conflict){$('tip').textContent='请先确认画布已经加载且没有版本冲突。';return}
 let y=elements().reduce((v,e)=>Math.max(v,e.y+e.height+100),0)
 const shapes=[]
 for(const [from,verb,to] of parseLinks()){
  const w=Math.max(140,Math.max(from.length,to.length)*21+36),gap=Math.max(145,verb.length*21+34)
  for(const [x,text] of [[0,from],[w+gap,to]])shapes.push({type:'rectangle',x,y,width:w,height:68,backgroundColor:'#d3f9d8',fillStyle:'solid',label:{text,fontFamily:2,fontSize:18}})
  shapes.push({type:'arrow',x:w+5,y:y+34,points:[[0,0],[gap-10,0]],label:{text:verb,fontFamily:2,fontSize:16}})
  y+=114
 }
 api.updateScene({elements:[...elements(),...convertToExcalidrawElements(shapes)],captureUpdate:'IMMEDIATELY'})
 $('draw').disabled=true
 $('tip').textContent='已添加，修改输入可再添加。请在手绘页确认同步状态。'
 document.querySelector('nav button').click()
 setTimeout(fit,100)
}
$('note').onclick=()=>download(['# '+name+' · v'+scene.revision,'## 题目',$('case').value,'## 我的关系图',$('links').value,
 '## 练习视角',$('lens').selectedOptions[0].textContent,$('task').textContent,
 ...Object.entries({prediction:'预测',result:'证据与未知',transfer:'独立迁移 · '+$('transferCase').textContent,adjust:'下次协作'}).flatMap(([id,title])=>['## '+title,$(id).value||'未填写']),
 '请只反馈一条我写出的关系，先核对依据，不要代写剩余部分。'].join('\n\n'),'画布陪练.md')
document.querySelectorAll('nav button').forEach((b,i,buttons)=>b.onclick=()=>{
 buttons.forEach((x,j)=>x.classList.toggle('on',i===j))
 document.body.classList.toggle('drawing',i===0)
 $('atlas').hidden=i!==3&&(i!==0||!document.body.classList.contains('inspect'))
 $('maptools').hidden=i!==0
 $('markers').hidden=i!==0
 window.dispatchEvent(new Event('atlas-tab'))
 $('editor').style.opacity=i?'0':'1'
 $('editor').inert=!!i
 $('editor').style.visibility=i?'hidden':'visible'
 document.querySelector('iframe').hidden=i!==1
 document.querySelector('article').hidden=i!==2
 document.querySelector('footer').hidden=i!==0
 if(!i)requestAnimationFrame(()=>{api?.refresh();board.update()})
 if(i===2&&api)showFocus()
})
new ResizeObserver(()=>api?.refresh()).observe($('editor'))
createRoot($('editor')).render(<Excalidraw langCode="zh-CN" excalidrawAPI={a=>{api=a;setTimeout(()=>{applyScene(scene);setTimeout(()=>{if(board.hasMap())board.fit();else fit()},160)},120)}} onChange={change} UIOptions={{canvasActions:{loadScene:true}}}/>)

if(location.hash==='#learn')document.querySelectorAll('nav button')[2].click()

$('undoAgent').onclick=async()=>{
 if(busy()||!confirm('仅撤回最近一次 Agent 改图，继续？'))return
 const r=await fetch('undo',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({workspace:project.workspace,revision:scene.revision})})
 if(!r.ok)alert('画布已有后续改动，未覆盖。')
}
function sketch(map,key){
 if(!key)return board.insert(map)
 if(busy())return alert('请等待图稿同步后再试。')
 const focus=map.nodes[key], related=(focus?.links||[]).map(k=>map.nodes[k]),shapes=[]
 const y=elements().reduce((v,e)=>Math.max(v,e.y+e.height+120),0)
 const label=n=>({text:n.title.match(/.{1,12}/gu).join('\n'),fontFamily:2,fontSize:18})
 const shape=(x,y,n,color)=>({type:'rectangle',x,y,width:260,height:114,backgroundColor:color,fillStyle:'solid',label:label(n)})
 if(key){
  const midpoint=y+Math.max(0,related.length-1)*80
  const start=crypto.randomUUID()
  shapes.push({...shape(0,midpoint,focus,'#c3fae8'),id:start})
  related.forEach((n,i)=>{
   const end=crypto.randomUUID()
   shapes.push({...shape(460,y+i*160,n,'#e7f5ff'),id:end})
   shapes.push({type:'arrow',x:268,y:midpoint+57,start:{id:start},end:{id:end},points:[[0,0],[184,(y+i*160)-midpoint]]})
  })
 }
 api.updateScene({elements:[...elements(),...convertToExcalidrawElements(shapes,{regenerateIds:false})],captureUpdate:'IMMEDIATELY'})
 document.querySelector('nav button').click()
 setTimeout(()=>api.scrollToContent(elements().filter(e=>e.y>=y-6),{fitToViewport:true,viewportZoomFactor:.82}),120)
}
createRoot($('atlas')).render(<Atlas board={board} project={project} sketch={sketch} download={download}/>)
if(location.hash==='#evolution')$('atlasTab').click()
