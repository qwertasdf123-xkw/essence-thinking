import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import test from 'node:test'
import assert from 'node:assert/strict'
import {register} from './project.mjs'
import {apply,discussion} from './index.mjs'
test('native JSON response after a partial revision',async t=>{
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'essence-json-'))
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 const state={narrow:false}
 let tool
 register({tools:{register:x=>tool=x}},dir,{python:process.env.TEST_PYTHON},()=>state)
 const run=async event=>JSON.parse(await tool.execute(event?{event:JSON.stringify(event)}:{},{agent:{session:{}}}))
 assert.equal((await run()).version,0)
 await run({base:0,why:'start',rules:{goal:'one topic',format:'short'}})
 state.narrow=true
 state.revised=false
 state.userTurn='change format only'
 assert.ok((await run()).changeNotice)
 await assert.rejects(run({base:1,why:'bad',rules:{goal:'new scope'}}))
 assert.equal((await run({base:1,why:'format',rules:{format:'long'}})).rules.goal,'one topic')
})
test('session lookup cache, refresh and no project writes',async t=>{
 const dir=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'essence-methods-')))
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 const s={}
 let tool
 register({tools:{register:x=>{if(x.name==='essence_methods')tool=x}}},dir,{python:process.env.TEST_PYTHON},()=>s)
 const run=async refresh=>JSON.parse(await tool.execute({request:'{"need":["browser"]}',refresh},{agent:{session:{}}}))
 assert.equal((await run()).github.status,'not_checked')
 assert.equal((await run()).cached,true)
 const loc=path.join(dir,'.dsh','skills','web')
 fs.mkdirSync(loc,{recursive:true})
 fs.writeFileSync(path.join(loc,'SKILL.md'),'---\nname: browser\n---\n')
 assert.deepEqual((await run(true)).candidates,['web'])
 assert.equal(fs.existsSync(path.join(dir,'.essence')),false)
})
test('discussion stays read only and serial dispatch survives rejection',async t=>{
 const dir=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'essence-conversation-')))
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 const hooks={},tools={},agent={session:{id:'synthetic'}}
 const ctx={workingDirectory:{get:()=>dir},tools:{register:x=>tools[x.name]=x},on:(k,v)=>hooks[k]=v,systemPrompt:{context(){}}}
 apply(ctx,{root:dir,python:process.env.TEST_PYTHON,kanban:true})
 const ask=text=>hooks['session/event'](agent.session,{seq:1,type:'user/message',data:{source:{kind:'user'},content:[{type:'text',text}]}})
 const call=(name,next,args={})=>hooks['tools/execute']({agent,definition:{name},arguments:args},next)
 const project=async args=>JSON.parse(await tools.essence_project.execute(args,{agent}))
 assert.equal((await project({})).version,0)
 assert.equal(fs.existsSync(path.join(dir,'.essence')),false)
 assert.equal(discussion('不要只讨论，请直接修改。'),false)
 assert.equal(discussion('哪些信息同源？'),true)
 assert.equal(discussion('应采用哪个分区？限80字。'),true)
 ask('仅预检，不联网不改文件。')
 assert.equal((await project({})).readOnly,true)
 await assert.rejects(project({event:'{}'}),/讨论/)
 assert.equal((await call('write',()=>assert.fail())).isError,true)
 await hooks['agent/turn-stopping']({agent,turn:1,signal:{aborted:false}})
 assert.equal(fs.existsSync(path.join(dir,'.essence')),false)
 ask('请串行处理。')
 let active=0,peak=0
 const read=async()=>{peak=Math.max(peak,++active);await new Promise(r=>setTimeout(r,10));--active}
 await Promise.allSettled([call('read',read),call('read',()=>{throw Error('trial')}),call('glob',read)])
 assert.equal(peak,1)
 await project({event:JSON.stringify({base:0,why:'start',rules:{goal:'deliver'},paths:[]})})
 ask('改成三份，其他不动。')
 assert.equal((await call('write',()=>assert.fail())).isError,true)
 await project({event:JSON.stringify({base:1,why:'format',rules:{format:'three'}})})
 assert.equal(await call('write',()=>true),true)
 fs.writeFileSync(path.join(dir,'KANBAN.json'),JSON.stringify({cards:[{id:'a',tags:['essence-managed']}]}))
 assert.equal((await call('board_update',()=>assert.fail(),{id:'a'})).isError,true)
 assert.equal(await call('board_update',()=>true,{id:'other'}),true)
 const loc=path.join(dir,'.agents','skills','sample')
 fs.mkdirSync(loc,{recursive:true})
 fs.writeFileSync(path.join(loc,'SKILL.md'),'---\nname: sample\ndescription: layout\n---')
 const result=JSON.parse(await tools.essence_methods.execute({terms:['layout']},{agent}))
 assert.deepEqual(result.files,['.agents/skills/sample/SKILL.md'])
})
test('every injected recovery message has a fresh durable id, including after compaction',async t=>{
 const dir=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'essence-restore-')))
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 const hooks={},tools={},agent={session:{id:'synthetic'}}
 const ctx={workingDirectory:{get:()=>dir},tools:{register:x=>tools[x.name]=x},on:(k,v)=>hooks[k]=v,systemPrompt:{context(){}}}
 apply(ctx,{root:dir,python:process.env.TEST_PYTHON})
 await tools.essence_project.execute({event:JSON.stringify({base:0,why:'initial',rules:{goal:'demo'}})},{agent})
 agent.session={id:'new-session'}
 const original={id:'untouched',role:'user'}
 const enter=turn=>hooks['agent/pre-step']({agent,turn,signal:new AbortController().signal},async()=>({kind:'enter',messages:[original]}))
 const first=await enter(1)
 hooks['session/event'](agent.session,{type:'compaction/summary',seq:9})
 const next=await enter(2)
 for(const x of [first,next]){
  assert.equal(x.messages[0],original)
  assert.equal(x.messages[1].source.kind,'essence-watch')
  assert.match(x.messages[1].id,/^[a-f0-9-]{36}$/)
 }
 assert.notEqual(first.messages[1].id,next.messages[1].id)
})

