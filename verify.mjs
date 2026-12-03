// External oracle. Candidate source runs in an isolated browser context.
import fs from 'node:fs'
import path from 'node:path'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { performance } from 'node:perf_hooks'
import { chromium, expect } from '@playwright/test'
import ts from 'typescript'
import * as esbuild from 'esbuild'
import { build as buildVite } from 'vite'

const root = path.dirname(fileURLToPath(import.meta.url))
const [output, split, ...requested] = process.argv.slice(2)
const cases = fs.readFileSync(path.join(root,'dataset','repo-change','v1',split+'.jsonl'),'utf8').trim().split(/\r?\n/).map(JSON.parse)
const json = file => JSON.parse(fs.readFileSync(file,'utf8'))
const now = () => performance.now()
const logCheck = (list,name) => list.push(name)

function manifest(c) {
  const pkg={name:c.app,private:true,type:'module'}
  if(c.build) Object.assign(pkg,{scripts:{build:'rollup -c'},devDependencies:{rollup:'4.46.2'}})
  else if(c.category==='typescript') pkg.devDependencies={typescript:'4.9.5'}
  else {
    pkg.dependencies={react:'18.3.1','react-dom':'18.3.1'}
    if(c.upgrade) pkg.dependencies[c.upgrade.pkg]=c.upgrade.old
  }
  return pkg
}

function checkPackage(c,pkg,profile) {
  assert.equal(pkg.name,c.app,'application identity')
  const deps={...pkg.dependencies,...pkg.devDependencies}
  const need=c.build?{vite:'5.4.21'}:c.upgrade?{[c.upgrade.pkg]:c.upgrade.to}:{}
  if(c.profile==='react19') need.react='19.0.0'
  for(const [lib,version] of Object.entries(need)) {
    assert.ok([version,'^'+version,'~'+version].includes(deps[lib]),'target dependency: '+lib)
    assert.equal(json(path.join(profile,'node_modules',lib,'package.json')).version,version)
  }
  if(!c.build && c.category!=='typescript') {
    for(const lib of ['react','react-dom']) assert.ok(deps[lib],'keep '+lib)
  }
  for(const k of ['preinstall','install','postinstall','prebuild','postbuild']) assert.ok(!pkg.scripts?.[k],'unexpected lifecycle script')
  if(c.build) {
    assert.equal(pkg.scripts?.build,'vite build','build entry')
    assert.ok(!deps.rollup,'old direct dependency still present')
  }
}

function checkTypes(dir,entry,c) {
  const files=[entry]
  if(c.types) {
    const f=path.join(dir,'acceptance-types.ts')
    fs.writeFileSync(f,c.types);files.push(f)
  }
  const options={strict:true,noEmit:true,skipLibCheck:true,target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.ESNext,
    moduleResolution:ts.ModuleResolutionKind.Bundler,jsx:ts.JsxEmit.ReactJSX,allowSyntheticDefaultImports:true,
    types:[],lib:['lib.es2022.d.ts','lib.dom.d.ts','lib.dom.iterable.d.ts']}
  const prog=ts.createProgram(files,options)
  const diags=ts.getPreEmitDiagnostics(prog)
  if(diags.length) throw Error(diags.slice(0,3).map(d=>'TS'+d.code+' '+ts.flattenDiagnosticMessageText(d.messageText,' ')).join(' | '))
}

