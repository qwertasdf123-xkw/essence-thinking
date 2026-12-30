import fs from 'node:fs'
import path from 'node:path'
import {createHash} from 'node:crypto'
import {pathToFileURL} from 'node:url'
const hash=x=>createHash('sha256').update(x).digest('hex').slice(0,24)
// Store pointers only. This is not executed evidence, approval or a promotion.
export function drafts(root,dir=path.join(root,'.essence')){
  const index=path.join(dir,'cases.jsonl')
  if(!fs.existsSync(index))return 0
  if(fs.realpathSync(dir)!==dir)throw Error('local folders only')
  for(const f of [dir,index])if(fs.lstatSync(f).isSymbolicLink())throw Error('local files only')
  const stat=fs.statSync(index)
  if(!stat.isFile()||stat.size>4194304)throw Error('review case index manually')
  const out=path.join(dir,'watch','drafts')
  let created=0
  for(const line of fs.readFileSync(index,'utf8').split(/\r?\n/).filter(x=>x.trim())){
    const c=JSON.parse(line)
    if(c.outcome!=='validated-failure'||!c.case_id)continue
    for(const folder of [path.dirname(out),out]){
      if(!fs.existsSync(folder))fs.mkdirSync(folder)
      if(fs.lstatSync(folder).isSymbolicLink())throw Error('local folders only')
    }
    const key=hash(String(c.case_id))
    const row={case_id:'review-'+key,original_id_hash:key,mandatory:true,stages:['Explore','Consolidate'],
      source_family_hash:c.source_family?.trim()?hash(c.source_family.trim().toLowerCase()):null,
      status:'needs-fixture',verdict:'not-run',eligible:false}
    try{fs.writeFileSync(path.join(out,key+'.json'),JSON.stringify(row)+'\n',{flag:'wx',mode:0o600});created++}
    catch(e){if(e.code!=='EEXIST')throw e}
  }
  return created
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
 const [root,base,candidate]=process.argv.slice(2)
 if(!root||!base||!candidate||base===candidate)throw Error('node drafts.mjs WORKSPACE BASELINE CANDIDATE')
 const real=fs.realpathSync(root)
 drafts(real)
 const f=path.join(real,'.essence','cases.jsonl')
 if(!fs.existsSync(f))throw Error('no case index')
 const ids=fs.readFileSync(f,'utf8').split(/\r?\n/).filter(x=>x.trim()).map(x=>JSON.parse(x)).filter(c=>c.outcome==='validated-failure').map(c=>hash(String(c.case_id)))
 const cases=[...new Set(ids)].map(k=>JSON.parse(fs.readFileSync(path.join(real,'.essence','watch','drafts',k+'.json'),'utf8')))
 console.log(JSON.stringify({suite_id:'failure-inbox-'+hash(JSON.stringify(cases)),baseline:base,candidate,cases,verdict:'not-run'},null,2))
}
