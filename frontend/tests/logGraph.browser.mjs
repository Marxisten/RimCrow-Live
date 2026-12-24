import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import { createServer } from 'vite'
const {chromium}=createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE||'playwright')
const names=['Core','地形扩展（示例）','山地框架','建造面板','界面图标包']
const base=['ludeon.rimworld','example.terrain','example.library','example.menu','example.icons']
function event(line,title,evidence,effect,impact,count=1,level='ERROR',children=[],related=[]) {
  return {line,title,evidence,level,effect,impact,count,children,child_count:children.length,
    child_repeats:children.reduce((v,c)=>v+c.count,0),related}
}
const problems=[
  event(118,'地图生成中断','Could not generate map for tile 205. Failed to initialize mod [example.terrain] (Terrain.MountainDef)','map',100,1,'ERROR',[],[492]),
  event(245,'建造菜单初始化失败','Exception in Window.OnGUI [example.terrain]','feature',50,4,'ERROR',[],[492,613]),
  event(371,'自定义图标加载失败','Missing icon UI/Mountain','visual',10,1,'WARNING',[],[613]),
  event(492,'地形类型缺失','Could not find type named Terrain.Mountain','feature',50,12),
  event(613,'绘制了空贴图','null texture passed to GUI.DrawTexture','visual',10,15773,'WARNING'),
]
const reason='地图生成中断时日志点名了地形扩展。先单独试停它，保留山地框架，再用相同种子测试。'
function mod(i,lines,score,weight,why,selected=false) {
  const advice=selected?'pause':'keep'
  const role=selected?'suspect':'related'
  return {pid:base[i],token:base[i],name:names[i],score,weight,lines,line:lines[0],impact:problems.find(p=>p.line===lines[0]).impact,
    selected,level:i===4?'WARNING':'ERROR',advice,why,blocked:selected?'':'reference',
    links:lines.map(line=>({line,role,advice,why,evidence:selected?'direct':'mention',weight}))}
}
const mods=[mod(1,[118,245],90,90,reason,true),mod(2,[118],20,20,'只作为依赖出现，保留框架。'),
  mod(3,[245,371],10,20,'先排查关联扩展。'),mod(4,[371],2,20,'仅图标缺失。')]
const issues=problems.map((p,i)=>({target_line:p.line,level:p.level,title:p.title,reason:i?p.title:reason,
  cause:'other',evidence:p.evidence,children:[],repeat_count:p.count,moves:[],
  mods:mods.filter(m=>m.lines.includes(p.line)).map(m=>({package_id:m.pid,name:m.name,role:m.links[0].role}))}))
problems.forEach((p,i)=>p.reason=issues[i].reason)
const report={id:'log-graph-test',profile:'default',filename:'Player.log',base,source:'assistant',
  totals:{groups:5,omitted:0,repeats:15791},checks:[],actions:[],issues,graph:{mods,problems,ai:true,
    plan:{tokens:[base[1]],total:2,branches:2,covered:[118,245],skipped:[371,492,613].map(line=>({line,reason:'reference'})),exact:true}}}

