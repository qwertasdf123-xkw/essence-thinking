import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import path from 'node:path'
export function project(root,config,args={}){
  if(!path.isAbsolute(config.python))throw Error('absolute python required')
  const r=spawnSync(config.python,['-I','-S','-B','-X','utf8',fileURLToPath(new URL('./project.py',import.meta.url))],{cwd:root,windowsHide:true,input:JSON.stringify(args),encoding:'utf8',timeout:20000})
  if(r.status!==0)throw Error(r.stdout||r.error?.message||'project refresh failed')
  return r.stdout.trim()
}
export function register(ctx,root,config,state){
  if(!config.python)return
  // Only one short-lived local discovery entry per session. Never cache credentials or project text.
  ctx.tools.register({name:'essence_methods',
    description:'Only for a capability gap. Read-only local project lookup, no network. request is JSON string {"need":["checked"],"have":["input"],"available":[{"id":"tool","requires":["input"],"provides":["checked"]}],"terms":["inspect"]}. Use session methods first. Candidates need inspection. Gap is not proof of absence.',
    parameters:{type:'object',properties:{request:{type:'string'},refresh:{type:'boolean'}},required:['request'],additionalProperties:false},
    output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
    async execute(args,{agent}){
      const s=state(agent.session)
      if(!s)throw Error('outside configured project')
      if(typeof args.request!=='string'||args.request.length>8192)throw Error('short method request required')
      const methods=JSON.parse(args.request)
      const key=createHash('sha256').update(JSON.stringify(methods)).digest('hex')
      if(!args.refresh && s.discovery?.key===key && Date.now()-s.discovery.at<45000)
        return JSON.stringify({...s.discovery.value,cached:true})
      const value=JSON.parse(project(root,config,{methods}))
      s.discovery={key,value,at:Date.now()}
      return JSON.stringify(value)
    }})
  ctx.tools.register({name:'essence_project',description:'Long project state, managed wiki and kanban. Call without args to recover. To record a confirmed decision, event is JSON STRING e.g. {"base":0,"why":"user confirmed","rules":{"goal":"desired outcome","scope":"scope","format":"format"},"paths":["source.md"],"next":"next action"}. Use current version as base. Revise only changed keys, reuse IDs. After moving outputs use {"base":1,"why":"moved","retirePaths":["old.md"],"paths":["new.md"]}. Only existing replacements go in paths. Optional event.cognition: {needs:["facts","boundary","alternative","pattern","design","check","retain"], materials:{"file":{"role":"scope","use":"filter"}}, ideas:["A","B"], practice:"ops"}. Optional cognition.inquiry: {question,source,revision,yes,no,required:boolean,checked:boolean} limits facts to one decision. Select only current needs, [] clears; use the returned route.active together. Optional query retrieves unverified local history. To organize user methods add loop:{methods:["suggestion"],choice:"selected method",why:"reason",sample:"minimum instance",accept:"observable result",reject:"counterexample"} to a rules event. Full board.py delta/results also accepted. Never use shell or board_add for project state.',
  parameters:{type:'object',properties:{event:{type:'string'},query:{type:'string'}},additionalProperties:false},
  output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
  async execute(args,{agent}){
    if(!state(agent.session))throw Error('outside configured project')
    const s=state(agent.session)
    let event=null
    if(args.event!==undefined){
      try{event=JSON.parse(args.event.replace(/^\uFEFF/,''))}catch{throw Error('event 必须为 JSON 字符串。调用无参工具可恢复当前版本。')}
      if(!event||typeof event!=='object'||Array.isArray(event))throw Error('event 需要对象')
    }
    const previous=project(root,config,{query:args.query})
    const current=previous.startsWith('{')?JSON.parse(previous):null
    const narrow=s.narrow&&current
    const hint=' 局部变更，先仅提交直接受影响的规则，再编辑文件。交付数量不改变业务范围。保留其余目标与约束，在原范围内拆分。若确实授权改目标或范围，event.authorization 按 ID 提供本轮明确原文。'
    if(narrow&&event){
      for(const [key,v] of Object.entries(event.rules||event.delta||{})){
        if(current.rules[key]===(typeof v==='string'?v:v.text))continue
        if(!['scope','goal'].includes(key))continue
        const quote=event.authorization?.[key]
        if(typeof quote!=='string'||!quote.trim()||!s.userTurn.includes(quote))throw Error(hint)
      }
    }
    const result=event?project(root,config,args):previous
    if(event?.rules||event?.delta){
      const after=JSON.parse(result)
      if(after.version>(current?.version||0)&&JSON.stringify(after.rules)!==JSON.stringify(current?.rules))s.revised=true
    }
    state(agent.session).restored=true
    if(narrow&&!s.revised)return JSON.stringify({...JSON.parse(result),changeNotice:hint})
    return result
  }})
}
