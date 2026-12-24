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
  assert.deepEqual(errors,[])
  console.log('PASS: hidden source preview, opt-in, per-row choice, Ctrl+click, mixed context menu, all, undo, narrow layout, game lock')
} finally {
  await browser?.close()
  await server.close()
}