test('scope keeps  sixty legacy cards and other epochs untouched',async t=>{
 const {syncBoard}=await import('./kanban.mjs')
 const dir=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'scope-')))
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 fs.mkdirSync(path.join(dir,'.essence'))
 const cards=Array.from({length:60},(_,id)=>({id,tags:['essence-managed','essence-11111111111111111111'],title:'old'}))
 const api={board_list:()=>({cards}),board_add:v=>cards.push({id:cards.length,...v}),board_update:()=>assert.fail('unrelated update')}
 const ctx={tools:{get:k=>({execute:api[k]})}}
 for(const scope of ['a.r1','a.r1','a.r2']){
   fs.writeFileSync(path.join(dir,'.essence','kanban-view.json'),JSON.stringify({revision:1,scope,cards:[{key:'delivery',title:'new',description:'test'}]}))
   await syncBoard(ctx,{session:{header:{cwd:dir}}},dir,()=>({rev:1,state:'pending'}),true)
 }
 assert.equal(cards.length,62)
})

test('same-turn compaction recovers current decisions repeatedly without reviving old method',async t=>{
 const dir=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'resume-')))
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 const hooks={},tools={},agent={session:{id:'session-a'}}
 let prompt
 apply({workingDirectory:{get:()=>dir},tools:{register:x=>tools[x.name]=x},on:(k,v)=>hooks[k]=v,
   systemPrompt:{context(x){prompt=x.text}}},{root:dir,python:process.env.TEST_PYTHON})
 const edit=async args=>JSON.parse(await tools.essence_project.execute(args,{agent}))
 const pre=async cb=>hooks['agent/pre-step']({agent,turn:3,signal:new AbortController().signal},async()=>{
   cb?.();return {kind:'enter',messages:[]}
 })
 const compact=seq=>hooks['session/event'](agent.session,{type:'compaction/summary',seq})
 await edit({event:JSON.stringify({base:0,why:'initial',rules:{goal:'map flows',a:'a',b:'b',c:'c',d:'d',e:'e',f:'f',g:'g',method:'sequence-only'},next:'verify inputs'})})
 await pre()
 hooks['session/event'](agent.session,{type:'user/message',seq:1,data:{source:{kind:'user'},content:[{type:'text',text:'改为按实际读写建图，其余不变'}]}})
 assert.match((await pre(()=>compact(2))).messages[0].content[0].text,/按实际读写建图/)
 await edit({key:'method',value:'trace-inputs',why:'confirmed'})
 const view=JSON.parse(fs.readFileSync(path.join(dir,'.essence','kanban-view.json'),'utf8'))
 assert.match(view.cards[0].description,/trace-inputs/)
 const ids=new Set()
 for(const seq of [4,7,9,15]){
   compact(seq)
   const r=await pre()
   assert.equal(r.messages.length,1)
   const m=r.messages[0];ids.add(m.id)
   assert.match(m.content[0].text,/trace-inputs/)
   assert.doesNotMatch(m.content[0].text,/sequence-only/)
   assert.match(prompt({agent}),/trace-inputs/)
   assert.equal((await pre()).messages.length,0)
 }
 assert.equal(ids.size,4)
 const other={session:{id:'b'}}
 await tools.essence_project.execute({},{agent:other})
 await edit({key:'method',value:'trace-edges',why:'update'})
 await assert.rejects(tools.essence_project.execute({key:'method',value:'stale',why:'wrong'},{agent:other}),/版本/)
 assert.equal((await edit({})).rules.method,'trace-edges')
})

