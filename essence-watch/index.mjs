import {syncBoard} from './kanban.mjs'
import {drafts} from './drafts.mjs'
import fs from 'node:fs'
import path from 'node:path'
import { createHash } from 'node:crypto'

export const name='essence-watch'
export const inject=['agents','workingDirectory','systemPrompt','tools']
const hash=b=>createHash('sha256').update(b).digest('hex')
const limit=8*1024*1024
function inside(root,f) {
  const file=fs.realpathSync(path.resolve(root,f))
  const rel=path.relative(root,file)
  if(rel.startsWith('..')||path.isAbsolute(rel)) throw Error('out of scope')
  return file
}
export function inspect(root){
  const f=path.join(root,'.essence','project.json')
  if(!fs.existsSync(f))return {rev:-1,state:'absent'}
  try {
    const file=inside(root,f)
    if(fs.statSync(file).size>limit)throw Error('large')
    const data=JSON.parse(fs.readFileSync(file,'utf8'))
    if(!Number.isSafeInteger(data.revision)||!data.context_items||!data.evidence)throw Error('invalid')
    let total=0,checked=0
    const seen=new Set()
    for(const [k,v] of Object.entries(data.evidence)){
      if(data.context_items[k]?.retired)continue
      if(!v.files||!Object.keys(v.files).length)throw Error('missing')
      for(const [key,expected] of Object.entries(v.files)){
        if(seen.has(key+':'+expected))continue
        seen.add(key+':'+expected)
        if(++checked>100)throw Error('limit')
        const file=inside(root,key)
        const stat=fs.statSync(file)
        total+=stat.size
        if(!stat.isFile()||total>limit)throw Error('limit')
        if(hash(fs.readFileSync(file))!==expected)return {rev:data.revision,state:'drift'}
      }
    }
    return {rev:data.revision,state:checked?'observed':'pending'}
  } catch {return {rev:-2,state:'unknown'}}
}
export function notice(status,flags=[]){
  const base='Essence 项目：只要答复涉及本项目事实，即使只写一句，也先运行 board.py --check 并核对相关原文。决定变化更新项目，讨论不当决定。'
  const alert={drift:'已登记依据的内容已变化，旧验收失效。不要沿用上轮数值或宣称可交付。回读变化原文，核对成品和当前约束，未解决的冲突明确告知用户。',
    unknown:'依据检查不完整，不得据此确认可交付。',absent:'未见项目记录。多轮项目按 project.md 建立记录。',pending:'尚未登记核验依据。',observed:'登记文件未发现变化，此项不证明业务正确。'}
  return base+alert[status.state]+(flags.includes('compact')?'会话已压缩，恢复项目决定。':'')+(flags.includes('change')?'疑似需求变化，核实生效范围。':'')+(flags.includes('correction')?'疑似用户纠错，保留反例，勿自动晋升。':'')
}
function record(root,s,kind,rev){
  const dir=path.join(root,'.essence','watch')
  try {
    for (const p of [path.dirname(dir),dir]){
      if(!fs.existsSync(p))fs.mkdirSync(p)
      if(fs.lstatSync(p).isSymbolicLink()||inside(root,p)!==p)throw Error('not local')
    }
    const row={kind,revision:rev,source:s.source,seq:s.seq,turn:s.turn,at:new Date().toISOString(),status:'unverified'}
    const id=hash([s.source,s.seq,s.turn,kind,rev].join(':')).slice(0,28)
    fs.writeFileSync(path.join(dir,id+'.json'),JSON.stringify(row)+'\n',{flag:'wx',mode:0o600})
  }catch(e){if(e.code!=='EEXIST')console.warn('essence-watch: capture unavailable')}
}
export function apply(ctx){
  const configured=process.env.ESSENCE_PROJECT_ROOT
  if(!configured||!path.isAbsolute(configured))return
  const root=fs.realpathSync(configured)
  const states=new WeakMap()
  function state(session){
    try{
      if(ctx.workingDirectory.host?.(session)||fs.realpathSync(ctx.workingDirectory.get(session))!==root)return
      if(!states.has(session))states.set(session,{source:hash(String(session.id)).slice(0,20),seq:0,turn:0,flags:new Set()})
      return states.get(session)
    }catch{return}
  }
  ctx.on('session/event',(session,e)=>{
    if(!['compaction/summary','tool/result','user/message'].includes(e.type))return
    const s=state(session)
    if(!s)return
    s.seq=e.seq
    const emit=k=>{s.flags.add(k);record(root,s,k,s.before??-1)}
    if(e.type==='compaction/summary')emit('compact')
    if(e.type==='tool/result'&&e.data.message?.isError)emit('tool-error')
    if(e.type==='user/message'&&e.data.source?.kind==='user'){
      const t=Array.isArray(e.data.content)?e.data.content.filter(b=>b.type==='text').map(b=>b.text).join(' '):''
      if(/改成|变更|取消之前|确定一件|定了|必须|改为/.test(t))emit('change')
      if(/搞错|错了|漏了|误解|不符合|又犯|不对/.test(t))emit('correction')
      if(/以后都|通用原理|下次也|可复用|沉淀/.test(t))emit('pattern-lead')
    }
  })
  ctx.on('agent/pre-step',async({agent,turn,signal},next)=>{
    const d=await next()
    if(d.kind==='reject'||signal.aborted)return d
    const s=state(agent.session)
    if(s){
      if(s.turn!==turn||s.before===undefined){s.turn=turn;s.before=inspect(root).rev}
      const status=inspect(root)
      if(['drift','unknown'].includes(status.state)&&!s.flags.has(status.state)){
        record(root,s,status.state,status.rev)
        s.flags.add(status.state)
      }
    }
    return d
  },{prepend:true})
  ctx.systemPrompt.context({name:'essence-watch:status',order:490,required:true,interpolate:false,
    text:({agent})=>{
      const s=agent&&state(agent.session)
      return s?notice(inspect(root),[...s.flags]):''
    }})
  ctx.on('agent/turn-stopping',async({agent,turn,signal})=>{
    if(signal.aborted)return
    const s=state(agent.session)
    if(!s)return
    s.turn=turn
    const x=inspect(root)
    if(s.flags.has('change')&&x.rev===s.before)record(root,s,'possible-missed-update',x.rev)
    if(['drift','unknown'].includes(x.state))record(root,s,'unresolved-'+x.state,x.rev)
    try{drafts(root)}catch{console.warn('essence-watch: failed to stage draft')}
    try{await syncBoard(ctx,agent,root,inspect)}catch{record(root,s,'kanban-sync-failed',x.rev);console.warn('essence-watch: check board sync')}
    s.flags.clear()
    s.before=undefined
  })
}
