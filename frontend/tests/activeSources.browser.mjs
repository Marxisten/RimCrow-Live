import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import {createServer} from 'vite'

const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import ModList from '/src/features/mod/list/ModList.vue'
import ContextMenu from '/src/shared/components/context-menu/ContextMenu.vue'
import {vSelectableList} from '/src/shared/directives/vSelection.js'
import {useAppStore} from '/src/app/stores/appStore'
import {useProfileStore} from '/src/features/profiles/profileStore'
import {useModStore} from '/src/features/mod/stores/modStore'
import {setLocale} from '/src/shared/i18n.js'
import {registerBuiltinCommands} from '/src/app/commands/builtinCommands'
import {useCommandStore} from '/src/shared/commands/commandStore'
import '/src/app/styles/toast.scss'
import '/src/app/styles/style.css'
const list=(listId,title,modelValue)=>h('div',{id:listId,style:'height:680px;min-width:0'},h(ModList,{title,listId,modelValue,listColor:listId==='active'?'success':'primary'}))
const app=createApp({render(){return h('main',{style:'display:grid;grid-template-columns:1fr 1fr;gap:9px;padding:8px'},[
  list('inactive','停用',mods.inactiveViewIds),list('active','启用',mods.activeIds),h(ContextMenu)])}})
app.use(createPinia()).use(Toast)
for(const directive of ['viewer','preview','tooltip','long-press-feedback']) app.directive(directive,{})
app.directive('selectable-list',vSelectableList)
await setLocale('zh-CN')
const ok=data=>({status:'success',data})
const asset=(package_id,name,store='workshop')=>({package_id,name,path_hash:store+package_id,path:store+'/'+package_id,store,supported_versions:['1.7']})
const pair=(pid,name)=>({...asset(pid,name,'self'),coexist_workshop_variant:asset(pid,name)})
const profile=window.profiles=useProfileStore()
const mods=window.mods=useModStore(), state=window.state=useAppStore()
registerBuiltinCommands()
const commands=window.commands=useCommandStore()
commands.setCommandContext({modStore:mods,appStore:state})
state.settings.self_mods_path='managed'
state.settings.workshop_mods_path='workshop'
state.settings.ui.show_dependency_graph=false
state.isLoading=false
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true,prefer_steam_launch:true,use_self_mods:false}
const ids=['ludeon.rimworld','a','b','c','online','local']
const rows=on=>[
  asset('ludeon.rimworld','核心','local'),(on?pair:asset)('a','XML Extensions'),
  (on?pair:asset)('b','HugsLib'),(on?pair:asset)('c','角色编辑器'),
  asset('online','Camera+'),asset('local','Local Patch','self'),pair('inactive','Mod Manager')]
