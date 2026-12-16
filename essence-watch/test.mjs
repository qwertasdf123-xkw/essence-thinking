import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import {createHash} from 'node:crypto'
import {apply,inspect} from './index.mjs'
const root=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'essence-test-')))
process.env.ESSENCE_PROJECT_ROOT=root
const handlers={},agent={session:{id:'dummy-session'}}
const dir=path.join(root,'.essence')
const ctx={workingDirectory:{get:()=>root},on:(key,cb)=>handlers[key]=cb,systemPrompt:{context:x=>handlers.text=x.text}}
apply(ctx)
const payload={agent,turn:1,signal:{aborted:false}}
const send=(type,data,seq)=>handlers['session/event'](agent.session,{type,data,seq})
const pre=()=>handlers['agent/pre-step'](payload,async()=>({kind:'accept',messages:[]}))
const text=()=>handlers.text({agent})
const files=()=>fs.readdirSync(path.join(dir,'watch')).filter(x=>x.endsWith('.json')).map(x=>JSON.parse(fs.readFileSync(path.join(dir,'watch',x))))
const kinds=()=>files().map(x=>x.kind)
test('fixture and simulated Cordis events',async t=>{
  t.after(()=>{if(path.basename(root).startsWith('essence-test-'))fs.rmSync(root,{recursive:true,force:true})})
  assert.equal(inspect(root).state,'absent')
  fs.mkdirSync(dir)
  const f=path.join(root,'rule.md')
  fs.writeFileSync(f,'15')
  const project={revision:1,context_items:{},evidence:{a:{files:{'rule.md':createHash('sha256').update('15').digest('hex')}}}}
  const store=()=>fs.writeFileSync(path.join(dir,'project.json'),JSON.stringify(project))
  store()
  assert.equal(inspect(root).state,'observed')
  await pre()
  send('compaction/summary',{},1)
  assert.match(text(),/压缩/)
  const data={source:{kind:'user'},content:[{type:'text',text:'错了，改为22，可复用，PRIVATE_BODY'}]}
  send('user/message',data,2)
  send('user/message',data,2)
  send('tool/result',{message:{isError:true}},3)
  fs.writeFileSync(f,'22')
  await pre()
  assert.match(text(),/旧验收失效/)
  fs.writeFileSync(path.join(dir,'cases.jsonl'),JSON.stringify({case_id:'c',outcome:'validated-failure',task:'PRIVATE_BODY'}))
  await handlers['agent/turn-stopping'](payload)
  for(const kind of ['compact','correction','change','pattern-lead','tool-error','drift','unresolved-drift','possible-missed-update'])
    assert.equal(kinds().filter(k=>k===kind).length,1,kind)
  assert.ok(!JSON.stringify(files()).includes('PRIVATE_BODY'))
  assert.ok(!JSON.stringify(files()).includes('dummy-session'))
  assert.ok(files().every(x=>x.status==='unverified'))
  payload.turn=2
  await pre()
  send('user/message',data,4)
  project.revision=2
  store()
  await handlers['agent/turn-stopping'](payload)
  assert.equal(kinds().filter(k=>k==='possible-missed-update').length,1)
  const q=path.join(dir,'watch','drafts')
  assert.equal(fs.readdirSync(q).length,1)
  const draft=JSON.parse(fs.readFileSync(path.join(q,fs.readdirSync(q)[0])))
  assert.equal(draft.verdict,'not-run')
  assert.equal(draft.source_family_hash,null)
  assert.equal(draft.eligible,false)
  fs.unlinkSync(f)
  assert.equal(inspect(root).state,'unknown')
  ctx.workingDirectory.get=()=>os.tmpdir()
  assert.equal(text(),'')
  delete process.env.ESSENCE_PROJECT_ROOT
  apply({on(){throw Error('disabled by default')}})
})
