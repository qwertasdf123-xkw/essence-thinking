// Optional offline integration. Use an installed DSH package and a disposable session.
// DSH_PACKAGE = absolute path to @deepseek-ai/dsh/package.json. TEST_PYTHON = absolute Python.
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import {apply} from '../essence-watch/index.mjs'
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import assert from 'node:assert/strict'
const require=createRequire(process.env.DSH_PACKAGE)
const load=name=>import(pathToFileURL(require.resolve('@deepseek-ai/'+name)))
const {Context}=await load('cordis')
const ctx=new Context()
const root=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'et-dsh-')))
try {
for(const name of ['system-prompt','tools','session','session-projection','fs-local','working-directory','agent']){
  ctx.plugin((await load('dsh-'+name)).default,name==='working-directory'?{defaultDirectory:root}:{})
}
await ctx.start?.()
for(let i=0;i<100&&!ctx.workingDirectory;i++)await new Promise(r=>setTimeout(r,10))
const policy={host:'local',project:'demo',user:'a',revision:'1',tools:{atlas:['page.read'],shelf:['experience.read']}}
let calls=0
for(const name of Object.keys(policy.tools))ctx.tools.register({name,description:'demo',parameters:{type:'object',properties:{}},
  output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
  async execute(){calls++;return '- link "test" [ref=e1]'}})
apply(ctx,{root,python:process.env.TEST_PYTHON,resolveCapabilities:()=>policy})
const session=id=>({session:ctx.sessions.create(id,{cwd:root}),ctx})
const run=async(agent,args={})=>JSON.parse(await ctx.tools.get('essence_project',ctx).execute(args,{agent}))
const signal=new AbortController().signal
const finish=async(agent,turn)=>ctx.serial('agent/turn-stopping',{agent,turn,signal})
const step=async(agent,turn,messages=[])=>ctx.waterfall('agent/pre-step',{agent,turn,signal,messages},async()=>({kind:'enter',messages}))
const early=session('early')
let seqId=0
const invoke=(name,args={})=>ctx.tools.execute({agent:early,name,callId:'demo'+(++seqId),arguments:args,signal})
assert.match(JSON.stringify(await invoke('essence_prompt')),/查询历史经验 shelf/)
assert.match(JSON.stringify(await invoke('essence_methods',{terms:['浏览器']})),/atlas/)
await invoke('atlas')
assert.equal(calls,1)
assert.match(JSON.stringify(await invoke('essence_web')),/e1/)
policy.user='b'
policy.tools.atlas=[]
assert.ok((await invoke('essence_web')).isError)
assert.ok((await invoke('atlas')).isError)
assert.equal(calls,1)
assert.equal((await run(early,{view:'boards'})).selected,'default')
const a=session('a')
for (const board of ['alpha','beta']){
 await run(a,{board})
 await run(a,{board,key:'goal',value:'demo '+board,why:'create'})
 await finish(a,1)
}
assert.equal((await run(early,{view:'boards'})).selected,null)
await assert.rejects(run(early,{key:'goal',value:'wrong',why:'implicit'}),/board/)
const fresh=session('fresh')
assert.equal((await run(fresh,{view:'boards'})).selected,null)
const msg={role:'user',source:{kind:'user'},timestamp:Date.now(),content:[{type:'text',text:'只修改格式为 A4，其他不变。'}],id:'m1'}
await step(fresh,1,[msg])
const first=fresh.session.append('user/message',msg,{surfaceOp:'append'})
const selected=await run(fresh,{board:'alpha'})
assert.ok(selected.pendingChanges)
assert.equal((await run(a)).pendingChanges,undefined)
await run(fresh,{board:'alpha',key:'format',value:'A4',why:'m1'})
await finish(fresh,1)
const seq=first.seq
const summary=fresh.session.append('compaction/summary',{summary:'demo',compactionId:'c1',shadowedRange:{start:seq,end:seq},shadowedSeqs:[seq],shadowedTokenCount:10,provider:'local',model:'fixture'})
fresh.session.append('user/message',{...msg,id:'checkpoint',source:{kind:'compaction'},content:[{type:'text',text:'checkpoint'}]},{surfaceOp:{op:'replace',startSeq:seq,endSeq:seq},sourceEventSeqs:[seq,summary.seq]})
const compact=await step(fresh,2)
assert.match(JSON.stringify(compact),/压缩后恢复/)
assert.match(JSON.stringify(compact),/A4/)
assert.doesNotMatch(JSON.stringify(compact),/demo beta/)
assert.equal((await run(a)).rules.format,undefined)
assert.equal((await run(fresh,{view:'plan'})).rows.find(x=>x.id==='ready').value[0].id,'delivery')
await finish(fresh,2)
assert.equal((await run(fresh,{board:'beta'})).rules.goal,'demo beta')
assert.equal(fs.existsSync(path.join(root,'.essence','project.json')),false)
console.log('DSH services passed')
} finally {await ctx.stop?.(); fs.rmSync(root,{recursive:true,force:true})}