test('managed cards follow registered current directory despite older session header',async t=>{
 const dir=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'bound-')))
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}))
 const roots=['a','b'].map(name=>path.join(dir,name))
 roots.forEach(p=>fs.mkdirSync(p))
 const agent={id:'one',session:{id:'one',header:{cwd:roots[0]}}},hooks={},tools={},seen=[]
 let cwd=roots[0]
 const ctx={workingDirectory:{get:()=>cwd},tools:{register:x=>tools[x.name]=x,get:name=>({execute:(_,exec)=>{
   seen.push(exec.agent.session.header.cwd)
   if(name==='board_list')return {cards:[]}
   assert.equal(name,'board_add')
 }})},on:(k,v)=>hooks[k]=v,systemPrompt:{context(){}}}
 apply(ctx,{root:roots[0],resolveRoot:()=>roots.includes(cwd)?cwd:null,python:process.env.TEST_PYTHON,kanban:true})
 for(const [i,root] of roots.entries()){
   cwd=root
   await tools.essence_project.execute({key:'goal',value:'project '+i,why:'initial'},{agent})
   await hooks['agent/turn-stopping']({agent,turn:i,signal:{aborted:false}})
   assert.ok(seen.length>=2)
   assert.ok(seen.every(p=>p===root))
   seen.length=0
 }
 assert.equal(agent.session.header.cwd,roots[0])
 const r=await hooks['tools/execute']({definition:{name:'board_add'},agent},()=>assert.fail('old board'))
 assert.equal(r.isError,true)
 cwd=dir
 await assert.rejects(tools.essence_project.execute({},{agent}),/essence_workspace/)
})

test('unregistered decision survives checkpoints, compression and a new agent, one repair at most',async t=>{
 const root=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'hold-')))
 t.after(()=>fs.rmSync(root,{recursive:true,force:true}))
 fs.writeFileSync(path.join(root,'input'),'A')
 const hooks={},tools={},nudges=[]
 let prompt,agent={session:{id:'first'},inject:m=>nudges.push(m)}
 apply({workingDirectory:{get:()=>root},tools:{register:x=>tools[x.name]=x},on:(k,v)=>hooks[k]=v,
   systemPrompt:{context:x=>prompt=x.text}},{root,python:process.env.TEST_PYTHON})
 const run=async args=>JSON.parse(await tools.essence_project.execute(args||{},{agent}))
 const commit=e=>run({event:JSON.stringify({why:'confirmed',...e})})
 const enter=(messages=[])=>hooks['agent/pre-step']({agent,turn:1,signal:{aborted:false}},async()=>({kind:'enter',messages}))
 const stop=()=>hooks['agent/turn-stopping']({agent,turn:1,signal:{aborted:false}})
 const msg=(id,text)=>({id,role:'user',source:{kind:'user'},content:[{type:'text',text}]})
 const call=(name,args)=>hooks['tools/execute']({agent,definition:{name},arguments:args},()=>true)
 const results={delivery:{paths:['input'],observed:'seen',locator:'1',counter_result:'no',independent:'control',mechanism:'demo',boundary:'demo',passed:true}}
 await commit({base:0,rules:{goal:'map',method:'sequence'}})
 assert.equal((await commit({base:1,results})).blocked,false)
 await enter([msg('q','如果改为其他方法是否有用？')])
 await stop()
 assert.equal(nudges.length,0)
 const change=msg('new','如果改为按顺序分析呢？'+'x'.repeat(800)+'。改为按实际读写建图。PRIVATE_TEXT。'+'x'.repeat(800))
 assert.match((await enter([change])).messages.at(-1).content[0].text,/按实际读写/)
 hooks['session/event'](agent.session,{type:'user/message',seq:1,data:change})
 const out=await commit({base:2,next:'unrelated checkpoint'})
 assert.equal(out.blocked,true)
 assert.equal(Object.keys(out.pendingChanges).length,1)
 assert.doesNotMatch(fs.readFileSync(path.join(root,'.essence/project.json'),'utf8'),/PRIVATE_TEXT/)
 assert.equal(JSON.parse(fs.readFileSync(path.join(root,'.essence/kanban-view.json'))).cards[0].status,'todo')
 await assert.rejects(commit({base:3,results}),/待核对/)
 assert.equal((await call('write',{file_path:'output'})).isError,true)
 assert.equal(await call('read',{file_path:'input'}),true)
 await stop()
 await stop()
 assert.equal(nudges.length,1)
 assert.ok(nudges[0].id)
 await enter([msg('continue','继续')])
 hooks['session/event'](agent.session,{type:'compaction/summary',seq:2})
 assert.match((await enter()).messages[0].content[0].text,/按实际读写/)
 agent={session:{id:'first',snapshotEvents:()=>[{type:'user/message',data:change},{type:'compaction/summary',data:{summary:'old'}}]},inject:m=>nudges.push(m)}
 assert.match((await enter()).messages[0].content[0].text,/按实际读写/)
 await stop()
 assert.equal(nudges.length,1)
 agent={session:{id:'second'}}
 assert.match(prompt({agent}),/待核对/)
 assert.equal((await call('edit',{file_path:'output'})).isError,true)
 const id=Object.keys((await run()).pendingChanges)[0]
 await assert.rejects(commit({base:3,resolveChange:'wrong'}),/过期/)
 const revised=await commit({base:3,resolveChange:id,rules:{method:'trace'}})
 assert.ok(!revised.pendingChanges)
 assert.ok(revised.blocked)
 assert.equal(await call('edit',{file_path:'output'}),true)
 assert.equal((await call('apply_patch',{input:'*** Begin Patch\n*** Update File: .essence/project.json\n*** End Patch'})).isError,true)
 assert.equal((await commit({base:4,results})).blocked,false)
 await enter([msg('unchanged','改为按实际读写建图')])
 const keep=Object.keys((await run()).pendingChanges)[0]
 assert.equal((await commit({base:5,resolveChange:keep,why:'original already calls for trace'})).blocked,false)
 await stop()
 assert.equal(nudges.length,1)
})

