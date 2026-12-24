import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const core = 'ludeon.rimworld'
const first = 'demo.cosmic'
const second = 'demo.expansion'
const local = 'demo.local'
const installed = 'demo.bionics'
const missing = 'demo.medical'
const wid = '9000000005'
const original = [core, first, second, local]
const entry = `
import { createApp, h, nextTick } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import Panel from '/src/features/supplement/SavePrecheckDialog.vue'
import OrderWorkspace from '/src/features/load-order/OrderWorkspace.vue'
import Impact from '/src/features/mod/DependencyImpactDialog.vue'
import {useOrderWorkspaceStore} from '/src/features/load-order/orderWorkspaceStore'
import Confirm from '/src/shared/components/modal/Confirm.vue'
import { useSavePrecheckStore } from '/src/features/supplement/savePrecheckStore.js'
import { useConfirmStore } from '/src/shared/components/modal/confirmStore'
import { useModStore } from '/src/features/mod/stores/modStore'
import { useAppStore } from '/src/app/stores/appStore'
import { useProfileStore } from '/src/features/profiles/profileStore'
import {useOrderStore} from '/src/features/load-order/orderStore'
import { useWorkspaceStore } from '/src/features/workspace/workspaceStore'
import { useTaskStore } from '/src/app/stores/taskStore'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const app=createApp({render:()=>h('main',[h(Panel),h(Confirm),h(OrderWorkspace),h(Impact)])})
app.use(createPinia()).use(Toast)
for (const directive of ['viewer','preview','tooltip','long-press-feedback']) app.directive(directive,{})
await setLocale('zh-CN')
const {original,core,first,second,local,installed,missing,wid}=fixture
const calls=window.calls={subscribe:[],unsubscribe:[],wait:[],insert:[],forbidden:[]}
const forbidden=async (...args)=>{calls.forbidden.push(args);return {status:'error'}}
let draft = {ids:[...original, installed],base:original,updated:Date.now()}
let revision = 'r1'
window.pywebview={api:{
  load_order_workspace:async profile=>({status:'success',data:{platform:original,game:[core],profile,draft,revision}}),
  load_order_draft:async (key,payload,expected)=>{
    if (revision!==expected) return {status:'error'}
    revision=payload?revision+'x':''
    draft=payload?{...payload,updated:Date.now()}:null
    return {status:'success',data:{revision,draft}}
  },
  game_launch:forbidden,load_order_save_with_token:forbidden,load_order_save:forbidden,mods_delete:forbidden,
  steam_subscribe:forbidden,steam_unsubscribe:forbidden,
  get_install_sources_by_package_ids:async()=>({status:'success',data:{}}),
  smart_insert_mod_in_actives:async(ids,old)=>({status:'success',data:[core,...ids,...old.filter(id=>id!==core)]}),
}}
const state=useAppStore()
state.isLoading=false
state.settings.enable_action_prechecks=true
const profile=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true,use_workshop_mods:true,is_steam:true}
const mods=window.mods=useModStore()
window.dialog=useConfirmStore()
const names={
  [core]:'Core',[first]:'The Cosmic Odyssey - Bionic Enhancement',
  [second]:'Bionic Operations - Medical Expansion',[local]:'仿生手术 · 简体中文',
  [installed]:'Elite Bionics Framework',[missing]:'Medical Tools Framework',
}
const ids={[first]:'9000000001',[second]:'9000000002',[installed]:'9000000004',[missing]:wid}
const source=id=>({kind:'workshop',workshopId:ids[id],packageId:id,title:names[id],
  supportedVersions:['1.7'],url:'https://steamcommunity.com/sharedfiles/filedetails/?id='+ids[id]})
function record(id){
  const deps=id===second?[installed,missing]:[first,local].includes(id)?[installed]:[]
  return {package_id:id,name:names[id],path_hash:id,path:'Mods/'+id,
    store:ids[id]?'workshop':'local',source:id===core?'core':ids[id]?'workshop':'local',
    workshop_id:ids[id]||'',supported_versions:['1.7'],steam_status:{is_subscribed:!!ids[id]},
    rules:{dependencies:deps.map(target_id=>({target_id,effective:true}))},
    dependencies_mods:deps.map(key=>({package_id:key,display_name:names[key],workshop_url:source(key).url,workshop_id:ids[key]}))}
}
const workspace=useWorkspaceStore()
workspace.getInstallSourcesByPackageIdsMap=async()=>({
  [missing]:{originalSources:[source(missing)],replacementSources:[]}
})
mods.fetchAndCacheGhostMods=async()=>{}
const inventory=(arr,active)=>({all_mods:arr.map(record),active_load_order:active})
mods.setMods(inventory([...original,installed],original))
state.subscribeInstallSources=async sources=>{
  calls.subscribe.push(sources.map(s=>s.workshopId))
  return {success:true,taskId:'fake'}
}
state.unsubscribeWorkshopIds=async ids=>{calls.unsubscribe.push(ids);return false}
useTaskStore().waitForTaskCompletion=async taskId=>{
  calls.wait.push(taskId)
  return {status:'success',id:taskId,metrics:{target_details:{[wid]:{complete_reason:'installed'}}}}
}
state.requestModScan=async()=>true
window.scan=()=>mods.setMods(inventory([core,second,local,installed,missing],[...mods.activeIds]),{preserveListState:true})
mods.smartInsertMods=async ids=>{
  calls.insert.push([...ids])
  mods.setListIds('active',[core,...ids,...mods.activeIds.filter(id=>id!==core&&!ids.includes(id))])
  mods.updateInactiveIds()
  return true
}
window.orders=useOrderWorkspaceStore()
const store=window.store=useSavePrecheckStore()
window.runConflictSave = async () => {
  const eb='v1024.ebframework', optimizer='taranchuk.performanceoptimizer', expansion='akarthus.thecosmicodyssey.bionic'
  names[eb]='精英仿生体框架'; names[optimizer]='性能优化器'; names[expansion]='The Cosmic Odyssey - Bionic Enhancement'
  const dependency={package_id:eb, display_name:names[eb]}
  const frame={...record(eb), incompatible_mods:[{package_id:optimizer}]}
  const owner={...record(expansion),rules:{dependencies:[{target_id:eb}]},dependencies_mods:[dependency]}
  const all_mods=[record(core),frame,record(optimizer),owner]
  const previous=[core,eb,optimizer,expansion]
  mods.setMods({all_mods, active_load_order:previous})
  window.savedNow=[]
  const ok=async()=>({status:'success',data:{}})
  Object.assign(window.pywebview.api,{
    load_order_save_with_token:async ids=>{
      window.savedNow.push([...ids])
      return {status:'success',data:{saved:true,active_ids:[...ids],keep_inactive:[eb]}}
    },load_order_inactive_save:ok,backups_get_all:ok,mod_time_update:ok
  })
  await mods.changeModsActive([eb],false)
  window.finished=null
  useOrderStore().saveLoadOrder().then(result=>window.finished=result)
}
app.mount('#app')
window.openCheck=()=>{
  window.finished=null
  store.ensure({actionLabel:'保存'}).then(result=>window.finished=result)
}
await nextTick()
window.ready=true
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/precheck',
  server:{host:'127.0.0.1',port:55725,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'save-precheck',resolveId(id){if(id==='/__precheck.js')return id},load(id){if(id==='/__precheck.js')return entry}}],
})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1350,height:920},deviceScaleFactor:1.25})
  const errors=[]
  page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)})
  const base='http://127.0.0.1:'+server.httpServer.address().port
  await page.addInitScript(data=>{window.fixture=data},{original,core,first,second,local,installed,missing,wid})
  await page.route('**/*',route=>{
    const url=new URL(route.request().url())
    if(url.origin!==base)return route.abort()
    if(url.pathname!=='/__precheck')return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__precheck.js"></script></body></html>'})
  })
  await page.goto(base+'/__precheck')
  await page.waitForFunction(()=>window.ready,null,{timeout:30000})
  page.setDefaultTimeout(5500)
  const owner=id=>page.locator('[data-precheck-owner="'+id+'"]')
  const dep=(id,key)=>owner(id).locator('[data-precheck-dep="'+key+'"]')
  const active=()=>page.evaluate(()=>[...mods.activeIds])
  const confirm=async accept=>{
    await page.waitForFunction(()=>dialog.isVisible)
    const {title,label}=await page.evaluate(ok=>({title:dialog.state.title,label:ok?dialog.state.confirmText:dialog.state.cancelText}),accept)
    await page.getByRole('dialog',{name:title,exact:true}).getByRole('button',{name:label,exact:true}).click()
    await page.waitForFunction(()=>!dialog.isVisible)
  }
  const preview=async (name)=>{
    const out=process.env.RIMCROW_PREFLIGHT_PREVIEW
    await page.mouse.move(20,20)
    await page.waitForTimeout(900)
    if(out) {
      const box = await page.locator('[role=dialog]:visible').last().boundingBox()
      await page.screenshot({path:out.replace('precheck.png',name+'.png'),clip:{x:box.x-12,y:box.y-12,width:box.width+24,height:box.height+24}})
    }
  }
  await page.waitForFunction(()=>orders.pending)
  await page.locator('[data-order-workspace]').click()
  await page.locator('[data-order-restore]').waitFor()
  await preview('draft')
  await page.locator('[data-order-restore]').click()
  await page.waitForFunction(()=>mods.activeIds.includes(fixture.installed))
  await page.evaluate(()=>{window.deactivated=mods.changeModsActive([fixture.installed],false,{reviewImpact:true})})
  await page.locator('[data-impact-confirm]').waitFor()
  await preview('impact')
  await page.locator('[data-impact-confirm]').click()
  await page.waitForFunction(()=>!mods.activeIds.includes(fixture.installed))
  await page.waitForFunction(()=>!orders.draft)
  assert.deepEqual(await active(),original)
  console.log('PASS draft restoration, reverse dependency review and return to original')
  await page.locator('[data-gap-review]').click()
  await page.locator('[data-select-owners]').check()
  await preview('quiet')
  await page.locator('[data-disable-selected]').click()
  await page.waitForFunction(()=>mods.activeIds.length===1)
  assert.equal(await page.locator('[data-impact-confirm]:visible').count(),0)
  assert.equal(await page.evaluate(()=>dialog.isVisible),false)
  await page.locator('[data-precheck-cancel]').click()
  await page.locator('[data-undo-disable]').click()
  await page.waitForFunction(()=>mods.activeIds.length===4)
  assert.deepEqual(await active(),original)
  await page.evaluate(()=>mods.changeModsActive([fixture.first,fixture.second],false))
  await page.evaluate(()=>mods.changeModsActive([fixture.local],false))
  assert.equal(await page.locator('[role=dialog]:visible').count(),0)
  await page.locator('[data-undo-disable]').click()
  await page.locator('[data-undo-disable]').click()
  assert.deepEqual(await active(),original)
  console.log('PASS no modal for repeated, bulk and manual operations and undo')
  await page.evaluate(()=>openCheck())
  await owner(first).waitFor()
  assert.match(await dep(first,installed).innerText(),/Elite Bionics Framework/)
  assert.equal(await dep(second,installed).count(),1)
  assert.equal(await dep(second,missing).locator('[data-precheck-subscribe]').count(),1)
  assert.equal(await owner(local).locator('[data-precheck-unsubscribe]').count(),0)
  assert.doesNotMatch(await dep(second,missing).innerText(),/多个 Mod/)
  assert.match(await dep(first,installed).innerText(),/3 个 Mod/)
  const panel=page.locator('[role=dialog]').first()
  assert.ok((await panel.boundingBox()).height < 800)
  await page.evaluate(()=>document.fonts.ready)
  await page.waitForTimeout(340)
  if(process.env.RIMCROW_PREFLIGHT_PREVIEW)await page.screenshot({path:process.env.RIMCROW_PREFLIGHT_PREVIEW})
  await page.locator('[data-precheck-cancel]').click()
  await page.waitForFunction(()=>finished===false)
  assert.deepEqual(await active(),original)
  console.log('PASS shared installed and missing children, local source protection, cancel')
  await page.evaluate(()=>openCheck())
  assert.equal(await page.locator('[data-precheck-unsubscribe]').count(),0)
  for(const id of [first,second,local])assert.equal(await owner(id).locator('[data-precheck-disable]').count(),1)
  const disable=async id=>{
    const button=owner(id).locator('[data-precheck-disable]')
    await button.click()
    await page.waitForFunction(pid=>dialog.isVisible||!mods.activeIds.includes(pid),id)
    if(await page.evaluate(()=>dialog.isVisible)){
      await confirm(false)
      assert.ok((await active()).includes(id))
      await button.click()
      await confirm(true)
    }
    await page.waitForFunction(pid=>!mods.activeIds.includes(pid),id)
  }
  await disable(first)
  assert.deepEqual(await active(),[core,second,local])
  await disable(local)
  assert.deepEqual(await active(),[core,second])
  assert.deepEqual(await page.evaluate(()=>calls.unsubscribe),[])
  console.log('PASS workshop and local disable in the list only, no unsubscribe action')
  await page.locator('[data-missing-all]').check()
  await page.locator('[data-batch-subscribe]').click()
  await page.waitForFunction(()=>calls.wait.includes('fake'))
  assert.deepEqual(await page.evaluate(()=>calls.subscribe),[[wid]])
  assert.deepEqual(await active(),[core,second])
  await page.evaluate(()=>scan())
  await dep(second,missing).locator('[data-precheck-enable]').click()
  await page.waitForFunction(()=>mods.activeIds.includes(fixture.missing))
  await dep(second,installed).locator('[data-precheck-enable]').click()
  await page.waitForFunction(()=>mods.activeIds.includes(fixture.installed))
  if(await page.evaluate(()=>finished===null))await page.locator('[data-precheck-confirm]').click()
  await page.waitForFunction(()=>finished===true)
  assert.deepEqual((await active()).sort(),[core,second,installed,missing].sort())
  assert.deepEqual(await page.evaluate(()=>calls.unsubscribe),[])
  assert.deepEqual(await page.evaluate(()=>calls.forbidden),[])
  assert.deepEqual(errors,[])
  console.log('PASS subscription waits for inventory, inline enable and continue, no writes or launch')
  await page.evaluate(()=>window.runConflictSave())
  const eb='v1024.ebframework', optimizer='taranchuk.performanceoptimizer', expansion='akarthus.thecosmicodyssey.bionic'
  const frame=dep(expansion,eb)
  await frame.locator('[data-kept-inactive]').waitFor()
  assert.match(await frame.locator('[data-precheck-conflicts]').innerText(),/性能优化器/)
  for(const text of ['全选','仅选必要']){
    await page.getByRole('button',{name:text,exact:true}).click()
    assert.equal(await frame.getByRole('checkbox').isChecked(),false)
  }
  await preview('kept')
  await page.locator('[data-keep-current]').click()
  await page.waitForFunction(()=>window.finished===true)
  assert.deepEqual(await page.evaluate(()=>window.savedNow),[[core,optimizer,expansion]])
  assert.deepEqual(await page.evaluate(()=>mods.keptInactiveIds),[eb])
  assert.deepEqual(await page.evaluate(()=>calls.forbidden),[])
  assert.deepEqual(errors,[])
  console.log('PASS saved the exact remaining Mod order, no automatic conflict reactivation, launch or subscription')
} finally {
  await browser?.close()
  await server.close()
}
