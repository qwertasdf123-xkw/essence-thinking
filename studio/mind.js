import {convertToExcalidrawElements as convert} from '@excalidraw/excalidraw'
import './mind.css'

const palette=[
 ['Skill','认知方法','#117065','#d8f4eb'],
 ['Harness','执行调谐','#295d9a','#dfedff'],
 ['记忆','复现迁移','#71519c','#efe7fd'],
 ['插件','行动反馈','#96601c','#fff0ce'],
 ['元认知','标准复审','#ad463a','#ffe4dd']]
const $=id=>document.getElementById(id)
const shapeId=k=>'ess-node-'+k
const layerId=i=>'ess-branch-'+i
const bound=(id,els)=>els.find(e=>e.containerId===id&&e.type==='text')
const concise=t=>Array.from(t).length>13?Array.from(t).slice(0,12).join('')+'…':t
const label=n=>concise(n.title)+'\n'+concise(n.brief)
function box(id,x,y,width,height,text,color,fill,size,meta){
 return {id,type:'rectangle',x,y,width,height,strokeColor:color,backgroundColor:fill,
  fillStyle:'solid',strokeWidth:2,roughness:1,roundness:{type:3},customData:meta,
  label:{text,fontSize:size,fontFamily:2,strokeColor:color,textAlign:'center',verticalAlign:'middle'}}
}
function edge(start,end,x,y,points,tone){
 return {type:'arrow',id:'path-'+end,x,y,points,start:{id:start},end:{id:end},roughness:0,
  strokeWidth:3,strokeColor:tone,roundness:{type:2},startArrowhead:null,endArrowhead:null}
}
function card(k,n,x,y){
 const [,,tone,fill]=palette[n.layer]
 const text=label(n)
 return box(shapeId(k),x,y,388,142,text,tone,fill,28,{essence:k,source:text,layer:n.layer})
}
function build(model,top){
 const lines=[],shapes=[]
 let y=top
 const rows=palette.map((p,i)=>{
  const nodes=Object.entries(model.nodes).filter(([,n])=>n.layer===i)
  const start=y
  y+=Math.max(1,Math.ceil(nodes.length/3))*225
  return {nodes,start}
 })
 const middle=(top+y-225)/2+71
 shapes.push(box('ess-core',0,middle-95,245,190,'人机协同\n自进化','#163c45','#eff9f9',41,{core:true}))
 rows.forEach(({nodes,start},i)=>{
  const [name,sub,tone,fill]=palette[i],branch=layerId(i)
  shapes.push(box(branch,370,start+4,241,134,name+'\n'+sub,tone,'#ffffff',33,{branch:i}))
  const dy=start+71-middle
  lines.push(edge('ess-core',branch,250,middle,dy?[[0,0],[54,0],[54,dy],[115,dy]]:[[0,0],[115,0]],tone))
  nodes.forEach(([key,n],j)=>{
   const x=735+(j%3)*470,rowY=start+Math.floor(j/3)*225
   shapes.push(card(key,n,x,rowY))
   const dst=shapeId(key),dx=x+194-616,dY=rowY-start
   const points=j===0?[[0,0],[113,0]]:j%3===0?[[0,0],[43,0],[43,dY],[x-621,dY]]:
    [[0,0],[j%3===1?56:41,0],[j%3===1?56:41,dY-(j%3===1?102:124)],[dx,dY-(j%3===1?102:124)],[dx,dY-77]]
   lines.push(edge(branch,dst,616,start+71,points,tone))
  })
 })
 return convert([...shapes,...lines],{regenerateIds:false}).map(e=>e.type==='arrow'?{...e,roundness:null}:e)
}

