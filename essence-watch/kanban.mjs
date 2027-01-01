import fs from 'node:fs'
import path from 'node:path'
import {createHash} from 'node:crypto'

// Scoped DSH registries resolve against the agent, legacy hosts take its context.
export const toolScope=(ctx,agent)=>ctx.tools.resolveExecution?agent:agent.ctx

export function boardDir(root,board='default'){
  if(typeof board!=='string'||!/^[a-z0-9][a-z0-9_-]{0,39}$/.test(board)||/^(con|prn|aux|nul|com\d|lpt\d)$/.test(board))
    throw Error('无效看板 ID')
  return board==='default'?path.join(root,'.essence'):path.join(root,'.essence','boards',board)
}

const keyFor = key => 'essence-'+createHash('sha256').update(key).digest('hex').slice(0,20)
const pending=new Map()
export function syncBoard(ctx,agent,root,inspect,enabled,resolveRoot,board) {
  const prior=pending.get(root) || Promise.resolve()
  const job=prior.catch(()=>{}).then(()=>sync(ctx,agent,root,inspect,enabled,resolveRoot,board))
  pending.set(root,job)
  return job.finally(()=>{if(pending.get(root)===job)pending.delete(root)})
}

async function sync(ctx,agent,root,inspect,enabled,resolveRoot,board='default'){
  if(!enabled&&process.env.ESSENCE_KANBAN!=='1'||!agent?.session)return
  const initial=agent.session.header?.cwd
  if(!resolveRoot&&(!initial||fs.realpathSync(initial)!==root))return
  // dsh-kanban 0.2.14 uses header.cwd. Bind only our managed calls to the
  // validated projection without mutating a live session or its history.
  function execution(){
    if(resolveRoot&&resolveRoot(agent.session)!==root)throw Error('workspace changed during board sync')
    if((initial&&fs.existsSync(initial)&&fs.realpathSync(initial)===root)||!resolveRoot)return {agent}
    return {agent:{id:agent.id,ctx:agent.ctx,session:{header:{cwd:root}}}}
  }
  const boardFile=path.join(root,'KANBAN.json')
  if(fs.existsSync(boardFile)&&fs.realpathSync(boardFile)!==boardFile)throw Error('external board blocked')
  const base=boardDir(root,board)
  const wiki=path.relative(root,base).split(path.sep).join('/')+'/wiki/moc/'
  const named=board!=='default'
  const view=path.join(base,'kanban-view.json')
  if(!fs.existsSync(view))return
  if(fs.realpathSync(view)!==view||fs.statSync(view).size>1048576)throw Error('invalid view')
  const data=JSON.parse(fs.readFileSync(view,'utf8'))
  const status=inspect(root,undefined,board)
  if(data.revision!==status.rev||!Array.isArray(data.cards))throw Error('refresh required')
  const list=ctx.tools.get('board_list',toolScope(ctx,agent))
  if(!list)throw Error('missing dsh-kanban')
  const scope='essence-scope-'+createHash('sha256').update(root+'|'+(data.scope||'default')+(named?'|board:'+board:'')).digest('hex').slice(0,16)
  const {cards:all}=await list.execute({includeDone:true,detail:true,tag:'essence-managed'},execution())
  const cards=all.filter(c=>c.tags?.includes(scope))
  const keys=new Set()
  for(const row of data.cards) {
    const key=keyFor(row.key)
    if(keys.has(key))throw Error('duplicate stage')
    keys.add(key)
    const match=cards.filter(x=>x.tags.includes(key)&&x.tags.includes('essence-managed'))
    if(match.length>1)throw Error('duplicate card')
    const stale=['unknown','drift'].includes(status.state)&&!data.evaluated
    const done=!stale&&(status.state==='observed'||data.evaluated)&&row.status==='done'&&row.summary
    const fields={title:(named?'['+board+'] ':'')+row.title,description:'v'+data.revision+' · '+(stale?'依据待重验':row.description)+' · '+wiki+'now.md',
      status:done?'done':'todo',summary:done?row.summary:'待核验',rationale:row.rationale,rejected:row.rejected}
    if(!match.length){
      await ctx.tools.get('board_add',toolScope(ctx,agent)).execute({...fields,tags:['essence-managed',key,scope,...(named?['essence-board-'+board]:[]),...(data.scope?[data.scope]:[])]},execution())
    }else if(Object.entries(fields).some(([k,v])=>match[0][k]!==v)){
      await ctx.tools.get('board_update',toolScope(ctx,agent)).execute({id:match[0].id,...fields},execution())
    }
  }
  for(const c of cards){
    const key=c.tags.find(t=>/^essence-[a-f0-9]{20}$/.test(t))
    if(key&&c.tags.includes('essence-managed')&&!keys.has(key)&&!c.title.startsWith('[已撤销]')){
      await ctx.tools.get('board_update',toolScope(ctx,agent)).execute({id:c.id,title:'[已撤销] '+c.title,status:'done',summary:'原项撤销，不计为验收通过',description:'见 '+wiki+'changes.md'},execution())
    }
  }
}
