import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {createServer} from 'vite'

const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
import {execFileSync} from 'node:child_process'

const pages = JSON.parse(execFileSync(process.env.RIMCROW_TEST_PYTHON || 'python', [
  '-X','utf8','-B','-c',
  'from backend.static_page import build_idle_home_html, build_idle_logs_html;import json;print(json.dumps([build_idle_home_html(),build_idle_logs_html()]))',
], {cwd:fileURLToPath(new URL('../..',import.meta.url)),encoding:'utf8'}).trim().split('\n').at(-1))
const entry = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import App from '/src/app/App.vue'
import {useAppStore} from '/src/app/stores/appStore'
import {useStartupStore} from '/src/app/stores/startupStore'
import {useModStore} from '/src/features/mod/stores/modStore'
import {useBriefStore} from '/src/features/mod/stores/briefStore'
import {useProfileStore} from '/src/features/profiles/profileStore'
import {useConfirmStore} from '/src/shared/components/modal/confirmStore'
import {setLocale,i18n} from '/src/shared/i18n.js'
import {vSelectableList} from '/src/shared/directives/vSelection.js'
import '/src/app/styles/toast.scss'
import '/src/app/styles/style.css'
const app=createApp(App)
app.use(createPinia()).use(Toast).use(i18n)
for(const directive of ['viewer','preview','tooltip','long-press-feedback']) app.directive(directive,{})
app.directive('selectable-list',vSelectableList)
await setLocale('zh-CN')
const ok=data=>({status:'success',data})
const ctx={profile_id:'default',game_version:'1.7',is_healthy:true,use_workshop_mods:true}
const asset=(package_id,version='',store='workshop')=>({package_id,version,name:'Demo '+package_id,
  path_hash:store+package_id,path:store+'/'+package_id,store,supported_versions:['1.7']})
const pair=(id,v,remote)=>({...asset(id,v,'local'),coexist_workshop_variant:asset(id,remote)})
const rows=[asset('ludeon.rimworld','','local'),asset('new'),pair('same','1','1'),pair('blank','',''),
  pair('changed','1','2'),{...pair('lock','1','2'),version_lock:{missing:false}},
  ...Array.from({length:200},(_,index)=>asset('row'+index))]
