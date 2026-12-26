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