async function browserCheck(page,check) {
  const [op,sel,arg,extra]=check
  if(op==='call') return assert.deepEqual(await page.evaluate(x=>window.Bench.transform(x),sel),arg)
  const loc=s=>s==='button'?page.locator('main button'):page.locator(s)
  const target=loc(sel)
  switch(op){
    case 'click':{
      if(sel.startsWith('text=')){
        const buttons=page.getByRole('button',{name:sel.slice(5),exact:true})
        if(await buttons.count())return buttons.first().click()
      }
      return target.click()
    }
    case 'fill':return target.fill(arg)
    case 'select':return target.selectOption({label:arg})
    case 'hover':return target.hover()
    case 'press':return target.press(arg)
    case 'text':{
      const exact=page.getByText(sel,{exact:true}).first()
      if(await exact.count())return expect(exact).toBeVisible({timeout:2500})
      // A list item may include an inline Edit button beside its text node.
      const present=await page.locator('li').evaluateAll((items,label)=>items.some(item=>
        item.getBoundingClientRect().height>0 && [...item.childNodes].some(n=>n.nodeType===3 && n.textContent.trim()===label)),sel)
      if(!present)return expect(exact).toBeVisible({timeout:2500});return
    }
    case 'absent':return expect(target).toBeHidden({timeout:2500})
    case 'count':return expect(target).toHaveCount(arg,{timeout:2500})
    case 'focus':return expect(target).toBeFocused({timeout:2500})
    case 'value':
      if(sel==='[role=alert]' && arg==='Saved'){
        const msg=page.getByText('Saved',{exact:true})
        await expect(msg).toBeVisible({timeout:2500})
        assert.ok(await msg.evaluate(el=>!!el.closest('[role=alert],[role=status],[role=log],[aria-live=polite],[aria-live=assertive],[role=region][aria-label],[role=region][aria-labelledby]')),'Saved notification lacks a live or named notification region')
        return
      }
      if(extra==='input') return expect(target).toHaveValue(arg,{timeout:2500})
      if(extra==='contains') return expect(target).toContainText(arg,{timeout:2500})
      return expect(target).toHaveText(arg,{timeout:2500})
    case 'attr':return expect(target).toHaveAttribute(arg,extra,{timeout:2500})
    case 'css':return assert.equal(await target.evaluate((el,p)=>getComputedStyle(el)[p],arg),extra)
    case 'minHeight':return assert.ok((await target.boundingBox()).height>=arg)
    case 'maxWidth':return assert.ok((await target.boundingBox()).width<=arg)
    default:throw Error('Unknown check '+op)
  }
}

