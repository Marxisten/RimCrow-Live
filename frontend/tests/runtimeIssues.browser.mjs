import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import ModDetails from '/src/features/mod/ModDetails.vue'
import DiagnosisPage from '/src/features/diagnosis/DiagnosisPage.vue'
import { useModStore } from '/src/features/mod/stores/modStore.js'
import { useAppStore } from '/src/app/stores/appStore.js'
import { useProfileStore } from '/src/features/profiles/profileStore.js'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'

const app=createApp({render(){return h('main',[h('div',{style:'width:380px;height:875px'},[h(ModDetails)]),
  state.uiState.diagnosisPane?h(DiagnosisPage):null])}})
app.use(createPinia()).use(Toast)
for (const name of ['viewer','preview','tooltip','long-press-feedback']) app.directive(name,{})
await setLocale('zh-CN')
const state=window.state=useAppStore()
const mods=window.mods=useModStore()
const profile=window.profile=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true}
state.isLoading=false
Object.assign(state.settings.ui,{detail_delay:0,mod_details_layout:[{id:'relations_info',visible:true}]})
const active=['demo.ship','demo.energy','demo.map','demo.job','demo.travel','demo.drawing','demo.clean']
const names=['示例模组 · 舰船扩展','能源框架','地图生成工具','船员工作','星际航行','维修面板','无报错的模组']
const info=(pid,i)=>({package_id:pid,name:names[i],path_hash:pid,path:'Mods/'+pid,store:'workshop'})
const member=pid=>({pid,name:names[active.indexOf(pid)],token:pid,stamp:[pid,'','','','']})
const issues=['游戏启动失败','无法生成地图','执行维修任务时出错','选定目的地后读档失败','维修面板无法打开'].map((title,i)=>({
  report:'report',line:54+i,title,kind:['conflict','conflict','self','related','self'][i],
  status:i===4?'review':'matching',score:[90,90,72,60,45][i],date:1798043000,repeats:1,
  source:'log',evidence:'evidence '+i,members:[member(active[0]),...([0,1,3].includes(i)?[member(active[i+1])]:[])],
}))
const faults=issues.map(r=>({line:r.line,title:r.title,evidence:r.evidence,level:'ERROR',count:1,children:[],impact:100,effect:'load',reason:r.title}))
const report={id:'report',profile:'default',filename:'Player.log',source:'assistant',actions:[],checks:[],base:[...active],
  created:1798043000,totals:{groups:5,omitted:0,repeats:5,omitted_repeats:0},
  graph:{problems:faults,mods:[],plan:{tokens:[],unavailable:'stale',skipped:[]}},
  issues:faults.map(f=>({...f,target_line:f.line,repeat_count:1,mods:[],trial:[],confidence:'suspected',basis:'assembly'}))}