mods.setMods({all_mods:rows(false),active_load_order:ids})
window.calls=[]
window.pywebview={api:{
  get_install_sources_by_package_ids:async()=>ok({}),
  mods_preview_source_pairs:async()=>{calls.push('preview');return ok({profile_id:'default',package_ids:['a','b','c','inactive']})},
  profiles_get:async()=>ok([]),
  profile_update:async(id,flags)=>{
    calls.push([id,flags])
    return ok({active_context:{...profile.activeContext,...flags},refresh_mode:'context'})
  },
  get_mod_list_core:async()=>ok({all_mods:rows(true),active_load_order:ids.slice().reverse(),active_context:profile.activeContext}),
  get_mod_list_enrichment:async()=>ok({}),
}}
app.mount('#app')
window.ready=true
`

const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/activeSources',
  server:{host:'127.0.0.1',port:0,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'source-test',resolveId(id){if(id==='/__source.js')return id},load(id){if(id==='/__source.js')return entry}}]})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1040,height:705}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.log('error',e.message)})
  await page.route('**/__source',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__source.js"></script>'}))
  await page.goto('http://127.0.0.1:'+server.httpServer.address().port+'/__source')
  await page.waitForFunction(()=>window.ready,null,{timeout:20000})
  page.setDefaultTimeout(4500)
  const el=sel=>page.locator(sel)
  const snapshot=async name=>{
    if(!process.env.RIMCROW_GRAPH_PREVIEW)return
    await page.waitForTimeout(250)
    await page.screenshot({path:join(process.env.RIMCROW_GRAPH_PREVIEW,'source-'+name+'.png')})
  }
  const source=el('#active [data-source-open]')
  const order=()=>page.evaluate(()=>[...mods.activeIds])
  const row=id=>el('#active [data-id="'+id+'"] .select-trigger').first()
  const btn=key=>el('[data-source-action="'+key+'"]')
  const scope=key=>el('[data-source-scope="'+key+'"]')
  assert.equal(await el('#inactive [data-source-open]').count(),0)
  await source.click()
  await page.waitForFunction(()=>document.querySelector('[data-source-hidden]')?.textContent.includes('3'))
  assert.deepEqual(await page.evaluate(()=>calls),['preview'])
  await snapshot('hidden')
  await el('[data-source-enable]').click()
  await page.waitForFunction(()=>document.querySelectorAll('[data-source-row]').length===3)
  assert.deepEqual(await page.evaluate(()=>calls[1]),['default',{use_self_mods:true}])
  assert.deepEqual(await order(),['ludeon.rimworld','a_steam','b_steam','c_steam','online','local'])
  assert.equal(await btn('steam').isDisabled(),true)
  await el('[data-source-row="b_steam"]').click()
  assert.match(await btn('local').innerText(),/2/)
  await btn('local').click()
  assert.deepEqual(await order(),['ludeon.rimworld','a','b_steam','c','online','local'])
  const copies=el('#inactive [data-inactive-copies]')
  const sourceTab=id=>el('#inactive [data-mod-source="'+id+'"]')
  const inactiveRows=()=>page.evaluate(()=>[...mods.inactiveViewIds])
  const initialSourceOrder=await order()
  for (const [tab,ordinary,extra] of [
    ['local','inactive',['b']],['online','inactive_steam',['a_steam','c_steam']],['all','inactive',['a_steam','b','c_steam']],
  ]) {
    await sourceTab(tab).click()
    assert.deepEqual(await inactiveRows(),[ordinary])
    assert.match(await copies.innerText(),/显示副本/)
    assert.equal(await copies.getAttribute('aria-pressed'),'false')
    if(tab==='all') await snapshot('copies-hidden')
    await copies.click()
    assert.deepEqual(await inactiveRows(),[ordinary,...extra])
    assert.equal(await copies.getAttribute('aria-pressed'),'true')
    for (const token of extra) await el('#inactive [data-id="'+token+'"] .select-trigger').first().waitFor()
    if(tab==='all') await snapshot('copies-shown')
    await copies.click()
    assert.deepEqual(await inactiveRows(),[ordinary])
    assert.deepEqual(await order(),initialSourceOrder)
  }
  console.log('PASS: hidden copies in all three views and reversible source projections')
  await row('a').click()
  await row('b_steam').click({modifiers:['Control']})
  assert.deepEqual(await page.evaluate(()=>[...mods.selectedIds]),['a','b_steam'])
  await source.click()
  assert.equal(await scope('selected').getAttribute('aria-pressed'),'true')
  assert.equal(await el('[data-source-row]').count(),2)
  await snapshot('selection')
  await btn('swap').click()
  assert.deepEqual(await order(),['ludeon.rimworld','a_steam','b','c','online','local'])
  assert.deepEqual(await page.evaluate(()=>[...mods.selectedIds]),['a_steam','b'])
  await row('a_steam').click({button:'right'})
  await page.getByText(/切换来源.*2/).last().hover()
  const swap=page.getByText(/逐项互换.*2/).last()
  await swap.waitFor({state:'visible'})
  await snapshot('menu')
  await swap.click()
  assert.deepEqual(await order(),['ludeon.rimworld','a','b_steam','c','online','local'])
  await source.click()
  await scope('all').click()
  assert.equal(await el('[data-source-row]').count(),3)
  await snapshot('all')
  await btn('steam').click()
  assert.deepEqual(await order(),['ludeon.rimworld','a_steam','b_steam','c_steam','online','local'])
  await page.evaluate(()=>mods.undoListHistory())
  assert.deepEqual(await order(),['ludeon.rimworld','a','b_steam','c','online','local'])
  await page.setViewportSize({width:700,height:490})
  await source.click()
  await scope('all').click()
  await snapshot('narrow')
  assert.ok(await page.evaluate(()=>Array.from(document.querySelectorAll('[data-source-dialog], [role=dialog] footer'))
    .every(n=>n.scrollWidth<=n.clientWidth+1 && n.getBoundingClientRect().bottom<=innerHeight+1)))
  await page.evaluate(()=>{state.isGameRunning=true})
  assert.equal(await btn('swap').isDisabled(),true)
  await page.keyboard.press('Escape')
  assert.equal(await source.isDisabled(),true)
  assert.deepEqual(await page.evaluate(()=>mods.inactiveIds),['inactive'])
  await page.evaluate(async()=>{
    state.isGameRunning=false
    await commands.executeCommand('mods.toggleSelectedCoexistenceSource')
  })
  assert.deepEqual(await order(),['ludeon.rimworld','a_steam','b','c','online','local'])
  await page.setViewportSize({width:1000,height:700})
  await page.evaluate(()=>{
    const items=Array.from({length:125},(_,i)=>{
      const package_id='demo.'+i
      return {package_id,store:'self',name:'Package '+i,path:'Local/'+i,
        coexist_workshop_variant:{package_id,store:'workshop',name:'Package '+i,path:'Steam/'+i}}
    })
    mods.clearSelection()
    mods.setMods({all_mods:items,active_load_order:items.map(m=>m.package_id)},{resetHistory:true})
  })
  await source.click()
  assert.equal(await el('[data-source-row]').count(),60)
  const search=el('[data-source-dialog] input[type=search]')
  await search.fill('demo.115')
  assert.equal(await el('[data-source-row]').count(),1)
  assert.match(await btn('steam').innerText(),/\b1$/)
  await btn('steam').click()
  assert.deepEqual((await order()).filter(id=>id.endsWith('_steam')),['demo.115_steam'])
  await page.evaluate(()=>{
    const rows=Array.from({length:120},(_,i)=>{
      const package_id='recent.'+i
      const t=i<2 ? 0 : new Date(2026,11,26,12,0,Math.min(i,118)).getTime()
      return {package_id,path_hash:package_id,name:'Package '+i,store:'workshop',path:'Steam/'+i,last_active_time:t,last_moved_time:t}
    })
    mods.clearSelection()
    mods.setMods({all_mods:rows,active_load_order:rows.map(m=>m.package_id)}, {resetHistory:true})
  })
  const original=await order()
  const sort=el('#active button').filter({hasText:'最近启用'}).first()
  await sort.click()
  await sort.getByText('时间',{exact:true}).hover()
  await sort.getByText('最近启用',{exact:true}).last().click()
  const stamp=el('#active [data-activation-time]')
  await stamp.first().waitFor()
  const visible=()=>stamp.evaluateAll(xs=>xs.map(x=>x.closest('[data-id]').dataset.id))
  assert.deepEqual((await visible()).slice(0,3),['recent.118','recent.119','recent.117'])
  assert.match(await stamp.first().innerText(),/12.?26.*12:01:58/)
  assert.equal(await el('#active [data-startup-mark="list"]').count(),0)
  await snapshot('recent')
  await sort.locator('xpath=following-sibling::*[1]').click()
  await page.waitForFunction(()=>document.querySelector('#active [data-activation-time]')?.closest('[data-id]').dataset.id==='recent.2')
  assert.match(await sort.innerText(),/最早启用/)
  assert.deepEqual(await order(),original)
  await el('#active').getByText('已排序',{exact:true}).click()
  await stamp.first().waitFor({state:'detached'})
  assert.deepEqual(await order(),original)
  assert.equal(await page.evaluate(()=>mods.isDirty),false)
  console.log('PASS: recent activation clock, direction toggle, tied batch, missing timestamps and original load order')
  await page.evaluate(()=>{
    const asset=(package_id,name,day,modified,source='steam')=>({
      package_id,name,path_hash:package_id,store:'workshop',path:'Steam/'+package_id,
      file_create_time:new Date(2026,11,modified).getTime(),file_modify_time:new Date(2026,11,modified).getTime(),
      time_subscribed:day ? new Date(2026,11,day,13,46,41).getTime() : 0,subscription_time_source:day ? source : '',
    })
    const items=[
      asset('older','旧订阅 · 今天更新',10,27), asset('unknown','订阅时间缺失',0,26),
      asset('new','同批订阅 A',23,23), asset('batch','同批订阅 B',23,23),
      asset('observed','仅检测到订阅',16,17,'observed'),
    ]
    const inactive=items.map(m=>({...m,package_id:'off.'+m.package_id,path_hash:'off.'+m.path_hash}))
    mods.clearSelection()
    mods.setMods({all_mods:[...items,...inactive],active_load_order:items.map(m=>m.package_id)}, {resetHistory:true})
    mods.inactiveSource='all'
  })
  const beforeSubscription=await order()
  for (const id of ['active','inactive']){
    const target=el('#'+id+' button').filter({hasText:'订阅时间'}).first()
    const prefix=id==='active'?'':'off.'
    await target.click()
    await target.getByText('时间',{exact:true}).hover()
    assert.equal(await target.getByText('文件创建时间',{exact:true}).isVisible(),false)
    await target.getByText('订阅时间',{exact:true}).last().click()
    const times=el('#'+id+' [data-subscription-time]')
    await times.first().waitFor()
    const orderByDate=()=>times.evaluateAll(xs=>xs.map(x=>x.closest('[data-id]').dataset.id))
    assert.deepEqual(await orderByDate(),['new','batch','observed','older','unknown'].map(x=>prefix+x))
    assert.equal(await times.first().innerText(),'12/23 13:46:41')
    assert.match(await times.nth(2).innerText(),/≈.*12\/16/)
    assert.match(await times.nth(2).getAttribute('title'),/估算/)
    assert.equal(await times.last().innerText(),'时间未知')
    await target.locator('xpath=following-sibling::*[1]').click()
    await page.waitForFunction(({id,first})=>document.querySelector('#'+id+' [data-subscription-time]')?.closest('[data-id]').dataset.id===first,{id,first:prefix+'older'})
    assert.deepEqual(await orderByDate(),['older','observed','new','batch','unknown'].map(x=>prefix+x))
    await target.locator('xpath=following-sibling::*[1]').click()
  }
  await snapshot('subscription')
  await el('#active').getByText('已排序',{exact:true}).click()
  await el('#active [data-subscription-time]').first().waitFor({state:'detached'})
  await el('#inactive').getByText('已排序',{exact:true}).click()
  await el('#inactive [data-subscription-time]').first().waitFor({state:'detached'})
  assert.deepEqual(await order(),beforeSubscription)
  assert.equal(await page.evaluate(()=>mods.isDirty),false)
  console.log('PASS: subscription dates, observed and missing times, both columns and directions, unchanged game order')
  await page.setViewportSize({width:1300,height:822})
  await page.evaluate(()=>{
    const ok=data=>({status:'success',data})
    const asset=(package_id,name,store,version)=>({package_id,name,store,version,
      path_hash:store+package_id,path:store+'/'+package_id,supported_versions:['1.7']})
    const pin={digest:'924beaad0f',previous:'82869c99bc',update:true}
    const paired=(id,name,version_lock)=>({...asset(id,name,'local','1.2.4'),
      coexist_workshop_variant:asset(id,name,'workshop','1.3.0'),version_lock})
    const items=[asset('ludeon.rimworld','核心','local','1.7'),
      paired('demo.library','拓展框架',pin),paired('demo.empire','帝国派系',pin),
      paired('demo.travel','远途旅行'),asset('demo.islands','群岛地貌','workshop','2.1.0'),
      paired('demo.road','远古道路',{digest:'1adf',stable:'1adf'}),
      asset('demo.tools','建筑工具箱','local','1.0')]
    const origin=items.map(m=>m.package_id==='demo.travel'?'demo.travel_steam':m.package_id)
    mods.clearSelection()
    mods.setMods({all_mods:items,active_load_order:origin},{resetHistory:true})
    window.operations=[]
    let response
    Object.assign(window.pywebview.api,{
      mod_version_preview:async(profile,order,ids,op,target)=>{
        operations.push([profile,order,ids,op,target])
        response={stage:'ready',result:ids.map(id=>({
          id,version:'1.2.4',next:'1.3.0',previous:'924beaad0f',digest:'35ebbcdcde',replace:true,
          state:op,eligible:id!=='demo.empire',added:op==='history'?[]:id==='demo.empire'?['missing.library']:['demo.tools'],
          removed:op==='history'?['demo.tools']:[],overlap:op==='history'?[{id:'demo.tools',files:['Shared.dll']}]:[],
          missing:id==='demo.empire'?['missing.library']:[],extraBytes:12345678,
        }))}
        return ok({token:'preview'})
      },
      mod_version_status:async()=>ok(response),
      mod_version_history:async()=>ok([{id:'82869c99bc',version:'1.2.2',current:false}]),
      mod_version_apply:async(token,ids)=>{
        operations.push([token,ids])
        response={stage:'done',result:ids.length}
        return ok(true)
      },
      get_mod_list_core:async()=>ok({all_mods:items,active_load_order:origin,active_context:profiles.activeContext}),
    })
  })
  const initial=await order()
  assert.deepEqual(await inactiveRows(),[])
  await copies.click()
  assert.deepEqual(await inactiveRows(),['demo.travel'])
  assert.match(await el('[data-inactive-locked]').innerText(),/3/)
  await el('[data-inactive-locked]').click()
  await el('[data-version-row="demo.library"]').waitFor()
  assert.equal(await el('[data-version-row]').count(),3)
  assert.equal(await el('[data-version-row] input:checked').count(),0)
  await page.keyboard.press('Escape')
  await copies.click()
  assert.deepEqual(await order(),initial)
  assert.deepEqual(await page.evaluate(()=>operations),[])
  console.log('PASS: locked copies open a read-only overview with no implicit action')
  const version=el('#active [data-version-open]')
  const op=name=>el('[data-version-action="'+name+'"]')
  const confirm=el('[data-version-confirm]')
  await version.click()
  assert.equal(await el('[data-version-row]').count(),6)
  assert.equal(await op('lock').isDisabled(),true)
  await snapshot('versions')
  await el('[data-version-tab="update"]').click()
  await el('[data-version-all]').check()
  assert.match(await op('update').innerText(),/2/)
  await op('update').click()
  await confirm.waitFor()
  assert.match(await confirm.innerText(),/1/)
  assert.match(await el('[data-version-space]').innerText(),/12 MiB/)
  assert.ok(await el('[data-version-row="demo.empire"] input').isDisabled())
  assert.match(await el('[data-version-desk]').innerText(),/missing.library/)
  await snapshot('versions-preview')
  await confirm.click()
  await op('lock').waitFor()
  assert.deepEqual(await page.evaluate(()=>operations),[
    ['default',initial,['demo.library','demo.empire'],'update',''],['preview',['demo.library']]])
  assert.deepEqual(await order(),initial)
  await page.keyboard.press('Escape')
  await row('demo.travel_steam').click({button:'right'})
  await page.getByText('版本锁定',{exact:true}).last().click()
  await op('lock').waitFor()
  assert.match(await op('lock').innerText(),/1/)
  assert.ok(await el('[data-version-row="demo.travel"] input').isChecked())
  await page.setViewportSize({width:800,height:540})
  await snapshot('versions-narrow')
  assert.ok(await page.evaluate(()=>Array.from(document.querySelectorAll('[data-version-desk], [role=dialog] footer'))
    .every(n=>n.scrollWidth<=n.clientWidth+1 && n.getBoundingClientRect().bottom<=innerHeight+1)))
  await el('[data-version-row="demo.library"] button').click()
  await page.getByText('恢复并锁定此版').click()
  await confirm.waitFor()
  assert.deepEqual(await page.evaluate(()=>operations.at(-1).slice(2)),[['demo.library'],'history','82869c99bc'])
  assert.match(await el('[data-version-desk]').innerText(),/Shared.dll/)
  assert.ok(await confirm.isDisabled())
  assert.ok(await el('[data-version-all]').isDisabled())
  await el('[data-version-row="demo.library"] input').check()
  assert.ok(await confirm.isEnabled())
  await page.evaluate(()=>{state.isGameRunning=true})
  assert.ok(await confirm.isDisabled())
  await page.keyboard.press('Escape')
  await page.evaluate(()=>{
    state.isGameRunning=false
    const rows=Array.from({length:1135},(_,i)=>({
      package_id:'batch.'+i,store:'workshop',path:'Steam/'+i,path_hash:'s'+i,name:'Mod '+i,
    }))
    mods.clearSelection()
    mods.setMods({all_mods:rows,active_load_order:rows.map(m=>m.package_id)},{resetHistory:true})
  })
  await version.click()
  assert.equal(await el('[data-version-row]').count(),80)
  await el('[data-version-all]').check()
  assert.match(await op('lock').innerText(),/1135/)
  await el('[data-version-desk] input[type=search]').fill('#1135')
  assert.equal(await el('[data-version-row]').count(),1)
  assert.ok(await op('lock').isDisabled())
  await el('[data-version-all]').check()
  await op('lock').click()
  await confirm.waitFor()
  assert.deepEqual(await page.evaluate(()=>operations.at(-1)[2]),['batch.1134'])
  assert.ok((await order()).length===1135)
  await page.keyboard.press('Escape')
  console.log('PASS: pinned versions, filtered batch, blocked dependency, selected preview, history and game lock')
  assert.deepEqual(errors,[])
  console.log('PASS: hidden source preview, opt-in, per-row choice, Ctrl+click, mixed context menu, all, undo, narrow layout, game lock')
} finally {
  await browser?.close()
  await server.close()
}
