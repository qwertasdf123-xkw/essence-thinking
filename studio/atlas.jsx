import React,{useState,useEffect,useRef} from 'react'
import './atlas.css'
const lanes=[['Skill','认知与方法','#187267'],['Harness','执行与调谐','#355e98'],['记忆','复现与迁移','#72559b'],['插件','行动与反馈','#99602a'],['元认知','人机复审','#a34537']]
const maturity=['● 已实现','◇ 协作约定','△ 待验证']
const fields={title:'节点名称',brief:'图中摘要',what:'机制与边界',trial:'复现与反证',stop:'停止与撤回'}
export function Atlas({board,project,sketch,download}){
 const [model,setModel]=useState(null),[key,select]=useState('judge'),[draft,edit]=useState(null)
 const [err,error]=useState(''),[tab,show]=useState('map'),[saving,save]=useState(false),[reason,why]=useState('')
 const detail=useRef(),area=useRef(),seq=useRef(0),last=useRef('')
 function render(d){
  const count=Object.keys(d.events).filter(id=>!d.reviews[id]||d.reviews[id].status==='待复查').length
  document.getElementById('atlasTab').textContent='全景'+(count?' · '+count:'')
  const text=JSON.stringify(d)
  if(last.current!==text){last.current=text;setModel(d);board.receive(d)}
 }
 useEffect(()=>{
  let previous=''
  async function pull(){
   if(document.hidden)return
   const ticket=++seq.current
   try{
    const r=await fetch('evolution',{headers:previous?{'If-None-Match':previous}:{}})
    if(r.status===304){error(e=>e.startsWith('连接')?'':e);return}
    if(!r.ok)throw Error()
    const d=await r.json()
    if(ticket===seq.current){previous=r.headers.get('ETag');render(d);error(e=>e.startsWith('连接')?'':e)}
   }catch{if(ticket===seq.current)error('连接异常 · 显示上次读取的全景')}
  }
  pull()
  const timer=setInterval(pull,3500)
  window.addEventListener('atlas-tab',pull)
  return ()=>{clearInterval(timer);window.removeEventListener('atlas-tab',pull)}
 },[])
 useEffect(()=>{window.atlasEditing=!!draft},[draft])
 function open(data){edit(data?{revision:model.revision,...data}:null);why('');error('')}
 async function commit(operations){
  save(true);seq.current++
  try{
   const r=await fetch('evolution',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({workspace:project.workspace,revision:draft.revision,operations})})
   if(!r.ok)throw Error(r.status===409?'其他人已更新，草稿保留。请复制后取消，再读最新版。':'未保存，请核对节点、关联、依据和长度。')
   const d=await r.json()
   seq.current++;render(d);open(null)
   if(operations[0].op==='upsert'){
    const k=operations[0].id;select(k);show('map')
    if(board.hasMap()||document.body.classList.contains('drawing'))board.sync(k,d)
   }
   if(operations[0].op==='observe')show('events')
  }catch(e){error(e.message)}finally{save(false)}
 }
 useEffect(()=>{
  const pick=e=>{if(!draft){select(e.detail);show('map');if(area.current)area.current.scrollTop=0}}
  const add=()=>{if(!draft&&model)change({layer:model.nodes[key].layer,level:2,title:'',brief:'',what:'',trial:'',stop:'',links:[key]},'n'+Date.now())}
  window.addEventListener('map-pick',pick);window.addEventListener('map-add',add)
  return ()=>{window.removeEventListener('map-pick',pick);window.removeEventListener('map-add',add)}
 },[draft,key,model])
 if(!model)return <p role="status">{err||'正在读取项目全景…'}</p>
 const {nodes,events,reviews,history,projectState:state}=model
 const entries=Object.entries(events).reverse(),pending=entries.filter(([id])=>!reviews[id]||reviews[id].status==='待复查')
 const node=nodes[key]||nodes.judge
 const signals=id=>entries.filter(([,e])=>e.node===id)
 function focus(id){
  if(document.body.classList.contains('drawing')){board.pick(id);board.zoomTo(id);return}
  select(id);show('map')
  requestAnimationFrame(()=>{if(area.current?.clientWidth<890)detail.current?.scrollIntoView({block:'start'});else if(detail.current)detail.current.scrollTop=0})
 }
 function observe(){open({type:'observe',kind:'偏差',node:key,title:''})}
 function change(n,id){open({type:'upsert',node:{...n},id})}
 function submit(e){
  e.preventDefault()
  const {revision,type,...op}=draft
  const ops=[{...op,op:type,reason}]
  if(type==='review'&&op.status==='已确认'){
   const proposal=events[op.id]
   if(proposal?.proposal){
    if(JSON.stringify(nodes[proposal.node]??null)!==JSON.stringify(proposal.base))return error('原节点已经改变，请核对差异后手动编辑。')
    ops.unshift({op:'upsert',id:proposal.node,node:proposal.proposal,reason})
   }
  }
  commit(ops)
 }
 function eventList(rows){
  return rows.map(([id,event])=>{
    const review=reviews[id],n=nodes[event.node]
    return <section className="finding" key={id}>
     <small>{event.origin}　/　{event.kind}　·　{review?.status||'待审视'}</small>
     <h4>{event.title}</h4><p>{event.reason}</p>
     {event.proposal&&<details><summary>查看改动</summary>{Object.keys(fields).concat(['level','layer','links']).map(f=><p key={f}>{fields[f]||f}　{String(n?.[f]??'空')} → {String(event.proposal[f])}</p>)}</details>}
     {review&&<p>审阅意见　{review.reason}</p>}
     <div className="actions">{tab==='events'&&n&&<button onClick={()=>focus(event.node)}>{n.title} ↗</button>}
     <button onClick={()=>open({type:'review',id,status:'待复查'})}>审阅</button></div>
    </section>
   })
 }
 return <div className="atlas-body" ref={area}>
  <div className="dock-title"><b>节点详情</b><button onClick={()=>board.panel(false)} aria-label="收起详情">×</button></div>
  <div className="atlas-head"><div><small>ESSENCE　/　{project.project}　·　图谱 v{model.revision}</small><h2>自进化全景</h2></div>
  <div className="actions"><button onClick={()=>sketch(model,null)}>定位或创建手绘总图</button><button onClick={()=>download(JSON.stringify(model,null,2),'项目全景-v'+model.revision+'.json')}>导出记录</button></div></div>
  <div className={state.version!==undefined?"context":"context vacant"}>{state.version!==undefined?<><small>项目 v{state.version} · {state.blocked?'尚待核验':'已登记项通过'}</small><h4>{state.goal}</h4><p>下一步　{state.next||'待明确'}</p><details><summary>当前前提</summary>{state.premises.map((x,i)=><p key={i}>{x}</p>)}</details></>:<><b>人的目标　⇄　Agent 的证据</b><p>暂无有效项目快照。可以直接画图或记录观察。</p></>}</div>
  <div className="actions tabs">{['节点','待审 '+pending.length,'历史'].map((t,i)=><button key={i} aria-pressed={tab===['map','events','history'][i]} onClick={()=>show(['map','events','history'][i])}>{t}</button>)}<button className="primary" onClick={observe}>＋ 观察</button></div>
  {err&&!draft&&<p role="alert">{err}</p>}
  {tab==='map'&&<div className="atlas-layout"><div className="atlas-grid">
   {lanes.map(([title,caption,color],i)=><div className="lane" key={title} style={{'--tone':color}}>
    <div className="lane-name"><b>{title}</b><small>{caption}</small></div>
    <div className="strip">{Object.entries(nodes).filter(([,n])=>n.layer===i).map(([id,n])=>{
     const related=node.links.includes(id)
     const active=signals(id).filter(([sid])=>reviews[sid]?.status!=='已排除')
     const unresolved=active.filter(([sid])=>reviews[sid]?.status!=='已确认')
     const invalid=active.find(([sid,x])=>x.kind==='失效'&&reviews[sid]?.status==='已确认')
     return <button key={id} className={'tile '+(related?'related':'')} aria-pressed={id===key} onClick={()=>focus(id)}>
      <small>{related?'↗ ':''}{maturity[n.level]}</small><strong>{n.title}</strong><span>{n.brief}</span>
      {active.length>0&&<em>{invalid?'已确认失效':unresolved.length?'待审 '+unresolved.length:'已审 · '+active[0][1].kind}</em>}</button>
    })}</div>
   </div>)}
   <div className="actions"><button onClick={()=>change({layer:node.layer,level:2,title:'',brief:'',what:'',trial:'',stop:'',links:[key]},'n'+Date.now())}>＋ 节点</button><small>↗ 关联项　·　按需组合，不规定顺序</small></div>
  </div>
  <section className="atlas-detail" ref={detail}>
   <div className="actions"><small>{lanes[node.layer][0]}　/　{maturity[node.level]}</small><button onClick={()=>change(node,key)}>编辑</button></div>
   <h2>{node.title}</h2><div className="actions local-tools"><button onClick={()=>board.zoomTo(key)}>定位</button><button onClick={()=>board.sync(key,model,true)}>同步到手绘</button><button onClick={()=>{
    const text=board.ink(key)
    if(!text)return alert('当前节点没有手绘文字')
    const [title,...rest]=text.split('\n')
    change({...node,title,brief:rest.join(' ')||node.brief},key)
   }}>从手绘取词</button></div>{eventList(signals(key))}<p>{node.what}</p>
   <div className="probe"><b>复现与反证</b><p>{node.trial}</p></div>
   <b>停止与撤回</b><p>{node.stop}</p>
   <div className="cross"><b>跨层关联</b>{node.links.map(id=><button key={id} onClick={()=>focus(id)}><small>{lanes[nodes[id].layer][0]}　</small>{nodes[id].title} ↗</button>)}</div>
   <div className="actions sketch-tools"><button className="primary" onClick={()=>sketch(model,key)}>画到手绘页</button><button onClick={()=>area.current.scrollTop=0}>回到全图 ↑</button></div>
   <small className="sketch-tools">追加当前节点及其关联。手绘修改不会反写全景。</small>
  </section></div>}
  {tab==='events'&&<><p>自动线索与方法失效提议都需要核对。审阅不会改变项目验收。</p>{eventList(pending)}{!pending.length&&<p>暂无待审记录。</p>}
  <details><summary>已审阅的当前信号</summary>{eventList(entries.filter(([id])=>['已确认','已排除'].includes(reviews[id]?.status)))}</details></>}
  {tab==='history'&&<><p>最近 150 次图谱调整</p>{[...history].reverse().map((h,i)=><section className="finding" key={i}><small>{new Date(h.at*1000).toLocaleString()}　{h.by} · {h.action}</small><h4>{nodes[h.id]?.title||reviews[h.id]?.event?.title||events[h.id]?.title||h.id}</h4><p>{h.reason}</p></section>)}</>}
  {draft&&<div className="sheet"><form onSubmit={submit}>
   <div className="actions"><h2>{{upsert:'调整图谱',review:'审阅记录',observe:'记录观察'}[draft.type]}</h2><button type="button" disabled={saving} onClick={()=>open(null)}>取消</button></div>
   {draft.type==='upsert'?<>
    {['layer','level'].map((f,i)=><label key={f}>{i?'成熟度':'归属层'}<select value={draft.node[f]} onChange={e=>edit({...draft,node:{...draft.node,[f]:Number(e.target.value)}})}>{(i?maturity:lanes.map(x=>x[0])).map((v,k)=><option key={k} value={k}>{v}</option>)}</select></label>)}
    {Object.entries(fields).map(([f,t],i)=><label key={f}>{t}<textarea required maxLength={[40,80,1600,1600,1600][i]} rows={i<2?1:3} value={draft.node[f]} onChange={e=>edit({...draft,node:{...draft.node,[f]:e.target.value}})}/></label>)}
    <b>关联节点</b><div className="actions">{Object.keys(nodes).filter(k=>k!==draft.id).map(k=><label key={k}><input type="checkbox" checked={draft.node.links.includes(k)} onChange={e=>edit({...draft,node:{...draft.node,links:e.target.checked?[...draft.node.links,k]:draft.node.links.filter(v=>v!==k)}})}/>{nodes[k].title}</label>)}</div></>
   :draft.type==='observe'?<>
   <label>相关节点<select value={draft.node} onChange={e=>edit({...draft,node:e.target.value})}>{Object.keys(nodes).map(id=><option key={id} value={id}>{nodes[id].title}</option>)}</select></label>
   <label>类型<select value={draft.kind} onChange={e=>edit({...draft,kind:e.target.value})}>{['偏差','反例','候选','失效','待验证'].map(v=><option key={v}>{v}</option>)}</select></label>
   <label>发现了什么<textarea required maxLength={80} value={draft.title} onChange={e=>edit({...draft,title:e.target.value})}/></label></>
   :<><b>{events[draft.id]?.title}</b><p>{events[draft.id]?.reason}</p>
   <label>判断<select value={draft.status} onChange={e=>edit({...draft,status:e.target.value})}>{['待复查','已确认','已排除'].map(v=><option key={v} value={v}>{v==='已确认'&&events[draft.id]?.proposal?'确认并应用节点提案':v}</option>)}</select></label></>}
   <label>依据与适用范围<textarea required maxLength={450} value={reason} onChange={e=>why(e.target.value)} rows={3}/></label>
   {err&&<p role="alert">{err}</p>}
   <button className="primary" disabled={saving}>保存到当前项目</button>
  </form></div>}
 </div>
}