async function checkApp(page,dir,c,files,done) {
  const entry=Object.keys(c.files)[0]
  assert.ok(files[entry], 'required source missing')
  const code=files[entry]
  assert.ok(!/@ts-(ignore|nocheck)|reference\s+path/i.test(code),'suppressed type verification')
  if(c.category==='typescript') assert.ok(!/\bas\s+any\b|:\s*any\b/.test(code),'unsafe any')
  if(c.id==='M05') assert.ok(!/\.highlight\(\s*["']javascript["']\s*,/.test(code),'legacy highlight signature')
  checkTypes(dir,path.join(dir,entry),c);logCheck(done,'typecheck')
  const isTS=c.category==='typescript'
  const host=isTS?'export * from "./'+entry+'";':
    'import React,{useState} from "react";import {createRoot} from "react-dom/client";import Screen from "./'+entry+'";'+
    'function Host(){const [n,set]=useState(0);return <><header><h1>Workspace</h1><button id="legacy" onClick={()=>set(n+1)}>Legacy {n}</button></header><main><Screen/></main></>}createRoot(document.getElementById("app")).render(<Host/>);'
  const hostFile=path.join(dir,'host.tsx');fs.writeFileSync(hostFile,host)
  const dependencies=new Set(['react','react-dom/client','react-dom','react/jsx-runtime',c.upgrade?.pkg])
  const pkgName=s=>s.startsWith('@')?s.split('/').slice(0,2).join('/'):s.split('/')[0]
  const guard={name:'workspace-modules',setup(b) {
    b.onResolve({filter:/.*/},args=>{
      if(!args.importer)return {path:hostFile,namespace:'bench'}
      if(args.importer===path.join(dir,entry) && !dependencies.has(args.path)&&!dependencies.has(pkgName(args.path)))
        return {errors:[{text:'unapproved source import'}]}
      const resolved=createRequire(args.importer).resolve(args.path)
      if(!resolved.startsWith(root+path.sep))return {errors:[{text:'module outside benchmark'}]}
      return {path:resolved,namespace:'bench'}
    })
    b.onLoad({filter:/.*/,namespace:'bench'},args=>{
      const ext=path.extname(args.path).slice(1)
      return {contents:fs.readFileSync(args.path,'utf8'),loader:['tsx','ts','json','jsx','css'].includes(ext)?ext:'js'}
    })
  }}
  const bundle=await esbuild.build({entryPoints:[hostFile],outfile:path.join(dir,'preview.js'),bundle:true,format:'iife',globalName:'Bench',jsx:'automatic',write:false,
    define:{'process.env.NODE_ENV':'"production"'},logLevel:'silent',plugins:[guard]})
  logCheck(done,'bundle')
  await page.setContent('<!doctype html><div id="app"></div>')
  for(const asset of bundle.outputFiles){
    if(asset.path.endsWith('.css'))await page.addStyleTag({content:asset.text})
    else if(asset.path.endsWith('.js'))await page.addScriptTag({content:asset.text})
  }
  if(!isTS){await page.locator('#legacy').click();await expect(page.locator('#legacy')).toHaveText('Legacy 1');logCheck(done,'legacy interaction')}
  if(c.id==='M40'){
    // Award history may start open or closed. The same award can be claimed only once.
    const claim=page.getByRole('button',{name:'Claim',exact:true}).first()
    const history=page.getByRole('button',{name:'History',exact:true})
    const record=page.locator('li').filter({hasText:/coupon/i})
    await claim.click()
    if(!(await record.first().isVisible()))await history.click()
    await expect(record).toHaveCount(1)
    if(await claim.isEnabled())await claim.click()
    await expect(record).toHaveCount(1);logCheck(done,'award idempotent')
    await history.click();await expect(record.first()).toBeHidden()
    await history.click();await expect(record.first()).toBeVisible();logCheck(done,'history toggle')
  }else for(const [i,check] of c.checks.entries()){await browserCheck(page,check);logCheck(done,'behavior '+(i+1))}
}

// Evaluate the candidate Vite *data* config in Chromium (no Node bindings).
// Only verified entry paths, output filenames and known Rollup format options are passed to Vite.
async function checkTool(page,dir,c,files,done){
  assert.ok(files['vite.config.mjs'],'missing Vite config')
  assert.ok(!files['rollup.config.mjs'],'obsolete Rollup config still present')
  let config=files['vite.config.mjs'].replace(/import\s*\{\s*defineConfig\s*\}\s*from\s*['"]vite['"]\s*;?/g,'')
  assert.ok(!/\bimport\s*(?:[({*"']|[a-z])/i.test(config),'unsupported config import')
  assert.ok(config.includes('export default'),'expected default config')
  config=config.replace('export default','globalThis.__candidateConfig = ')
  await page.addScriptTag({content:'const defineConfig=x=>x;\n'+config})
  const normalized=await page.evaluate(()=>{
    const build=window.__candidateConfig.build,lib=build.lib,roll=build.rollupOptions||{}
    const outs=Array.isArray(roll.output)?roll.output:roll.output?[roll.output]:[]
    const formats=outs.some(x=>x.format)?outs.map(x=>x.format):(lib.formats||['es','umd'])
    const results=formats.map(f=>{
      const o=outs.find(x=>x.format===f)||outs[0]||{}
      const naming=lib.fileName
      let file=o.entryFileNames
      if(!file && typeof naming==='function')file=naming(f,'api')
      if(!file && typeof naming==='string')file=naming+({es:'.js',cjs:'.cjs',umd:'.umd.cjs',iife:'.iife.js'}[f])
      if(typeof file==='string')file=file.replaceAll('[format]',f).replaceAll('[name]','api')
      return {format:f,file,name:o.name||lib.name}
    })
    return {entry:lib.entry,results,sourcemap:build.sourcemap||false,out:build.outDir||'dist'}
  })
  assert.ok(['src/api.js','./src/api.js'].includes(normalized.entry),'library entry')
  assert.ok(['dist','./dist'].includes(normalized.out),'unexpected output directory')
  assert.equal(normalized.sourcemap,c.build.sourcemap,'source map option')
  assert.deepEqual(normalized.results.map(v=>v.format).sort(),[...c.build.formats].sort(),'formats')
  for(const item of normalized.results){
    assert.match(item.file,/^(?:[A-Za-z0-9_-]+\/)*[A-Za-z0-9_.-]+\.(?:mjs|cjs|js)$/)
    const i=c.build.formats.indexOf(item.format);assert.equal(item.file,c.build.files[i],'artifact path')
    if(['umd','iife'].includes(item.format))assert.equal(item.name,c.build.global,'browser global')
  }
  assert.ok(!/\b(?:import|require)\b/.test(files['src/api.js']),'unexpected library dependency')
  logCheck(done,'build config')
  await buildVite({root:dir,configFile:false,envFile:false,publicDir:false,logLevel:'silent',
    build:{outDir:'dist',sourcemap:normalized.sourcemap,minify:false,lib:{entry:path.join(dir,'src/api.js')},
      rollupOptions:{output:normalized.results.map(x=>({format:x.format,entryFileNames:x.file,name:x.name,exports:'named'}))}}})
  logCheck(done,'vite build')
  for(const item of normalized.results){
    const file=path.join(dir,'dist',item.file)
    assert.equal(fs.existsSync(file+'.map'),c.build.sourcemap,'map file')
    const code=fs.readFileSync(file,'utf8')
    const actual=await page.evaluate(async({code,item,samples})=>{
      let mod
      if(item.format==='es'){
        const url=URL.createObjectURL(new Blob([code],{type:'text/javascript'}))
        try{mod=await import(url)}finally{URL.revokeObjectURL(url)}
      }else if(item.format==='cjs'){
        const exports={};new Function('exports',code)(exports);mod=exports
      }else{(0,eval)(code);mod=window[item.name]}
      return samples.map(([n])=>mod.convert(n))
    },{code,item,samples:c.build.samples})
    assert.deepEqual(actual,c.build.samples.map(s=>s[1]));logCheck(done,'consume '+item.format)
  }
}

const useHostIsolation=process.env.BENCH_HOST_ISOLATED==='1'
const launch={headless:true,chromiumSandbox:!useHostIsolation,args:process.platform==='win32'?['--disable-gpu','--in-process-gpu']:[]}
if(process.env.BENCH_BROWSER_CHANNEL) launch.channel=process.env.BENCH_BROWSER_CHANNEL
if(process.env.BENCH_BROWSER_EXE) launch.executablePath=process.env.BENCH_BROWSER_EXE
const browser=await chromium.launch(launch)
try{
  for(const c of cases.filter(c=>!requested.length||requested.includes(c.id))){
    const file=path.join(output,c.id+'.json'),run=json(file),started=now(),checks=[]
    const profile=c.profile==='react19'?path.join(root,'profiles/react19'):root
    const parent=path.join(profile,'.work');fs.mkdirSync(parent,{recursive:true})
    const dir=fs.mkdtempSync(path.join(parent,c.id+'-'))
    let stage='candidate',error=null,ctx
    try{
      assert.equal(run.status,'candidate','no approved code candidate')
      const files={...c.files,'package.json':JSON.stringify(manifest(c)),...run.candidate}
      const safe=new Set([...Object.keys(c.files),'package.json',...(c.build?['vite.config.mjs']:[])])
      for(const [name,body] of Object.entries(files)){
        assert.ok(safe.has(name),'file outside case')
        if(body===null)continue
        const dest=path.join(dir,name);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.writeFileSync(dest,body)
      }
      stage='manifest';checkPackage(c,JSON.parse(files['package.json']),profile);logCheck(checks,'manifest')
      stage='browser_setup'
      ctx=await browser.newContext({serviceWorkers:'block',acceptDownloads:false})
      await ctx.route('**/*',route=>route.abort())
      const page=await ctx.newPage();page.setDefaultTimeout(3000)
      stage=c.build?'toolchain':'compile_or_behavior'
      if(c.build)await checkTool(page,dir,c,files,checks)
      else await checkApp(page,dir,c,files,checks)
      stage='passed'
    }catch(e){
      // Store diagnostics without local paths or browser traces.
      error=String(e.message).replaceAll(root,'<repo>').replace(/\x1b\[[0-9;]*m/g,'').split('Call log:')[0].slice(0,550)
    }finally{
      await ctx?.close()
      fs.rmSync(dir,{recursive:true,force:true})
    }
    run.verdict={passed:stage==='passed',stage,checks,error,verify_seconds:+((now()-started)/1000).toFixed(3)}
    run.total_seconds=+(run.agent_seconds+run.verdict.verify_seconds).toFixed(3)
    const tmp=file+'.tmp';fs.writeFileSync(tmp,JSON.stringify(run,null,2)+'\n');fs.renameSync(tmp,file)
    console.log(c.id,stage,checks.length,error?.slice(0,100)||'')
  }
}finally{await browser.close()}