const ids=rows.map(r=>r.package_id==='same'?'same_steam':r.package_id)
const profiles=window.profiles=useProfileStore()
profiles.activeContext=ctx
profiles.currentProfileId=ctx.profile_id
const events=window.events=(name,detail)=>window.dispatchEvent(new CustomEvent(name,{detail}))
const resume=window.resume=(changed=false)=>events('app-resuming',{retained:true,config_changed:changed})
const calls=window.calls=[]
const data=window.pages
const api={
  profiles_get:async()=>ok([]),get_install_sources_by_package_ids:async()=>ok({}),
  get_startup_bootstrap:async()=>ok({active_context:ctx}),
  get_mod_list_core:async(defer)=>{ calls.push(['core',defer]);return ok({
    active_context:ctx,all_mods:rows,active_load_order:ids,library_pending:defer})},
  get_mod_list_library:async()=>new Promise(done=>{window.release=()=>done(ok({
    localsame:{ai_brief:{state:'ready',translation:'本地译文'}},
    workshopsame:{ai_brief:{state:'ready',translation:'线上译文'}},
  }))}),
  monitor_frontend_ready:async keep=>{calls.push(['ready',keep]);return ok({})},
  get_initial_data:async()=>{calls.push(['full']);return ok({})},
  load_order_workspace:async profile=>{calls.push(['compare']);return ok({profile,revision:'a',game:ids,platform:ids})},
  localize_workshop_mods:async(...args)=>{calls.push(['copy',...args]);return ok({task_id:'fake'})},
  monitor_silent_page:async view=>ok({html:data[view==='logs'?1:0]}),
  monitor_startup_progress:async()=>null,
  get_log_files:async()=>ok([{name:'Player.log',mtime:'now',size:100}]),
  read_log_page:async()=>ok({blocks:[{id:'1',message:'Runtime log sample',timestamp:1000,level:'Info'}]}),
  monitor_force_wake:async()=>{resume();return ok({})},
}
window.pywebview={api:new Proxy(api,{get:(obj,name)=>obj[name]|| (async()=>{
  if(String(name).includes('scan')) calls.push(['scan',name])
  return ok(null)
})})}
const state=window.state=useAppStore(),mods=window.mods=useModStore()
window.jobs=useBriefStore()
window.confirmDialog=useConfirmStore()
state.settings.ui.show_dependency_graph=false
state.settings.workshop_mods_path='workshop'
useStartupStore().run=async opt=>{
  opt.setupEventListeners()
  await opt.loadStartupCoreData()
  await opt.notifyFrontendReady()
  window.ready=true
}
app.mount('#app')
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/coexistResume',
  server:{host:'127.0.0.1',port:0,strictPort:false,hmr:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'source-test',resolveId(id){
    if(id==='../dev/temp/test.vue')return '/__empty.js'
    if(id==='/__source.js')return id
  },load(id){
    if(id==='/__empty.js')return 'export default {render:()=>null}'
    if(id==='/__source.js')return entry
  }}]})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1760,height:970}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.log('error',e.message)})
  await page.route('**/__source',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__source.js"></script>'}))
  await page.addInitScript(value=>{window.pages=value},pages)
  await page.goto('http://127.0.0.1:'+server.httpServer.address().port+'/__source')

  page.setDefaultTimeout(8500)
  await page.waitForFunction(()=>window.ready && window.release,null,{timeout:30000})
  await page.locator('[data-id="new"] .select-trigger').first().click()
  await page.locator('[data-library-loading]').first().waitFor()
  await page.evaluate(()=>release())
  await page.waitForFunction(()=>jobs.libraryState==='ready')
  assert.deepEqual(await page.evaluate(()=>[mods.takeModById('same').ai_brief.translation,
    mods.takeModById('same_steam').ai_brief.translation]), ['本地译文','线上译文'])
  console.log('PASS desktop first paint, deferred paired briefs')
  const row=id=>page.locator('[data-id="'+id+'"] .select-trigger').first()
  await row('new').click()
  for(const id of ['same_steam','blank','changed','lock']) await row(id).click({modifiers:['Control']})
  const menu=async(update)=>{
    await row('new').click({button:'right'})
    const cmd=page.getByText(update ? /从 Steam 更新本地.*2/ : /本地化共存（仅补缺）.*1/).last()
    await cmd.click()
    await page.waitForFunction(()=>confirmDialog.isVisible)
    const message=await page.evaluate(()=>confirmDialog.state.message)
    assert.match(message,update?/待更新 2 项，跳过 3 项/:/新增 1 个本地副本，跳过 4 项/)
    await page.getByText(update?'备份并更新':'开始本地化',{exact:true}).last().click()
    await page.waitForFunction(()=>!confirmDialog.isVisible)
  }
  await menu(false)
  await menu(true)
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>c[0]==='copy')),[
    ['copy',['workshopnew'],'workshop','',false],['copy',['workshopblank','workshopchanged'],'workshop','',true]])
  console.log('PASS add-only and explicit update menu, counts, separate dispatch, mixed status')
  const before=await page.evaluate(()=>{
    mods.activeIds=[...mods.activeIds].reverse()
    window.shell=document.querySelector('#app-shell')
    window.available=mods.allModsMap
    window.suspend=(view='home')=>events('app-suspending',{retained:true,desktop:true,view})
    return {ids:[...mods.activeIds],selection:[...mods.selectedIds]}
  })
  await page.waitForTimeout(220)
  const scrolled=await page.evaluate(()=>{
    const box=[...document.querySelectorAll('#app-shell *')].find(el=>el.scrollHeight>el.clientHeight+750 && el.clientHeight>250 && ['auto','scroll'].includes(getComputedStyle(el).overflowY))
    if (!box) return false
    window.box=box
    box.scrollTop=380
    return true
  })
  assert(scrolled)
  await page.waitForTimeout(140)
  await page.evaluate(()=>suspend())
  const idle=page.frameLocator('[data-silent-overlay] iframe')
  // A startup job finishing its inventory check during sleep must not queue a
  // full scan when there were no file changes and no mandatory upgrade.
  await page.evaluate(()=>state.requestModScan({startupWorkshopChanges:[],silentSuccess:true,preserveListState:true}))
  const nextDocument=()=>page.waitForEvent('framenavigated',{predicate:f=>f.parentFrame()===page.mainFrame()&&f.url()==='about:srcdoc'})
  await Promise.all([nextDocument(),idle.locator('.actions button').first().click()])
  await idle.getByText('Runtime log sample',{exact:true}).waitFor()
  await Promise.all([nextDocument(),idle.locator('#back-home').click()])
  await idle.locator('.actions #wake-btn').click()
  await page.locator('[data-silent-overlay]').waitFor({state:'detached'})
  assert.deepEqual(await page.evaluate(()=>({ids:[...mods.activeIds],selection:[...mods.selectedIds]})),before)
  assert(await page.evaluate(()=>available===mods.allModsMap && shell===document.querySelector('#app-shell') && box.scrollTop===380))
  await page.evaluate(()=>suspend('logs'))
  await idle.getByText('Runtime log sample',{exact:true}).waitFor()
  const compared=await page.evaluate(()=>calls.filter(c=>c[0]==='compare').length)
  await page.evaluate(()=>resume(true))
  await page.waitForFunction(n=>calls.filter(c=>c[0]==='compare').length>n,compared)
  assert.deepEqual(await page.evaluate(()=>({ids:[...mods.activeIds],selection:[...mods.selectedIds]})),before)
  assert.deepEqual(await page.evaluate(()=>calls.filter(c=>['full','scan','core','ready'].includes(c[0]))),[['core',true],['ready',true]])
  // A slow reply from an earlier inventory must never overwrite a fresh one.
  await page.evaluate(async()=>{
    const previous=window.release
    const stale=jobs.hydrateLibrary()
    for(let i=0;window.release===previous && i<250;i++) await new Promise(done=>setTimeout(done,10))
    if(window.release===previous) throw new Error('No second request for local briefs')
    const oldResolve=window.release
    await jobs.hydrateLibrary(false)
    delete mods.takeModById('same').ai_brief
    oldResolve()
    await stale
  })
  assert.equal(await page.evaluate(()=>mods.takeModById('same').ai_brief),undefined)
  await page.evaluate(async()=>{
    suspend()
    await state.requestModScan({specificPaths:['C:/Mods/new'],preserveListState:true})
  })
  assert.equal(await page.evaluate(()=>calls.filter(c=>c[0]==='scan').length),0)
  await page.evaluate(()=>resume(false))
  await page.waitForFunction(()=>calls.some(c=>c[1]==='scan_mods'))
  assert.equal(await page.evaluate(()=>calls.filter(c=>c[0]==='scan').length),1)
  console.log('PASS stale library ignored, only a real path change queues a scan during sleep')
  assert.deepEqual(errors,[])
  console.log('PASS home, logs, wake, unchanged and changed game configuration, no reload, live selection, scroll and order')
} finally {
  if (browser) await browser.close()
  await server.close()
}