window.calls=[]
window.pywebview={api:{
  diagnosis_reports:async(profile,action,data)=>{
    calls.push(action)
    const result=action==='runtime_issues'?{profile,rows:profile==='default'?issues:[]}
      :action==='index'?{history:[report],logs:[{name:'Player.log'},{name:'History_example_Player.log',archived:true}]}
      :action==='read'?{...report,verified_log:data.runtime&&!window.expired?'History_example_Player.log':''}:{line:data.line,lines:[]}
    return {status:'success',data:result}
  },
  get_install_sources_by_package_ids:async()=>({status:'success',data:{}}),
}}
mods.setMods({all_mods:active.map(info),active_load_order:[...active]})
window.select=i=>mods.selectMods([active[i]],active[i])
window.located=[]
mods.revealModReference=pid=>located.push(pid)
select(0)
app.mount('#app')
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/runtimeIssues',
  server:{host:'127.0.0.1',port:0,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'runtime-issues-test',resolveId(id){if(id==='/__run.js')return id},load(id){if(id==='/__run.js')return entry}}],
})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1420,height:905},deviceScaleFactor:1.5})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.stack?.slice(0,500))})
  const url='http://127.0.0.1:'+server.httpServer.address().port
  await page.route('**/*',r=>r.request().url().startsWith(url+'/')?r.continue():r.abort())
  await page.route(url+'/__run',r=>r.fulfill({contentType:'text/html',body:'<div id="app"></div><script type="module" src="/__run.js"></script>'}))
  await page.goto(url+'/__run')
  const rows=page.locator('[data-runtime-row]'), section=page.locator('[data-runtime-issues]')
  const scroll=page.locator('[data-runtime-scroll]')
  await section.waitFor({timeout:20000})
  page.setDefaultTimeout(6000)
  await section.scrollIntoViewIfNeeded()
  assert.equal(await rows.count(),5)
  assert.match(await page.locator('[data-runtime-current]').innerText(),/运行问题\s*5/)
  assert.match(await rows.first().innerText(),/能源框架/)
  assert.match(await rows.last().innerText(),/待复核/)
  assert.match(await rows.first().locator('[data-runtime-open]').getAttribute('title'),/#54/)
  const dimensions=await scroll.evaluate(el=>[el.clientHeight,el.scrollHeight,el.firstChild?.nextElementSibling?.getBoundingClientRect().height||el.querySelector('.slot').getBoundingClientRect().height])
  assert.ok(Math.abs(dimensions[0]-3*dimensions[2])<2 && dimensions[1]>dimensions[0],JSON.stringify(dimensions))
  if (process.env.RUNTIME_PREVIEW) await section.screenshot({path:process.env.RUNTIME_PREVIEW+'/example.png'})
  await page.locator('[data-runtime-locate]').first().click()
  assert.deepEqual(await page.evaluate(()=>located),['demo.energy'])
  await scroll.hover()
  await page.mouse.wheel(0,480)
  await page.waitForFunction(()=>document.querySelector('[data-runtime-scroll]').scrollTop>40)
  await rows.last().locator('[data-runtime-open]').click()
  await page.locator('[data-node="i:58"][aria-pressed=true]').waitFor()
  assert.equal(await page.locator('[data-graph-evidence]').getAttribute('aria-expanded'),'true')
  assert.match(await page.locator('[data-graph-detail]').innerText(),/evidence 4/)
  assert.equal(await page.locator('[data-diag-root] select').first().inputValue(),'History_example_Player.log')
  await page.evaluate(()=>{state.uiState.diagnosisPane=null;window.expired=true})
  await page.locator('[data-runtime-graph]').click()
  await page.locator('[data-node="i:54"][aria-pressed=true]').waitFor()
  assert.equal(await page.locator('[data-diag-root] select').first().inputValue(),'')
  assert.ok(await page.locator('[data-diag-local]').isDisabled())
  await page.evaluate(()=>state.uiState.diagnosisPane=null)
  await page.evaluate(()=>select(1))
  assert.equal(await rows.count(),1)
  assert.match(await rows.innerText(),/舰船扩展/)
  await page.evaluate(()=>{mods.activeIds=mods.activeIds.filter(x=>x!=='demo.ship')})
  assert.equal(await rows.locator('[data-relation-state=inactive]').count(),1)
  assert.match(await page.locator('[data-runtime-history]').innerText(),/历史\s*1/)
  await page.evaluate(()=>select(6))
  assert.equal(await section.count(),0)
  await page.evaluate(()=>select(0))
  await rows.first().waitFor()
  assert.equal(await scroll.evaluate(el=>el.scrollTop),0)
  assert.equal(await page.evaluate(()=>calls.filter(a=>a==='runtime_issues').length),1)
  await page.evaluate(()=>window.dispatchEvent(new CustomEvent('runtime-issues-changed',{detail:{profile_id:'default'}})))
  await page.waitForFunction(()=>calls.filter(a=>a==='runtime_issues').length===2)
  await page.evaluate(()=>{profile.currentProfileId='other'})
  assert.equal(await section.count(),0)
  assert.deepEqual(errors,[])
  console.log('PASS: three-row scroll, exact issue jump, per-pair state, history, profile and single index read',dimensions)
} finally {
  await browser?.close()
  await server.close()
}
