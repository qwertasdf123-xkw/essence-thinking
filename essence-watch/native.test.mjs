import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import test from 'node:test'
import assert from 'node:assert/strict'
import {register} from './project.mjs'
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