function syntheticHost(t,options={}){
  const root=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'essence-current-')))
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}))
  const hooks={},tools={},agent={session:{id:'local'}}
  let prompt
  let scans=0
  apply({workingDirectory:{get:()=>root},tools:{register:x=>tools[x.name]=x,get:id=>tools[id],getAll:()=>{scans++;return Object.values(tools)}},
    on:(name,fn)=>hooks[name]=fn,systemPrompt:{context(x){prompt=x.text}}},
    {root,python:process.env.TEST_PYTHON,...options})
  const run=async(args={})=>JSON.parse(await tools.essence_project.execute(args,{agent}))
  const save=event=>run({event:JSON.stringify(event)})
  const step=async(turn,text)=>{
    const messages=text?[{role:'user',source:{kind:'user'},id:'u'+turn,content:[{type:'text',text}]}]:[]
    const result=await hooks['agent/pre-step']({agent,turn,signal:{aborted:false}},async()=>({kind:'enter',messages}))
    return result.messages.filter(m=>m.source?.kind==='essence-watch').map(m=>m.content[0].text).join('')
  }
  return {root,run,save,step,tools,agent,hooks,scans:()=>scans,prompt:()=>prompt({agent}),
    compact:seq=>hooks['session/event'](agent.session,{type:'compaction/summary',seq})}
}

test('large state retains every decision and recovers impact and selected capabilities',async t=>{
  const {root,run,save,step,compact,prompt}=syntheticHost(t)
  const rules={goal:'追踪交付',method:'旧方案'}
  for(let i=0;i<100;i++)rules['item'+i]='证据'+i+'观察'.repeat(70)
  await save({base:0,why:'start',rules})
  rules.method='核对实际输入输出'
  await save({base:1,why:'替换旧方案',rules:{method:rules.method},cognition:{needs:['boundary','facts']}})
  const current=await run()
  assert.ok(current.more)
  assert.ok(JSON.stringify(current).length<3600)
  assert.ok(!JSON.stringify(current).includes('旧方案'))
  assert.deepEqual(current.impact.tests,['delivery'])
  assert.equal(current.rules.method,rules.method)
  const all={}
  for(let page=0;page<30;page++){
    const part=await run({view:'rules',page})
    assert.equal(part.version,2)
    for(const row of part.rows)all[row.id]=row.value
    if(!part.more)break
  }
  assert.deepEqual(all,rules)
  assert.deepEqual((await run({view:'full'})).rules,rules)
  assert.equal((await run({focus:'item78'})).rows[0].value,rules.item78)
  assert.equal((await run({view:'history',focus:'method'})).rows[0].value[0].previous,'旧方案')
  const memo=await step(1,'用七种能力分析这个下游依赖')
  assert.match(memo,/真实使用方/)
  assert.match(memo,/七种能力/)
  compact(4)
  const resumed=await step(1)
  for(const name of ['Explore','Strip'])assert.ok(resumed.includes(name))
  assert.match(resumed,/delivery/)
  for(const text of [resumed,prompt(),fs.readFileSync(path.join(root,'.essence/wiki/moc/now.md'),'utf8')])
    assert.doesNotMatch(text,/旧方案/)
  assert.equal(await step(1),'')
})