export function mind({api,els,ready,toBoard}){
 let model,selected='',lastPick='',active='',focused=false
 const compact=()=>innerWidth<900
 const hasMap=()=>els().some(e=>e.id==='ess-core'||e.customData?.essence)
 function viewport(targets){
  if(!targets.length)return
  api().refresh()
  const w=$('editor').offsetWidth,h=$('editor').offsetHeight
  const x=Math.min(...targets.map(e=>e.x)),y=Math.min(...targets.map(e=>e.y))
  const width=Math.max(...targets.map(e=>e.x+e.width))-x,height=Math.max(...targets.map(e=>e.y+e.height))-y
  const z=Math.max(.1,Math.min(1.15,(w-46)/width,(h-162)/height))
  api().updateScene({appState:{zoom:{value:z},scrollX:w/2/z-x-width/2,scrollY:(h/2+20)/z-y-height/2}})
  overlay()
 }
 function panel(on){
  focused=on
  document.body.classList.toggle('inspect',on)
  $('inspect').setAttribute('aria-expanded',String(on))
  $('atlas').hidden=!on
  requestAnimationFrame(()=>{api()?.refresh();overlay()})
 }
 function zoomTo(k){
  if(!ready())return
  if(compact())panel(false)
  const target=els().find(e=>e.id===shapeId(k))
  if(!target)return
  active=k
  requestAnimationFrame(()=>{
   const a=api(),s=a.getAppState(),z=Math.min(.95,s.width/(target.width*1.6),s.height/(target.height*2.1))
   a.updateScene({appState:{selectedElementIds:{},zoom:{value:z},scrollX:s.width/2/z-target.x-target.width/2,scrollY:s.height/2/z-target.y-target.height/2}})
   overlay()
  })
 }
 function pick(k){
  if(!model?.nodes[k])return
  active=k
  window.dispatchEvent(new CustomEvent('map-pick',{detail:k}))
  $('jump').value=k
  if((!compact()||focused)&&!document.body.classList.contains('inspect'))panel(true)
  overlay()
 }
 function update(){
  if(!api()||!model)return
  const s=api().getAppState()
  const chosen=Object.keys(s.selectedElementIds).filter(k=>s.selectedElementIds[k])
  const first=chosen.length===1?chosen[0]:''
  if(first!==lastPick&&!window.atlasEditing){
   lastPick=first
   const current=els().find(e=>e.id===first)
   const k=(current?.containerId||first).replace(/^ess-node-/,'')
   if(first&&model.nodes[k])pick(k)
   if(first.startsWith('ess-branch-'))layer(Number(first.slice(11)),false)
  }
  overlay()
 }
 function overlay(){
  if(!model||!api()||!document.body.classList.contains('drawing'))return
  const s=api().getAppState(),z=s.zoom.value
  $('scale').textContent=Math.round(z*100)+'%'
  const group=$('markers'),list=els(),pos=new Map(list.map(e=>[e.id,e]))
  const marks=[]
  for(const [k,n] of Object.entries(model.nodes)){
   const element=pos.get(shapeId(k))
   if(!element)continue
   const events=Object.entries(model.events).filter(([id,e])=>e.node===k&&model.reviews[id]?.status!=='已排除')
   const pending=events.filter(([id])=>model.reviews[id]?.status!=='已确认')
   const invalid=events.some(([id,e])=>e.kind==='失效'&&model.reviews[id]?.status==='已确认')
   const expected=label(n)
   const t=bound(element.id,list)
   const manual=t&&(t.originalText||t.text)!==element.customData?.source
   const diff=element.customData?.source!==expected||element.customData?.layer!==n.layer
   const linked=model.nodes[active]?.links.includes(k)
   if(!pending.length&&!invalid&&!manual&&!diff&&!linked&&active!==k)continue
   const left=(element.x+s.scrollX)*z,top=(element.y+s.scrollY)*z
   marks.push([k,left,top,element.width*z,element.height*z,active===k,linked,invalid?'已失效':pending.length?'待审 '+pending.length:manual?'手绘已改':diff?'有修订':''])
  }
  const signature=JSON.stringify(marks)
  if(signature===selected)return
  selected=signature
  group.replaceChildren()
  for(const [k,x,y,w,h,on,linked,flag] of marks){
   const wrap=document.createElement('div')
   wrap.className=on?'picked':linked?'peer':''
   Object.assign(wrap.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'})
   if(flag){
    const b=document.createElement('button')
    b.textContent=w<87?'!':flag;b.title=model.nodes[k].title+' · '+flag
    b.onclick=()=>{pick(k);panel(true)}
    wrap.append(b)
   }
   group.append(wrap)
  }
 }
 function insert(map){
  if(!ready())return
  if(!hasMap()&&els().length&&!confirm('这张画布已有其他手稿。要在原图下方追加手绘总图吗？原图会保留。'))return
  toBoard()
  if(hasMap()){fit();return}
  const y=els().reduce((v,e)=>Math.max(v,e.y+e.height+240),0)
  const items=build(map,y)
  api().updateScene({elements:[...els(),...items],captureUpdate:'IMMEDIATELY'})
  panel(!compact())
  setTimeout(fit,150)
 }
 function fit(){
  if(!api())return
  const items=els().filter(e=>e.id.startsWith('ess-')||e.id.startsWith('path-ess-'))
  viewport(items.length?items:els())
 }
 function layer(i,zoom=true){
  if(!api()||!model)return
  const targets=els().filter(e=>e.id===layerId(i)||model.nodes[e.customData?.essence]?.layer===i)
  if(zoom)viewport(targets)
  const first=targets.find(e=>e.customData?.essence)
  if(first)pick(first.customData.essence)
 }
 function sync(k,m,force=false){
  if(!ready())return
  if(!hasMap())return insert(m)
  const n=m.nodes[k],before=els(),element=before.find(e=>e.id===shapeId(k))
  if(!n)return
  if(!element){
   const parent=before.find(e=>e.id===layerId(n.layer))
   const y=parent?parent.y-4:before.reduce((v,e)=>Math.max(v,e.y+e.height+96),0)
   let x=parent?parent.x+365:0
   const occupied=before.filter(e=>!['arrow','line'].includes(e.type))
   while(occupied.some(e=>e.x<x+416&&e.x+e.width>x-28&&e.y<y+158&&e.y+e.height>y-16))x+=470
   const shape=card(k,n,x,y)
   const parts=convert([shape],{regenerateIds:false})
   if(parent){
    const a=parent.x+parent.width+5,b=parent.y+parent.height/2
    const end=x+shape.width/2-a,dy=y-b
    const arrows=convert([{...edge(parent.id,shape.id,a,b,[[0,0],[33,0],[33,dy-67],[end,dy-67],[end,dy-5]],palette[n.layer][2]),roundness:null,start:undefined,end:undefined}],{regenerateIds:false})
    const line=arrows[0]
    line.roundness=null;line.startBinding={elementId:parent.id,focus:0,gap:5};line.endBinding={elementId:shape.id,focus:0,gap:5}
    const withRef=e=>({...e,version:e.version+1,boundElements:[...(e.boundElements||[]),{id:line.id,type:'arrow'}]})
    parts[0]=withRef(parts[0])
    api().updateScene({elements:[...before.map(e=>e===parent?withRef(e):e),...parts,line],captureUpdate:'IMMEDIATELY'})
   }else api().updateScene({elements:[...before,...parts],captureUpdate:'IMMEDIATELY'})
   toBoard();setTimeout(()=>zoomTo(k),110)
   return
  }
  const text=bound(element.id,before)
  if(!text)return
  const source=element.customData?.source,manual=(text.originalText||text.text)!==source
  if(manual&&(!force||!confirm('手绘文字已单独修改。用全景标题和摘要替换这一个节点的文字？')))return
  const value=label(n)
  if(source===value&&!manual&&element.customData?.layer===n.layer)return
  const change=e=>({...e,version:e.version+1,versionNonce:Math.floor(Math.random()*1e9),updated:Date.now()})
  const [,,tone,fill]=palette[n.layer]
  const moved=n.layer!==element.customData?.layer
  const next=before.map(e=>e===element?{...change(e),...(moved?{strokeColor:tone,backgroundColor:fill}:{}),customData:{...e.customData,source:value,layer:n.layer}}:e===text?{...change(e),...(moved?{strokeColor:tone}:{}),text:value,originalText:value}:e)
  api().updateScene({elements:next,captureUpdate:'IMMEDIATELY'})
  if(moved)alert('所属层与颜色已更新。手绘位置和连线仍保留，请按需拖动或重连。')
 }
 function receive(m){
  model=m
  const jump=$('jump')
  jump.replaceChildren(new Option('定位节点',''))
  for(const [i,[name]] of palette.entries()){
   const g=document.createElement('optgroup');g.label=name
   for(const [k,n] of Object.entries(m.nodes))if(n.layer===i)g.append(new Option(n.title,k))
   jump.append(g)
  }
  jump.value=active
  if(api())update()
 }
 $('jump').onchange=()=>{const k=$('jump').value;if(k){pick(k);zoomTo(k)}}
 $('inspect').onclick=()=>{const on=!document.body.classList.contains('inspect');focused=on;panel(on);if(hasMap())setTimeout(fit,80)}
 $('mindFit').onclick=()=>{if(model){
  if(compact())panel(false)
  if(hasMap()){api().updateScene({appState:{selectedElementIds:{}}});fit()}
  else insert(model)
 }}
 $('mindAdd').onclick=()=>{panel(true);window.dispatchEvent(new Event('map-add'))}
 $('mindFit').title='定位已有总图，空白画布会新建总图'
 function ink(k){
  const t=bound(shapeId(k),els())
  return t?.originalText||t?.text
 }
 return {update,panel,fit,pick,zoomTo,insert,sync,receive,hasMap,ink}
}
