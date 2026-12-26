import {build} from 'esbuild'
import fs from 'node:fs'
const dist='node_modules/@excalidraw/excalidraw/dist/prod'
fs.mkdirSync('dist',{recursive:true})
await build({entryPoints:['app.jsx'],bundle:true,splitting:true,format:'esm',outdir:'dist',minify:true,conditions:['production'],define:{'process.env.NODE_ENV':'"production"'},legalComments:'eof'})
for(const file of fs.readdirSync('dist').filter(x=>x.endsWith('.js'))){
 const p='dist/'+file
 const js=fs.readFileSync(p,'utf8').replace(/`https:\/\/esm\.sh\/[^;]+?\/dist\/prod\/`/g,"window.EXCALIDRAW_ASSET_PATH")
 fs.writeFileSync(p,js)
}
// Node 24 on Windows can terminate in cpSync for a non-ASCII workspace.
function copyAssets(src,dst){
 fs.mkdirSync(dst,{recursive:true})
 for(const entry of fs.readdirSync(src,{withFileTypes:true})){
  const a=src+'/'+entry.name,b=dst+'/'+entry.name
  if(entry.isDirectory())copyAssets(a,b)
  else if(entry.isFile())fs.copyFileSync(a,b)
 }
}
copyAssets(dist+'/fonts','dist/fonts')
fs.copyFileSync(dist+'/index.css','dist/editor.css')
fs.copyFileSync('route.html','dist/route.html')
fs.copyFileSync('index.html','dist/index.html')
fs.copyFileSync('../sidebar.html','dist/status.html')
let notices=[]
for(const name of Object.keys(JSON.parse(fs.readFileSync('package-lock.json')).packages)){
 if(!name||!fs.existsSync(name))continue
 const p=JSON.parse(fs.readFileSync(name+'/package.json'))
 const file=fs.readdirSync(name).find(f=>/^licen[sc]e(\.md|\.txt)?$/i.test(f))
 notices.push(p.name+' '+p.version+' '+p.license+'\n'+(file?fs.readFileSync(name+'/'+file,'utf8'):''))
}
fs.writeFileSync('dist/NOTICE.txt',notices.join('\n\n'))