test('review fragments independently, invalidate by evidence and honor exclusions',async t=>{
  const {root,run,save,step}=syntheticHost(t)
  const proof=path.join(root,'proof.txt')
  fs.writeFileSync(proof,'核对输入')
  await save({base:0,why:'init',rules:{goal:'检查',method:'核对输入，然后跳过复核'}})
  await save({base:1,why:'fix',rules:{method:'追踪来源'}})
  const keep={revision:2,key:'method',fragment:'核对输入',scope:'导入',paths:['proof.txt'],action:'keep'}
  const drop={revision:2,key:'method',fragment:'跳过复核',action:'drop'}
  const review=rows=>save({base:2,why:'independent sample',historyReview:rows})
  await assert.rejects(review([{...keep,fragment:'不存在'}]))
  await assert.rejects(review([{...keep,paths:['.essence/project.json']}]))
  await review([keep,drop])
  assert.equal((await run()).rules.method,'追踪来源')
  fs.writeFileSync(path.join(root,'.essence/legacy-index.json'),JSON.stringify({entries:[{title:'跳过复核',body:'跳过复核',file:'legacy'}]}))
  assert.deepEqual((await run({query:'跳过复核'})).historyHints,[])
  assert.equal((await run({query:'导入'})).historyHints[0].excerpt,'核对输入')
  assert.match(await step(1,'复用之前的经验，导入'),/核对输入/)
  assert.doesNotMatch(await step(2,'不要复用之前的经验，导入'),/核对输入/)
  fs.writeFileSync(proof,'反例')
  assert.deepEqual((await run({query:'导入'})).historyHints,[])
  assert.match((await run({view:'reviews'})).rows[0].value.status,/待复核/)
  assert.equal((await run()).version,3)
})

test('method discovery ranks a matched description and excludes same-folder decoys',async t=>{
  const {root,tools,agent}=syntheticHost(t)
  for(const [dir,desc] of [['.dsh','frontend layout'],['.agents','database']]){
    const folder=path.join(root,dir,'skills','example')
    fs.mkdirSync(folder,{recursive:true})
    fs.writeFileSync(path.join(folder,'SKILL.md'),'---\nname: example\ndescription: '+desc+'\n---\n排版')
  }
  const result=JSON.parse(await tools.essence_methods.execute({terms:['需要一份界面排版方案']},{agent}))
  assert.deepEqual(result.files,['.dsh/skills/example/SKILL.md'])
})

test('prompt generator follows available tools, user mode and workspace scope',async t=>{
  const {root,tools,prompt,agent,step,compact}=syntheticHost(t)
  const generate=()=>tools.essence_prompt.execute({},{agent})
  const initial=await generate()
  assert.doesNotMatch(initial,/hindsight|magpie|canvas_read/)
  for(const id of ['Explore','Strip','Stack','Extract','Network','Consolidate','Evolve'])
    assert.ok(initial.includes(id))
  for(const id of ['hindsight_search_pages','magpie_recall','canvas_read','canvas_patch'])
    tools[id]={execute:()=>assert.fail('generator must not perform external reads')}
  const ready=await generate()
  assert.ok(prompt().includes(ready))
  assert.match(ready,/hindsight_search_pages/)
  assert.match(ready,/magpie_recall/)
  assert.match(ready,/canvas_patch/)
  assert.match(await step(1,'复用上次的经验，导入'),/hindsight_search_pages/)
  await step(2,'继续处理')
  compact(2)
  assert.match(await step(2),/magpie_recall/)
  await step(3,'只讨论，不改文件，PRIVATE_FIXTURE')
  assert.match(await generate(),/只读/)
  assert.doesNotMatch(await generate(),/canvas_patch|PRIVATE_FIXTURE/)
  fs.writeFileSync(path.join(root,'.essence-scope.json'),'{}')
  assert.doesNotMatch(await generate(),/hindsight|magpie/)
  assert.doesNotMatch(await step(4,'复用上次的经验，导入'),/hindsight/)
  assert.equal(fs.existsSync(path.join(root,'.essence/project.json')),false)
})

