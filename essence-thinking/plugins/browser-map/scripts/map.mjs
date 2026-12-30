import fs from 'node:fs'
import {pathToFileURL} from 'node:url'

const roles=new Set('link button checkbox radio textbox searchbox combobox listbox option switch tab menuitem menuitemcheckbox menuitemradio slider spinbutton treeitem'.split(' '))
const risky=/删除|移除|支付|付款|购买|提交|发送|发布|部署|授权|权限|密码|密钥|令牌|注销|转账|审批|上传|导出|下载|delete|remove|pay|submit|send|publish|deploy|approve|permission|password|secret|token|export|upload|download|purchase/i
const labels=['可观察','操作待核对','需明确确认','不可用']
function tier(label,disabled,method){
  if(disabled)return 3
  if(risky.test(label)||method&&!['GET','HEAD','OPTIONS'].includes(method))return 2
  return 1
}

export function inspectPage(snapshot='',spec={}){
  if(typeof snapshot!=='string'||snapshot.length>1000000)throw Error('请提供 1 MB 以内的文本快照')
  const items=[]
  let skipped=0
  for(const line of snapshot.split(/\r?\n/)){
    const match=line.match(/^\s*-\s+([a-z]+)(?:\s+"((?:[^"\\]|\\.)*)")?(.*)$/)
    if(!match||!roles.has(match[1]))continue
    const [,role,title='',props]=match
    const ref=props.match(/\[ref=([\w-]+)\]/)?.[1]
    if(!ref)skipped++
    items.push({kind:role,label:title.slice(0,120)||'未命名',ref:ref||'缺引用',
      level:tier(title,props.includes('[disabled]')||!ref)})
  }
  for(const [route,entry] of Object.entries(spec.paths||{})){
    for(const [key,op] of Object.entries(entry||{})){
      if(!/^(get|head|options|post|put|patch|delete|trace)$/i.test(key))continue
      const method=key.toUpperCase()
      const label=String(op?.summary||op?.operationId||route).slice(0,120)
      items.push({kind:method,label,ref:route.split('?')[0].slice(0,180),level:tier(label+' '+route,false,method)})
    }
  }
  if(!items.length)throw Error('未解析到可用控件或已声明接口。请核对快照格式和页面状态。')
  if(items.length>3000)throw Error('请分页面或分服务导入')
  return {items,skipped,scope:'仅当前快照与显式导入的接口。可直接读取快照，执行操作前核对副作用与授权。页面变化须重取引用。'}
}

function escape(value){
  return String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
}
export function report(data){
  const counts=labels.map((_,i)=>data.items.filter(r=>r.level===i).length)
  const rows=data.items.map(r=>'<tr data-tier="'+r.level+'"><td>'+escape(r.label)+'</td><td><code>'+escape(r.kind)+'</code></td><td><code>'+escape(r.ref)+'</code></td><td><span>'+labels[r.level]+'</span></td></tr>').join('')
  return ['<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
    '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">',
    '<title>网页能力清单</title><style>',
    '*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#182b3e;font:15px/1.6 system-ui,"Microsoft YaHei"}main{max-width:1080px;padding:5vw 4vw;margin:auto}h1{font-size:30px;margin:0}p{color:#536479;margin:8px 0 25px}nav{display:flex;gap:8px;flex-wrap:wrap;margin:20px 0}button,input{font:inherit;border:1px solid #d4dee9;background:white;color:inherit;padding:8px 13px;border-radius:9px}button{cursor:pointer}button[aria-pressed=true]{background:#173f58;color:white}input{min-width:130px;flex:1}section{background:white;border:1px solid #e1e7ef;border-radius:12px;overflow:auto}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:14px;border-bottom:1px solid #edf1f5}th{font-size:13px;color:#536479;white-space:nowrap}td:first-child{font-weight:600;min-width:130px}td{overflow-wrap:anywhere}span{border-radius:6px;font-size:13px;white-space:nowrap;padding:4px 9px;background:#ebeff4;color:#526273}[data-tier="1"] span{background:#e5f1ff;color:#13509c}[data-tier="2"] span{background:#ffebde;color:#923c14}code{color:#455b6a}footer{padding:18px 0;color:#566b7f}</style>',
    '<main><h1>网页能力清单</h1><p>'+escape(data.scope)+'</p><nav>',
    ['全部',...labels.slice(1)].map((label,i)=>'<button aria-pressed="'+(i===0)+'" data-filter="'+i+'">'+label+' · '+(i?counts[i]:data.items.length)+'</button>').join(''),
    '<input aria-label="搜索" placeholder="搜索操作、角色或路径"></nav><section><table><thead><tr><th>操作</th><th>角色 / 方法</th><th>页面引用 / 路径</th><th>执行条件</th></tr></thead><tbody>'+rows+'</tbody></table></section>',
    '<footer>可直接做 · 查看、搜索、分类当前资料。待核对 · 先确认实际效果。需明确确认 · 对齐对象、动作和影响后操作。不可用 · 已禁用或缺少引用。</footer></main>',
    '<script>const q=document.querySelector("input"),buttons=document.querySelectorAll("button");let level="0";function update(){for(const r of document.querySelectorAll("tbody tr"))r.hidden=(level!=="0"&&r.dataset.tier!==level)||!r.textContent.toLowerCase().includes(q.value.toLowerCase());for(const b of buttons)b.setAttribute("aria-pressed",b.dataset.filter===level)}q.oninput=update;for(const b of buttons)b.onclick=()=>{level=b.dataset.filter;update()}</script></html>'].join('')
}
export function summarize(data,page=0){
  if(!Number.isSafeInteger(page)||page<0)throw Error('页码从 0 开始')
  return {scope:data.scope,total:data.items.length,missingRefs:data.skipped,more:(page+1)*20<data.items.length,
    items:data.items.slice(page*20,page*20+20).map(({level,...row})=>({...row,condition:labels[level]}))}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(process.argv[1]).href){
  const [source,out,spec]=process.argv.slice(2)
  if(!source||!out||!out.endsWith('.html'))throw Error('node map.mjs snapshot.txt report.html [openapi.json]')
  const data=inspectPage(fs.readFileSync(source,'utf8'),spec?JSON.parse(fs.readFileSync(spec,'utf8')):{})
  fs.writeFileSync(out,report(data),{flag:'wx'})
  console.log(JSON.stringify(summarize(data)))
}
