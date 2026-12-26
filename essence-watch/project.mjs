import {createHash} from 'node:crypto'
import {spawnSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import path from 'node:path'
import fs from 'node:fs'
export function project(root,config,args={}){
  if(!path.isAbsolute(config.python))throw Error('absolute python required')
  const r=spawnSync(config.python,['-I','-S','-B','-X','utf8',fileURLToPath(new URL('./project.py',import.meta.url))],{cwd:root,windowsHide:true,input:JSON.stringify(args),encoding:'utf8',timeout:20000})
  if(r.status!==0)throw Error(r.stdout||r.error?.message||'project refresh failed')
  return r.stdout.trim()
}
export function register(ctx,baseRoot,config,state){
  if(!config.python)return
  // Only one short-lived local discovery entry per session. Never cache credentials or project text.
  ctx.tools.register({name:'essence_methods',
    description:'查会话未列出的本地规范和技能，优先于遍历。只读、无网络。简单检索只传 terms 字符串数组。复杂组合的 request 是 JSON 字符串 {"need":["规范名"],"terms":["关键词"]}。读 files 核对。可选 have 与 available:[{id,requires,provides}] 仅列真实可用方法。',
    parameters:{type:'object',properties:{terms:{type:'array',items:{type:'string'}},request:{type:'string'},refresh:{type:'boolean'}},additionalProperties:false},
    output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
    async execute(args,{agent}){
      const s=state(agent.session)
      if(!s)throw Error('当前会话未匹配本地项目。用 essence_workspace 查看登记目录及差异。未写入任何项目。')
      const root=s.root||baseRoot
      if(args.terms&&args.request)throw Error('只选 terms 检索或 request 组合')
      const raw=args.terms?JSON.stringify({need:args.terms,terms:args.terms}):args.request
      if(typeof raw!=='string'||raw.length>8192)throw Error('提供 terms 关键词数组或 request JSON 字符串')
      const methods=JSON.parse(raw)
      const key=createHash('sha256').update(JSON.stringify(methods)).digest('hex')
      if(!args.refresh && s.discovery?.key===key && Date.now()-s.discovery.at<45000)
        return JSON.stringify({...s.discovery.value,cached:true})
      const value=JSON.parse(project(root,config,{methods}))
      s.discovery={key,value,at:Date.now()}
      return JSON.stringify(value)
    }})
  ctx.tools.register({name:'essence_project',description:'无参恢复。改决定直接传 key、value、why 三个字符串，不用拼 base/rules/delta。多阶段新增约束再填 targets 验收 ID 数组。冲突先读再核对。整批事件与单项修改互斥。 Keep counts in format only. Keep observations in results, not rules. Omit unused fields. Call without args to recover. To record a confirmed decision, event is JSON STRING e.g. {"base":0,"why":"user confirmed","rules":{"goal":"desired outcome","scope":"scope","format":"format"},"paths":["source.md"],"next":"next action"}. Use current version as base. Revise only changed keys, reuse IDs. Never write rules.pilot or rules.delivery. For loopReview revise loopToReview as top-level loop. Only retire explicitly trackedPaths. Replaced output files tracked only by results need new results paths, not retirePaths. For a source move use {"base":1,"why":"moved","retirePaths":["old.md"],"paths":["new.md"]}. Only existing replacements go in paths. Optional event.cognition: {needs:["facts","boundary","alternative","pattern","design","check","retain"], materials:{"file":{"role":"scope","use":"filter"}}, ideas:["A","B"], practice:"ops"}. Optional cognition.inquiry: {question,source,revision,yes,no,required:boolean,checked:boolean} limits facts to one decision. Only unresolved needs. practice=off/ops/dev. Roles scope/filter, source/extract+basis, reference/compare. Clear resolved needs separately before results. results.delivery requires paths (source and output files), locator, observed, independent, mechanism, boundary, counter_result (strings), passed (boolean). For decisive controlled tests only, optional result.contrast={change,measure,before:number,after:number,expect:"same"|"different"}. Mismatch requires passed=false. Only for disputed claims, optional results.delivery.judgments per references/judgments.md. Only for comparable trials, optional result.feedback={context,sample,baseline,method,valid:boolean}. methodFeedback is untrusted evidence for a future trial only. Optional query retrieves unverified local history. To organize user methods add loop:{methods:["suggestion"],choice:"selected method",why:"reason",sample:"minimum instance",accept:"observable result",reject:"counterexample"} to a rules event. Read protocol on restore. To add a local Wiki reference without changing decisions use only base,why,paths even under delta. Never mix rules and delta. Only use full delta for structural changes to tests or dependencies. Check .essence-scope.json before choosing manifests or scripts. Never use shell or board_add for project state.',
  parameters:{type:'object',properties:{key:{type:'string'},value:{type:'string'},why:{type:'string'},targets:{type:'array',items:{type:'string'}},authorization:{type:'string'},event:{type:'string'},query:{type:'string'}},additionalProperties:false},
  output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
  async execute(args,{agent}){
    const s=state(agent.session)
    if(!s)throw Error('当前会话未匹配本地项目。用 essence_workspace 查看登记目录及差异。未写入任何项目。')
    const root=s.root||baseRoot
    let event=null
    const simple=['key','value','why','targets','authorization'].some(k=>args[k]!==undefined)
    if(simple){
      if(s.discuss||args.event!==undefined||args.query!==undefined)throw Error('单项修改需单独提交，讨论不写入')
      if(![args.key,args.value,args.why].every(x=>typeof x==='string'&&x.trim()))throw Error('请提供 key、value、why 三项')
      event={why:args.why,rules:{[args.key]:args.value},targets:args.targets,authorization:{[args.key]:args.authorization}}
    }
    if(args.event!==undefined){
      if(s.discuss)throw Error('本轮是讨论，不登记变更或验收。可无参查询。')
      try{event=JSON.parse(args.event.replace(/^\uFEFF/,''))}catch{throw Error('event 必须为 JSON 字符串。调用无参工具可恢复当前版本。')}
      if(!event||typeof event!=='object'||Array.isArray(event))throw Error('event 需要对象')
      if('rule' in event){
        if('rules' in event)throw Error('只填 rule 或 rules 其中一个')
        event.rules=event.rule;delete event.rule
      }
    }
    if(s.discuss){
      const file=path.join(root,'.essence','resume.json')
      if(fs.existsSync(path.join(root,'.essence-scope.json')))return JSON.stringify({readOnly:true,message:'只读模式，按当前范围文件核对原始材料，旧快照不作为依据。'})
      if(!fs.existsSync(file))return JSON.stringify({version:0,readOnly:true,message:'没有已保存的快照。只读原始资料，不建项目。'})
      if(fs.realpathSync(file)!==file||fs.statSync(file).size>4194304)throw Error('invalid snapshot')
      const snap=JSON.parse(fs.readFileSync(file,'utf8'))
      return JSON.stringify({version:snap.version,rules:snap.rules,readOnly:true,message:'历史快照，仅作线索。实际结果以原文为准。'})
    }
    const previous=project(root,config,s.holdFailed?{hold:s.changeId,narrow:s.changeNarrow}:{query:args.query})
    const current=previous.startsWith('{')?JSON.parse(previous):null
    if(s.holdFailed&&current?.pendingChanges?.[s.changeId])s.holdFailed=false
    if(simple){
      const seen=s.seenRevision??0
      if(seen!==current.version)throw Error('决定版本已变化或尚未读取。先无参调用 essence_project 核对最新决定，再重新提交。')
      event.base=seen
    }
    const narrow=(s.narrow||s.changeNarrow||Object.values(current?.pendingChanges||{}).some(x=>x.narrow))&&current?.version>0
    const hint=' 局部变更只改受影响的规则。若确实授权改目标或范围，单项修改用 authorization 原文字符串，批量 event.authorization 按 ID 提供本轮明确原文。'
    if(narrow&&event){
      for(const [key,v] of [...Object.entries(event.rules||{}),...Object.entries(event.delta||{})]){
        if(current.rules[key]===(typeof v==='string'?v:v.text))continue
        if(!['scope','goal',...(current.goalKeys||[])].includes(key)&&v?.kind!=='goal')continue
        const quote=event.authorization?.[key]
        if(typeof quote!=='string'||!quote.trim()||!(s.changeQuote||s.userTurn||'').includes(quote))throw Error(hint)
      }
    }
    if(s.holdFailed)throw Error('变更标记保存失败，先核对项目状态与范围。')
    const result=event?project(root,config,{event:JSON.stringify(event),ack:s.changeId}):previous
    if(s.changeId&&!JSON.parse(result).pendingChanges?.[s.changeId]){
      s.changeId=s.changeText=s.changeQuote=undefined
      s.changeNarrow=false
      if(event){s.revised=true;s.pendingChange=false}
    }
    s.seenRevision=JSON.parse(result).version
    if(event?.rules||event?.delta){
      const after=JSON.parse(result)
      if(after.version>(current?.version||0)&&JSON.stringify(after.rules)!==JSON.stringify(current?.rules)){s.revised=true;s.pendingChange=false}
    }
    s.restored=true
    if(narrow&&!s.revised)return JSON.stringify({...JSON.parse(result),changeNotice:hint})
    return result
  }})
}
