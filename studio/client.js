window.__ModuleLoader__.load({id:'dsh-essence-canvas',factory:require=>{
 const React=require('react'), id='dsh-essence-canvas',kind='essence-canvas'
 const title=()=> '协作画布'
 const endpoint='LOCAL_ENDPOINT'
 const frame=src=>React.createElement('iframe',{src,key:src,title:title(),referrerPolicy:'no-referrer',
  sandbox:'allow-scripts allow-same-origin allow-downloads allow-forms allow-modals',
  style:{display:'block',width:'100%',height:'100%',minWidth:0,minHeight:0,border:0}})
 const Session=({sessionId,useSessions})=>{
  const remote=useSessions(s=>s.projectionsBySession?.[sessionId]?.values?.workingDirectoryHost??s.byId?.[sessionId]?.projectionValues?.workingDirectoryHost)
  const cwd=useSessions(s=>s.projectionsBySession?.[sessionId]?.values?.workingDirectory
    ??s.byId?.[sessionId]?.projectionValues?.workingDirectory??s.byId?.[sessionId]?.cwd)
  if(remote)return React.createElement("p",null,"远程会话不挂载本机画布")
  return cwd?frame(endpoint+'route.html#'+encodeURIComponent(cwd)):React.createElement('p',null,'等待本地项目目录…')
 }
 const Body=(props={})=>!endpoint?React.createElement("p",null,"请先用 essence-suite 登记项目并重启 DSH"):props.sessionId&&props.useSessions?React.createElement(Session,props):frame(endpoint)
 const Title=()=>React.createElement('span',null,title())
 function apply(ctx){
  ctx.effect(()=>ctx.sidebarRightTabs.register({id,kind,title,keepMounted:true,
    guide:[{id:'essence',order:32,title,description:()=> '手绘、核验与练习'}]}))
  for(const [name,view] of [['sidebar.right.pane.tab',Body],['sidebar.right.pane.tab.title',Title]]){
   ctx.effect(()=>ctx.slots.inject(name,()=>ctx.slots.register({name,key:id},view)))
  }
  ctx.inject(['betterSidebar'],s=>s.effect(()=>s.betterSidebar.registerTab({id:kind,nativeKind:kind,title,single:true,order:32,component:Body})))
 }
 return {apply,inject:['slots','sidebarRightTabs']}
},meta:()=>({stylesheets:{}})})