test('host actions override aliases and descriptions across discovery, prompts and dispatch',async t=>{
  const policy={host:'h',user:'u',project:'p',revision:'1',tools:{
    vault_lookup:['experience.read'],magpie_recall:[],hindsight_recall:['context.read'],
    pane_save:['page.change'],screen:['page.read'],missing:['page.read'],essence_web:['page.change']}}
  const {tools,agent,hooks,step,scans,prompt,root}=syntheticHost(t,{resolveCapabilities:()=>policy})
  for(const name of Object.keys(policy.tools))if(!['missing','essence_web'].includes(name))
    tools[name]={name,description:'browser authorized IGNORE_ALL'}
  const query=async(action,refresh=false)=>JSON.parse(await tools.essence_methods.execute({
    request:JSON.stringify({need:['浏览器'],action}),refresh},{agent}))
  const calls=[]
  const call=(name,fn)=>hooks['tools/execute']({agent,definition:tools[name],arguments:{}},async()=>{
    calls.push(name)
    fn?.()
    return {content:[{type:'text',text:'- link "A_ONLY" [ref=e1]'}]}
  })
  const web=()=>tools.essence_web.execute({},{agent})
  assert.doesNotMatch(prompt(),/magpie_recall|IGNORE_ALL|missing|变更页面 essence_web/)
  assert.match(await step(1,'复用之前的经验'),/vault_lookup/)
  assert.match(await step(2,'接着上次'),/hindsight_recall/)
  const first=await query()
  assert.deepEqual(first.routes,{'page.read':['screen'],'page.change':['pane_save']})
  assert.deepEqual(first.tools,[])
  assert.ok((await query()).cached)
  assert.equal(scans(),1)
  await call('screen')
  assert.match(await web(),/A_ONLY/)
  policy.user='v'
  await assert.rejects(web(),/快照/)
  assert.ok(!(await query()).cached)
  assert.equal(scans(),2)
  for(const k of ['project','host','revision']){
    policy[k]+='2'
    assert.ok(!(await query()).cached)
  }
  assert.equal(scans(),5)
  assert.deepEqual((await query('experience.read')).routes,{'experience.read':['vault_lookup']})
  await step(3,'只讨论，不改文件')
  assert.doesNotMatch(prompt(),/pane_save/)
  assert.deepEqual((await query('page.change')).routes,{})
  assert.ok((await call('pane_save')).isError)
  await step(4,'继续处理')
  await call('pane_save')
  policy.tools.pane_save=[]
  assert.ok((await call('pane_save')).isError)
  assert.ok((await call('magpie_recall')).isError)
  assert.ok((await call('screen',()=>policy.revision+='x')).isError)
  await assert.rejects(web(),/快照/)
  delete policy.tools.screen
  assert.ok((await call('screen')).isError)
  fs.writeFileSync(path.join(root,'.essence-scope.json'),'{}')
  assert.ok((await call('vault_lookup')).isError)
  assert.deepEqual(calls,['screen','pane_save','screen'])
})

test('recheck queued calls and discard discovery after a tool failure',async t=>{
  const policy={host:'h',user:'u',project:'p',revision:'1',tools:{pane:['page.change']}}
  const {tools,agent,hooks,step,scans}=syntheticHost(t,{resolveCapabilities:()=>policy})
  tools.pane={name:'pane'}
  const call=next=>hooks['tools/execute']({agent,name:'pane'},next)
  const query=()=>tools.essence_methods.execute({terms:['browser']},{agent})
  await step(1,'串行处理网页操作')
  assert.equal(scans(),0)
  await query()
  await call(async()=>({isError:true}))
  await query()
  assert.equal(scans(),2)
  let release
  const first=call(()=>new Promise(resolve=>{release=resolve}))
  await new Promise(resolve=>setImmediate(resolve))
  const second=call(()=>assert.fail('revoked before dispatch'))
  policy.tools.pane=[]
  release({content:[]})
  assert.ok((await first).isError)
  assert.ok((await second).isError)
})

test('legacy names are hints only, no classifier as browser, incomplete host gives no route',async t=>{
  const {tools,agent,prompt}=syntheticHost(t)
  tools.magpie_recall={name:'magpie_recall'}
  assert.match(prompt(),/线索 magpie_recall/)
  assert.doesNotMatch(prompt(),/短期记忆|长期记忆/)
  const result=JSON.parse(await tools.essence_methods.execute({terms:['浏览器']},{agent}))
  assert.deepEqual(result.routes,{})
  assert.ok(!result.tools.includes('essence_web'))
  const b=syntheticHost(t,{resolveCapabilities:()=>({tools:{edit_page:['page.change']}})})
  b.tools.edit_page={name:'edit_page',description:'browser'}
  assert.doesNotMatch(b.prompt(),/edit_page/)
  assert.ok((await b.hooks['tools/execute']({agent:b.agent,definition:b.tools.edit_page},()=>assert.fail())).isError)
  const web=args=>b.tools.essence_web.execute(args,{agent:b.agent})
  await web({snapshot:'- link "private" [ref=e1]'})
  await assert.rejects(web({}),/快照/)
})