const entry=`
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import VueVirtualScroller from 'vue-virtual-scroller'
import 'vue-virtual-scroller/dist/vue-virtual-scroller.css'
import Viewer from '/src/features/app-log/LogViewer.vue'
import Diagnosis from '/src/features/diagnosis/DiagnosisPage.vue'
import Menu from '/src/shared/components/context-menu/ContextMenu.vue'
import { useAppStore } from '/src/app/stores/appStore'
import { useLogStore } from '/src/features/app-log/logStore'
import { useProfileStore } from '/src/features/profiles/profileStore'
import { useModStore } from '/src/features/mod/stores/modStore'
import { useConfirmStore } from '/src/shared/components/modal/confirmStore'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const app=createApp({render(){return h('main',[h(Viewer),state.uiState.diagnosisPane?h(Diagnosis):null,h(Menu)])}})
app.use(createPinia()).use(Toast).use(VueVirtualScroller)
for(const directive of ['viewer','preview','tooltip','long-press-feedback'])app.directive(directive,{})
await setLocale('zh-CN')
window.calls=[]
window.drafts=[]
window.saves=[]
window.requests=[]
const r=fixture.report
const ok=data=>({status:'success',data})
const onSave=async(...args)=>saves.push(args)
window.pywebview={api:{
  get_log_files:async source=>ok([{name:source==='game'?'Player.log':'app.log',mtime:1}]),
  read_log_page:async()=>ok({blocks:r.issues.map(i=>({message:i.evidence,level:i.level,level_name:i.level,
    id:String(i.target_line),line_number:i.target_line,timestamp:'12:20:18',raw_lines:[i.evidence],count:i.repeat_count})),has_more:false}),
  ai_estimate_assistant_session_request:async()=>ok({}),
  ai_scan_global_errors:async()=>ok({condensed_data:{total_repeat_count:15791,errors:r.issues},estimated_tokens:200}),
  ai_execute_assistant_session:async({assistant_context:c})=>{
    requests.push(c)
    if(window.holdResult)await new Promise(resolve=>window.showResult=resolve)
    return ok(c.request_payload.diagnose||c.question.startsWith('分析日志')
       ? {analysis:'先试停地形扩展，再用相同种子重新生成地图。',reasoning:'TRACE_DO_NOT_SHOW',log_issues:r.issues}
       : {analysis:'这是一条普通回答。'})
  },
  diagnosis_reports:async(profile,action,data)=>{
    calls.push({profile,action,data})
    if(action==='index')return ok({logs:[{name:'Player.log'}],history:[r]})
    if(action==='context')return ok({line:data.line,lines:[[data.line,'Verified original line '+data.line]]})
    if(action==='read' && window.staleReport) return ok({...r,graph:{...r.graph,priority:null,
      plan:{...r.graph.plan,tokens:[],unavailable:'stale'},mods:r.graph.mods.map(m=>({...m,selected:false,blocked:'stale'}))}})
    if(action==='minimum_trial'){drafts.push(data);return ok({token:'new'})}
    return ok(r)
  },
  diagnostics_lab:async()=>ok({draft:window.previous?{token:'old'}:null}),
  get_install_sources_by_package_ids:async()=>ok({}),
  load_order_save_with_token:onSave,load_order_save:onSave,game_launch:onSave,game_trial_launch:onSave,
}}
const state=window.state=useAppStore()
state.isLoading=false
state.settings.ai={...state.settings.ai,enabled:true}
state.settings.debug_mode=false
window.dialog=useConfirmStore()
const profile=window.profile=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true}
const mods=window.mods=useModStore()
mods.setMods({all_mods:r.base.map((package_id,i)=>({package_id,name:fixture.names[i],path_hash:package_id,path:'Mods/'+package_id,
  source:i?'workshop':'core',store:i?'workshop':'local'})),active_load_order:r.base})
state.uiState.showLogDrawer=true
const logs=window.logs=useLogStore()
logs.setSelectedFile('game','Player.log')
logs.showSidebar=true
app.mount('#app')
window.ready=true
`
const server=await createServer({root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/log-graph',
  server:{host:'127.0.0.1',port:55732,strictPort:false,hmr:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify','markdown-it','highlight.js','vue-virtual-scroller']},
  plugins:[{name:'log-graph',resolveId(id){if(id==='/__graph.js')return id},load(id){if(id==='/__graph.js')return entry}}]})
let browser,page
const screenshot=async n=>{
  if(process.env.RIMCROW_GRAPH_PREVIEW&&page)await page.screenshot({path:join(process.env.RIMCROW_GRAPH_PREVIEW,'graph-'+n+'.png')})
}
try{
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH||undefined})
  page=await browser.newPage({viewport:{width:1720,height:990},deviceScaleFactor:1})
  const errors=[]
  page.on('pageerror',err=>{errors.push(err.message);console.error(err.stack)})
  page.on('console',msg=>{if(msg.type()==='error')console.error(msg.text().slice(0,400))})
  const origin='http://127.0.0.1:'+server.httpServer.address().port
  await page.addInitScript(data=>window.fixture??=data,{report,names})
  await page.route('**/*',route=>{
    const u=new URL(route.request().url())
    if(u.origin!==origin)return route.abort()
    if(u.pathname!=='/__graph')return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!DOCTYPE html><html><meta charset="utf-8"><style>body{background:#0e1422}</style><body><div id="app"></div><script type="module" src="/__graph.js"></script></body></html>'})
  })
  await page.goto(origin+'/__graph')
  await page.waitForFunction(()=>window.ready,null,{timeout:35000})
  page.setDefaultTimeout(5500)
  const loc=s=>page.locator('[data-'+s+']')
  const text=page.locator('textarea:visible').first()
  const send=async value=>{await text.fill(value);await text.press('Enter')}
  await send('这里的韩文是什么情况？')
  await page.getByText('这是一条普通回答。').last().waitFor()
  assert.equal(await loc('graph-preview').count(),0)
  await page.evaluate(()=>{
    window.holdResult=true
    window.fixture.report.graph.repeated={menu_art:14292,screenshot_key:4864,toolbar:9444}
  })
  await send('分析日志问题')
  await loc('checking-log').waitFor()
  await page.waitForFunction(()=>!!window.showResult)
  await page.evaluate(()=>{window.holdResult=false;window.showResult()})
  await loc('graph-preview').waitFor()
  assert.equal(await loc('checking-log').count(),0)
  assert.equal(await page.getByText('TRACE_DO_NOT_SHOW').count(),0)
  assert.equal(await loc('log-flood').first().getAttribute('open'),null)
  await loc('log-flood').first().locator('summary').click()
  assert.match((await loc('log-flood').first().innerText()).replaceAll(',',''),/14292.+4864.+9444/s)
  assert.match(await loc('log-flood').first().innerText(),/Auto-open is ON.+OFF.+Esc/s)
  await loc('log-flood').first().locator('summary').click()
  assert.equal(await loc('diagnostic-mod-row').count(),report.graph.mods.length)
  assert.equal(await loc('log-analysis-detail').first().getAttribute('open'),null)
  assert.equal(await loc('diagnostic-mod-row').first().getAttribute('data-diagnostic-mod-row'),'example.terrain')
  await loc('diagnostic-mod-row').first().click({button:'right'})
  await page.getByText('定位 Mod',{exact:true}).first().waitFor()
  await page.keyboard.press('Escape')
  await page.getByText('定位 Mod',{exact:true}).first().waitFor({state:'hidden'})
  assert.equal(await loc('expand-graph').isVisible(),true)
  await screenshot('chat')
  await loc('expand-graph').click()
  await loc('graph-viewport').waitFor()
  assert.equal(await loc('node="m:example.terrain"').count(),1)
  assert.equal(await page.locator('[data-node^="i:"]').count(),5)
  await page.waitForTimeout(300)
  await screenshot('network')
  await loc('graph-shared').click()
  assert.ok(await page.locator('[data-node].dim').count())
  await loc('node="m:example.terrain"').click()
  assert.match(await loc('graph-formula').innerText(),/90 = 100 × 0.9/)
  await loc('graph-evidence').click()
  await loc('log-excerpt').first().click()
  await page.getByText('Verified original line 118',{exact:false}).waitFor()
  await screenshot('evidence')
  await loc('graph-evidence').click()
  await loc('node="m:example.terrain"').click({button:'right'})
  await page.getByText('定位 Mod',{exact:true}).first().waitFor()
  await page.keyboard.press('Escape')
  await loc('graph-ask').click()
  await loc('graph-quote').waitFor()
  await send('解释一下这句')
  await page.waitForFunction(()=>window.requests.length===3)
  assert.equal(await page.evaluate(()=>requests[2].request_payload.followup),true)
  assert.match(await page.evaluate(()=>requests[2].question),/引用日志 Player.log.*example.terrain.*#118/)
  assert.equal(await loc('graph-preview').count(),1)
  assert.equal(await page.evaluate(()=>calls.filter(c=>c.action==='assistant').length),1)
  await loc('graph-wide').click()
  await page.waitForTimeout(450)
  await screenshot('wide')
  await loc('graph-wide').click()
  await loc('graph-query').fill('371')
  await loc('graph-query').press('Enter')
  assert.equal(await loc('node="i:371"').getAttribute('aria-pressed'),'true')
  await loc('graph-all').click()
  await loc('zoom-in').click()
  await loc('zoom-fit').click()
  await page.setViewportSize({width:1280,height:800})
  await page.waitForTimeout(450)
  await screenshot('small')
  assert.ok(await loc('graph-viewport').evaluate(el=>el.scrollWidth<=el.clientWidth+2&&el.scrollHeight<=el.clientHeight+2))
  await loc('graph-minimum').click()
  await page.waitForTimeout(250)
  await screenshot('plan')
  assert.equal(await loc('save-minimum').isEnabled(),true)
  await page.evaluate(()=>window.previous=true)
  await loc('save-minimum').click()
  await page.waitForFunction(()=>window.dialog.isVisible)
  await page.evaluate(()=>window.dialog.cancel())
  assert.equal(await page.evaluate(()=>drafts.length),0)
  await loc('save-minimum').click()
  await page.waitForFunction(()=>window.dialog.isVisible)
  await page.evaluate(()=>window.dialog.confirm())
  await loc('minimum-saved').waitFor()
  assert.deepEqual(await page.evaluate(()=>drafts[0].ids),base.filter(id=>id!==base[1]))
  assert.equal(await page.evaluate(()=>drafts[0].previous),'old')
  assert.deepEqual(await page.evaluate(()=>[...mods.activeIds]),base)
  assert.deepEqual(await page.evaluate(()=>saves),[])
  await loc('graph-original').click()
  await loc('log-return-graph').click()
  await loc('minimum-saved').waitFor()
  await loc('graph-original').click()
  await page.setViewportSize({width:1720,height:990})
  await loc('tour="log-viewer-auto-analyze"').click()
  await page.waitForFunction(()=>requests.length===4)
  assert.equal(await page.evaluate(()=>requests[3].request_payload.diagnose),true)
  assert.equal(await loc('graph-preview').count(),2)
  await loc('tour="log-tab-app"').click()
  await loc('log-debug-required').waitFor()
  assert.equal(await loc('diagnosis-graph').count(),0)
  await page.evaluate(()=>state.uiState.diagnosisPane={id:fixture.report.id,filename:'Player.log'})
  await loc('diag-graph').click()
  await loc('graph-viewport').waitFor()
  assert.equal(await loc('graph-ask').count(),0)
  // Open a fresh report with one gameplay blocker and a separate visual issue.
  const split=structuredClone(report)
  const alt=split.graph.mods.at(-1)
  Object.assign(alt,{score:9,weight:90,selected:true,advice:'pause',blocked:'',why:'图标路径来自该包，稍后可单独复测。'})
  Object.assign(alt.links[0],{weight:90,evidence:'direct',advice:'pause',why:alt.why})
  split.graph.priority={...split.graph.plan,deferred:[371],skipped:split.graph.plan.skipped.filter(r=>r.line!==371)}
  split.graph.plan={tokens:[base[1],base[4]],total:3,branches:3,covered:[118,245,371],exact:true,skipped:split.graph.priority.skipped}
  await page.addInitScript(data=>window.fixture=data,{report:split,names})
  await page.reload()
  await page.waitForFunction(()=>window.ready,null,{timeout:35000})
  await send('分析日志问题')
  await loc('graph-plan').click()
  await loc('minimum-trial').waitFor()
  assert.ok(await page.getByText('暂时停用 2 项').isVisible())
  await loc('trial-steps').waitFor()
  assert.match(await loc('trial-steps').innerText(),/地图种子/)
  await page.getByRole('button',{name:/先排查严重问题/}).click()
  await page.getByText('暂时停用 1 项').waitFor()
  await page.getByText('稍后排查 · 1 个问题').waitFor()
  await page.evaluate(()=>{state.isLoading=true})
  assert.ok(await loc('save-minimum').isDisabled())
  await page.evaluate(()=>{state.isLoading=false})
  await screenshot('urgent')
  await loc('save-minimum').click()
  await loc('minimum-saved').waitFor()
  assert.equal(await page.evaluate(()=>drafts[0].scope),'priority')
  assert.deepEqual(await page.evaluate(()=>drafts[0].ids),base.filter(id=>id!==base[1]))
  await page.evaluate(()=>window.staleReport=true)
  await page.getByRole('button',{name:'返回图谱'}).click()
  await loc('graph-minimum').click()
  await page.getByRole('alert').filter({hasText:'正式清单有变化'}).waitFor()
  assert.ok(await loc('save-minimum').isDisabled())
  assert.equal(await loc('trial-steps').count(),0)
  assert.equal(await page.evaluate(()=>drafts.length),1)
  assert.deepEqual(await page.evaluate(()=>saves),[])
  assert.deepEqual(errors,[])
  console.log('PASS ordinary chat, one-click, graph, evidence, quote, projection, minimised trial, history and Debug boundaries')
}catch(e){
  await screenshot('failure')
  if(page)console.error(await page.evaluate(()=>({text:document.body.innerText.slice(-650),calls:window.calls?.map(c=>c.action),requests:window.requests?.length})))
  throw e
}finally{
  await browser?.close()
  await server.close()
}
