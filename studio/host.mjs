import {spawn,spawnSync} from 'node:child_process'
import fs from 'node:fs'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
export const inject=['workingDirectory','tools']
export function apply(ctx){
 const file=fileURLToPath(new URL('./local.json',import.meta.url))
 const cfg=JSON.parse(fs.readFileSync(file,'utf8'))
 const command=['-IB','-X','utf8',cfg.script||fileURLToPath(new URL("./server.py",import.meta.url)),'--config',file]
 const service=spawn(cfg.python,command,{windowsHide:true,stdio:'ignore'})
 ctx.effect(()=>()=>service.kill())
 for(const tool of cfg.tools)ctx.tools.register({name:tool.name,description:tool.description,parameters:tool.inputSchema,
  output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
  async execute(args,{agent}){
   if(ctx.workingDirectory.host?.(agent.session)||fs.realpathSync(ctx.workingDirectory.get(agent.session))!==fs.realpathSync(cfg.root))throw Error('画布只绑定指定工作区')
   const input=JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:tool.name,arguments:args}})+'\n'
   const r=spawnSync(cfg.python,[...command,'--mcp'],{input,encoding:'utf8',windowsHide:true,maxBuffer:32000000,timeout:10000})
   if(r.status!==0)throw Error('画布调用失败')
   const res=JSON.parse(r.stdout).result
   if(res.isError)throw Error(res.content[0].text)
   return res.content[0].text
  }})
}
