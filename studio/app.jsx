import React from 'react'
import {createRoot} from 'react-dom/client'
import {Excalidraw,restoreElements,convertToExcalidrawElements,serializeAsJSON} from '@excalidraw/excalidraw'
const $=id=>document.getElementById(id)
const get=async path=>{const r=await fetch(path);if(!r.ok)throw Error();return r.json()}
const name=(await get('project')).project
$('project').textContent=name
let scene=await get('scene'),api,last,dirty=false,saving=false,conflict=false,timer,gesture=false,reading=false
const elements=()=>api.getSceneElements()
const signature=els=>JSON.stringify(els.map(e=>[e.id,e.version,e.versionNonce]))
const status=()=>$('sync').textContent='已同步 · v'+scene.revision
const fit=()=>{api.refresh();if(elements().length)api.scrollToContent(elements(),{fitToViewport:true,viewportZoomFactor:.78})}
function applyScene(d){
 scene=d
 const els=restoreElements(d.elements,null,{repairBindings:true})
 if(Object.keys(d.files).length)api.addFiles(Object.values(d.files))
 api.updateScene({elements:els,captureUpdate:'NEVER'})
 last=signature(els)
 status()
}
async function save(){
 if(!dirty||saving||conflict)return
 saving=true;dirty=false
 try{
 const r=await fetch('scene',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({revision:scene.revision,elements:elements(),files:api.getFiles()})})
 if(!r.ok)throw Error()
 scene.revision=(await r.json()).revision;status()
 }catch{conflict=true;$('warn').hidden=false;$('sync').textContent='未保存'}
 finally{saving=false;if(dirty&&!conflict)save()}
}
function change(els){
 if(!api||last===undefined)return
 const s=signature(els.filter(e=>!e.isDeleted))
 if(last===s)return
 last=s;dirty=true;$('sync').textContent='保存中'
 clearTimeout(timer);timer=setTimeout(save,300)
}
window.addEventListener('pointerdown',()=>gesture=true,true)
for(const t of ['pointerup','pointercancel','blur'])window.addEventListener(t,()=>gesture=false,true)
window.onbeforeunload=e=>{if(dirty||saving||conflict){e.preventDefault();e.returnValue=''}}
$('reload').onclick=()=>{if(confirm('放弃未保存的本地修改并载入最新版？')){window.onbeforeunload=null;location.reload()}}
function busy(){return !api||gesture||dirty||saving||conflict||api.getAppState().editingTextElement}
setInterval(async()=>{
 if(busy()||reading)return
 reading=true
 try{const d=await get('scene');if(!busy()){if(d.revision>scene.revision){const empty=!elements().length;applyScene(d);if(empty)setTimeout(fit,80)}else status()}}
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
$('note').onclick=()=>download(['# '+name+' · v'+scene.revision,...['focus','lens','task','prediction','result','transfer'].map(id=>$(id).value??$(id).textContent),'请先检查我的预测和证据，一次给一道迁移题，等待作答。'].join('\n\n'),'画布陪练.md')
document.querySelectorAll('nav button').forEach((b,i,buttons)=>b.onclick=()=>{
 buttons.forEach((x,j)=>x.classList.toggle('on',i===j))
 $('editor').style.visibility=i?'hidden':'visible'
 document.querySelector('iframe').hidden=i!==1
 document.querySelector('article').hidden=i!==2
 document.querySelector('footer').hidden=i!==0
 if(!i)requestAnimationFrame(()=>api?.refresh())
 if(i===2)$('focus').textContent=elements().filter(e=>e.text).slice(0,5).map(e=>e.text).join(' → ')||'先画出你对流程的理解。'
})
new ResizeObserver(()=>api?.refresh()).observe($('editor'))
createRoot($('editor')).render(<Excalidraw langCode="zh-CN" excalidrawAPI={a=>{api=a;setTimeout(()=>{applyScene(scene);setTimeout(fit,130)},120)}} onChange={change} UIOptions={{canvasActions:{loadScene:true}}}/>)
