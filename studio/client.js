window.__ModuleLoader__.load({id:'dsh-essence-canvas',factory:require=>{
 const React=require('react'), id='dsh-essence-canvas',kind='essence-canvas'
 const title=()=> '协作画布'
 const Body=()=>React.createElement('iframe',{src:'LOCAL_ENDPOINT',title:title(),referrerPolicy:'no-referrer',
  sandbox:'allow-scripts allow-same-origin allow-downloads allow-forms allow-modals',
  style:{display:'block',width:'100%',height:'100%',minWidth:0,minHeight:0,border:0}})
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