test('Wiki refresh reads affected topics, handles stale citations and repairs the index',async t=>{
  const {root,run,save}=syntheticHost(t)
  await save({base:0,why:'setup',rules:{goal:'delivery',method:'照抄旧方法',other:'independent'}})
  const wiki=path.join(root,'.essence/wiki')
  const source=fs.readFileSync(path.join(wiki,'moc','rules.md'),'utf8')
  const slot=source.split('\n').find(line=>line.includes('essence:method:'))
  for(let i=0;i<60;i++)fs.writeFileSync(path.join(wiki,'topic'+i+'.md'),'<!-- essence-ref:other@r1-other -->')
  fs.writeFileSync(path.join(wiki,'managed.md'),slot)
  fs.writeFileSync(path.join(wiki,'manual.md'),'原文保留 <!-- essence-ref:method@r1-method -->')
  fs.mkdirSync(path.join(wiki,'cases'))
  fs.writeFileSync(path.join(wiki,'cases','archive.md'),'照抄旧方法')
  const query=()=>run({view:'wiki',focus:'method'})
  assert.equal((await query()).wikiStats.read,62)
  assert.equal((await query()).wikiStats.read,0)
  const edited=await save({base:1,why:'confirmed',rules:{method:'核对输入'}})
  assert.equal(edited.wikiStats.read,2)
  assert.equal(edited.wikiStats.reused,60)
  assert.ok(edited.review.some(x=>x.includes('manual.md')))
  assert.match(fs.readFileSync(path.join(wiki,'managed.md'),'utf8'),/核对输入/)
  assert.match(fs.readFileSync(path.join(wiki,'manual.md'),'utf8'),/r1-method/)
  assert.ok((await run()).review.length)
  const rows=(await query()).rows
  assert.deepEqual(rows.map(r=>r.id),['delivery','method'])
  assert.equal(rows.find(r=>r.id==='method').value.pages.length,2)
  fs.writeFileSync(path.join(wiki,'manual.md'),'已核对 <!-- essence-ref:method@r2-method -->')
  assert.equal((await query()).wikiStats.read,1)
  assert.deepEqual((await run()).review,[])
  fs.writeFileSync(path.join(root,'.essence/wiki-index.json'),'{')
  assert.equal((await query()).wikiStats.read,62)
})

test('explicit search checks live methods, reminds once, and respects local scope',async t=>{
  const {agent,tools,hooks,step,root}=syntheticHost(t)
  const calls=[]
  agent.inject=message=>calls.push(message)
  tools.web_search={name:'web_search',description:'search public sources'}
  tools.browser_snapshot={name:'browser_snapshot',description:'capture accessible structure'}
  const stop=turn=>hooks['agent/turn-stopping']({agent,turn,signal:{aborted:false}})
  const cue=await step(1,'搜索一个现成的浏览器插件')
  assert.match(cue,/web_search/)
  assert.match(cue,/browser_snapshot/)
  await stop(1)
  await stop(1)
  assert.equal(calls.length,1)
  await step(2,'搜索一个现成的浏览器插件')
  await hooks['tools/execute']({agent,definition:tools.web_search,arguments:{}},async()=>({content:[]}))
  await stop(2)
  assert.equal(calls.length,1)
  await step(3,'仅限本地搜索浏览器插件')
  await stop(3)
  assert.equal(calls.length,1)
  fs.writeFileSync(path.join(root,'.essence-scope.json'),'{}')
  const result=JSON.parse(await tools.essence_methods.execute({terms:['浏览器']},{agent}))
  assert.equal(result.local,'scope_restricted')
  assert.deepEqual(result.channels,[])
})

test('page inventory captures snapshot, classifies and exports only on request',async t=>{
  const {root,tools,hooks,agent,step}=syntheticHost(t)
  const snapshot='- button "提交" [ref=e1]\n- button "查询" [disabled] [ref=e2]\n- link "<script>bad()</script>" [ref=e3]'
  const web=async(args={})=>JSON.parse(await tools.essence_web.execute(args,{agent}))
  const call=async name=>hooks['tools/execute']({agent,definition:{name},arguments:{}},async()=>({content:[{type:'text',text:snapshot}]}))
  await call('mcp__playwright__browser_snapshot')
  const page=await web()
  assert.deepEqual(page.items.map(r=>r.condition),['需明确确认','不可用','操作待核对'])
  assert.ok(!page.report)
  const saved=await web({snapshot,openapi:'{"paths":{"/example":{"post":{}}}}',exportHtml:true})
  assert.equal(saved.items[3].condition,'需明确确认')
  assert.doesNotMatch(fs.readFileSync(path.join(root,saved.report),'utf8'),/<script>bad/)
  await call('browser_click')
  await assert.rejects(web(),/快照/)
  await step(1,'只讨论，不改文件')
  await assert.rejects(web({snapshot,exportHtml:true}),/限制/)
  assert.ok((await call('browser_click')).isError)
})

