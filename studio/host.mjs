import {spawn,spawnSync} from 'node:child_process'
import fs from 'node:fs'
import net from 'node:net'
import path from 'node:path'
import {fileURLToPath} from 'node:url'
export const inject=['workingDirectory','tools']
function registered(cfg){
 const raw=cfg.registry?JSON.parse(fs.readFileSync(cfg.registry,'utf8').replace(/^\uFEFF/,'')):cfg
 if(raw.root!==cfg.root||raw.port!==cfg.port||raw.token!==cfg.token)throw Error('项目登记清单与已安装版本不匹配，请重新运行安装器登记')
 return [raw.root,...(raw.workspaces||[])]
}
export function selectRoot(cfg,ctx,session){
 if(!session||ctx.workingDirectory.host?.(session))return
 const dir=ctx.workingDirectory.get(session)
 if(!dir||!path.isAbsolute(dir)||!fs.existsSync(dir))return
 const current=fs.realpathSync(dir)
 return registered(cfg).find(r=>path.relative(r,current)===''&&path.relative(r,fs.realpathSync(r))==='')
}
export function apply(ctx){
 const file=fileURLToPath(new URL('./local.json',import.meta.url))
 const cfg=JSON.parse(fs.readFileSync(file,'utf8'))
 const command=['-IB','-X','utf8',cfg.script||fileURLToPath(new URL("./server.py",import.meta.url)),'--config',file]
 // A desktop tray session can already own this endpoint. Never kill a borrowed server.
 let child,probe,timer,disposed=false
 function schedule(){
  if(!disposed)timer=setTimeout(check,3200).unref()
 }
 function check(){
  if(disposed)return
  const socket=probe=net.createConnection({host:'127.0.0.1',port:cfg.port})
  socket.setTimeout(1500,()=>socket.destroy())
  socket.once('connect',()=>socket.destroy())
  socket.once('error',err=>{
   if(disposed||err.code!=='ECONNREFUSED')return
   child=spawn(cfg.python,command,{windowsHide:true,stdio:'ignore'})
   child.on('error',()=>{}) // Failed spawns also emit close. Retry there.
   child.once('close',()=>{child=null;schedule()})
  })
  socket.once('close',()=>{probe=null;if(!child)schedule()})
 }
 ctx.effect(()=>{
  check()
  return ()=>{disposed=true;clearTimeout(timer);probe?.destroy();child?.kill()}
 })
 ctx.tools.register({name:'essence_workspace',description:'只读诊断当前会话、托管看板和画布项目绑定。不会切换目录或登记项目。',parameters:{type:'object',properties:{},additionalProperties:false},
  output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
  async execute(_,{agent}){
   const session=agent.session
   if(!session||ctx.workingDirectory.host?.(session))return JSON.stringify({bound:false,reason:'仅支持本地会话'})
   const cwd=ctx.workingDirectory.get(session),root=selectRoot(cfg,ctx,session)
   const registeredRoots=registered(cfg),initial=session.header?.cwd
   return JSON.stringify({bound:!!root,cwd,initial,registeredRoots,board:root||null,
    action:root?'使用 essence_project，托管卡按当前根同步。切换查看不改变归属。':'切到已登记根或用安装器登记此目录，勿向上级或其他项目写入。'})
  }})
 for(const tool of cfg.tools)ctx.tools.register({name:tool.name,description:tool.description.split(' Multiple roots:')[0]+' DSH 在当前项目先读，写入原样传回 workspace 和 revision。',parameters:tool.inputSchema,
  output:{schema:{type:'string'},render:(_,text)=>[{type:'text',text}]},
  async execute(args,{agent}){
   const root=selectRoot(cfg,ctx,agent.session)
   if(!root)throw Error('当前会话未绑定，未读写任何画布。用 essence_workspace 核对会话目录和登记范围。')
   const reg=cfg.registry?JSON.parse(fs.readFileSync(cfg.registry,'utf8')):cfg
   if(tool.name==='canvas_patch'&&reg.workspaces?.length&&!args.workspace)throw Error('请先读取本项目并回传 workspace 与 revision')
   const pinned=['-IB','-X','utf8',command[3],'--root',root,'--mcp']
   const input=JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:{name:tool.name,arguments:args}})+'\n'
   const r=spawnSync(cfg.python,pinned,{input,encoding:'utf8',windowsHide:true,maxBuffer:32000000,timeout:10000})
   if(r.status!==0)throw Error('画布调用失败')
   const res=JSON.parse(r.stdout).result
   if(res.isError)throw Error(res.content[0].text)
   return res.content[0].text
  }})
}
