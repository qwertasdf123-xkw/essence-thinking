import fs from 'node:fs'
import path from 'node:path'
import {createHash} from 'node:crypto'

const keyFor = key => 'essence-'+createHash('sha256').update(key).digest('hex').slice(0,20)
const pending=new Map()
export function syncBoard(ctx,agent,root,inspect) {
  const prior=pending.get(root) || Promise.resolve()
  const job=prior.catch(()=>{}).then(()=>sync(ctx,agent,root,inspect))
  pending.set(root,job)
  return job.finally(()=>{if(pending.get(root)===job)pending.delete(root)})
}

async function sync(ctx,agent,root,inspect){
  if(process.env.ESSENCE_KANBAN!=='1'||!agent?.session?.header?.cwd||
      fs.realpathSync(agent.session.header.cwd)!==root)return
  const view=path.join(root,'.essence','kanban-view.json')
  if(!fs.existsSync(view))return
  if(fs.realpathSync(view)!==view||fs.statSync(view).size>1048576)throw Error('invalid view')
  const data=JSON.parse(fs.readFileSync(view,'utf8'))
  const status=inspect(root)
  if(data.revision!==status.rev||!Array.isArray(data.cards)||data.cards.length>100)throw Error('refresh required')
  const list=ctx.tools.get('board_list',agent.ctx)
  if(!list)throw Error('missing dsh-kanban')
  const {cards}=await list.execute({includeDone:true,detail:true,tag:'essence-managed'},{agent})
  const keys=new Set()
  for(const row of data.cards) {
    const key=keyFor(row.key)
    if(keys.has(key))throw Error('duplicate stage')
    keys.add(key)
    const match=cards.filter(x=>x.tags.includes(key)&&x.tags.includes('essence-managed'))
    if(match.length>1)throw Error('duplicate card')
    const stale=['unknown','drift'].includes(status.state)
    const done=!stale&&status.state==='observed'&&row.status==='done'&&row.summary
    const fields={title:row.title,description:(stale?'依据待重验':row.description)+' · .essence/wiki/moc/moc-project.md',
      status:done?'done':'todo',summary:done?row.summary:'待核验',rationale:row.rationale,rejected:row.rejected}
    if(!match.length){
      await ctx.tools.get('board_add',agent.ctx).execute({...fields,tags:['essence-managed',key]},{agent})
    }else if(Object.entries(fields).some(([k,v])=>match[0][k]!==v)){
      await ctx.tools.get('board_update',agent.ctx).execute({id:match[0].id,...fields},{agent})
    }
  }
}