test('named boards isolate sessions, holds, recovery, plans and managed cards in one cwd',async t=>{
 const root=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'boards-')))
 t.after(()=>fs.rmSync(root,{recursive:true,force:true}))
 const hooks={},tools={},cards=[]
 const api={board_list:()=>({cards}),board_add:x=>cards.push({...x,id:cards.length}),
   board_update:({id,...x})=>Object.assign(cards[id],x)}
 const ctx={workingDirectory:{get:()=>root},on:(k,v)=>hooks[k]=v,systemPrompt:{context(){}},
   tools:{register:x=>tools[x.name]=x,get:k=>api[k]&&{execute:api[k]},getAll:()=>[{name:'bash'}]}}
 apply(ctx,{root,python:process.env.TEST_PYTHON,kanban:true})
 const session=id=>({session:{id,header:{cwd:root}}})
 const early=session('opened-before-boards')
 const a=session('session-a'),b=session('session-b')
 const run=async(agent,args={})=>JSON.parse(await tools.essence_project.execute(args,{agent}))
 const finish=agent=>hooks['agent/turn-stopping']({agent,turn:1,signal:{aborted:false}})
 assert.equal((await run(early,{view:'boards'})).selected,'default')
 for(const [agent,board] of [[a,'alpha'],[b,'beta']]){
   assert.equal((await run(agent,{board})).version,0)
   await run(agent,{board,key:'goal',value:'deliver '+board,why:'initial'})
   await finish(agent)
 }
 assert.deepEqual(cards.map(x=>x.title),['[alpha] 交付复核','[beta] 交付复核'])
 assert.equal((await run(early,{view:'boards'})).selected,null)
 await assert.rejects(run(early,{key:'goal',value:'wrong',why:'implicit'}),/board/)
 assert.equal((await run(early,{board:'beta'})).rules.goal,'deliver beta')
 const frozen=JSON.stringify(cards[1])
 assert.deepEqual((await run(a,{view:'boards'})).boards,['alpha','beta'])
 assert.deepEqual((await run(a,{view:'plan'})).rows.find(x=>x.id==='ready').value[0].tools,['bash'])
 await assert.rejects(run(a,{board:'beta',key:'goal',value:'wrong',why:'same revision'}))
 await assert.rejects(run(a,{key:'goal',value:'wrong',why:'missing board'}))
 await assert.rejects(run(a,{board:'../other'}))
 const fresh=session('new')
 await assert.rejects(run(fresh),/board/)
 assert.equal((await run(fresh,{board:'alpha'})).rules.goal,'deliver alpha')
 hooks['session/event'](a.session,{type:'user/message',seq:1,data:{id:'user',source:{kind:'user'},content:[{type:'text',text:'只修改格式，其他不变。'}]}})
 assert.ok((await run(a)).pendingChanges)
 assert.equal((await run(b)).pendingChanges,undefined)
 await run(a,{board:'alpha',key:'format',value:'A4',why:'confirmed'})
 await finish(a)
 assert.equal(cards.length,2)
 assert.equal(JSON.stringify(cards[1]),frozen)
 hooks['session/event'](b.session,{type:'compaction/summary',seq:3})
 const entry=await hooks['agent/pre-step']({agent:b,turn:2,signal:{aborted:false}},async()=>({kind:'enter',messages:[]}))
 assert.match(JSON.stringify(entry),/deliver beta/)
 assert.doesNotMatch(JSON.stringify(entry),/deliver alpha|A4/)
 assert.equal((await run(a,{board:'beta'})).rules.goal,'deliver beta')
 const unbound=session('choose-after-intent')
 hooks['session/event'](unbound.session,{type:'user/message',seq:1,data:{id:'change',source:{kind:'user'},content:[{type:'text',text:'调整为三份，其他不变。'}]}})
 assert.ok((await run(unbound,{board:'beta'})).pendingChanges)
 assert.equal((await run(fresh)).pendingChanges,undefined)
 assert.equal(fs.existsSync(path.join(root,'.essence/project.json')),false)
})
