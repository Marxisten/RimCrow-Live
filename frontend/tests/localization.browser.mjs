import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {createServer} from 'vite'
const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')

const entry = `
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import ModList from '/src/features/mod/list/ModList.vue'
import ModDetails from '/src/features/mod/ModDetails.vue'
import {useAppStore} from '/src/app/stores/appStore'
import {useProfileStore} from '/src/features/profiles/profileStore'
import {useModStore} from '/src/features/mod/stores/modStore'
import {useBriefStore} from '/src/features/mod/stores/briefStore'
import {useLocalizationStore} from '/src/features/mod/stores/localizationStore'
import {useConfirmStore} from '/src/shared/components/modal/confirmStore'
import {setLocale} from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const list=(listId,title,modelValue)=>h('div',{id:listId,style:'height:680px;min-width:0'},h(ModList,{title,listId,modelValue,listColor:listId==='active'?'success':'primary'}))
const app=createApp({render(){return h('main',{style:'display:grid;grid-template-columns:390px minmax(0,1fr) minmax(0,1fr);gap:9px;padding:8px'},[
  h('aside',{style:'height:680px'},h(ModDetails)),list('inactive','停用',mods.inactiveViewIds),list('active','启用',mods.activeIds)])}})
app.use(createPinia()).use(Toast)
for(const directive of ['viewer','preview','tooltip','selectable-list','long-press-feedback']) app.directive(directive,{})
await setLocale('zh-CN')
const ok=data=>({status:'success',data})
const ready={state:'ready',translation:'中文介绍',steps:{translation:true,conflicts:true,related:true},conflicts:[],related:[]}
const asset=(package_id,name,extra={})=>({package_id,name,title_zh:name,path_hash:package_id,ai_brief:{...ready},path:'Mods/'+package_id,store:'workshop',...extra})
const snapshot={
  conditions:['extension'],assets:{
    ship:{total:62,native:0,groups:[
      {count:4,packs:['ship.zh'],examples:['FuelPerTile','StoredChemfuel']},
      {count:58,packs:[],examples:['UpdateNotice_Title','UpdateNotice_Body','UpdateNotice_Confirm']}]},
    'ship.zh':{pack:true,has_zh:true},'ex.zh':{pack:true,has_zh:true},
    ex:{total:8,native:0,groups:[{count:8,packs:['ex.zh'],examples:['Ex_Label']}]},
    base:{total:12,native:12,groups:[]},unknown:{total:0,native:0,groups:[]},
    a:{total:14,native:0,groups:[{count:14,packs:[],examples:['Health']}]},
    b:{total:5,native:0,groups:[{count:5,packs:[],examples:['Label']}]}
  },links:[
    {id:'ship-link',owner:'ship',pack:'ship.zh',source:'script',decision:null,hits:4},
    {id:'possible',owner:'ex',pack:'ex.zh',source:'candidate',decision:null,hits:8},
  ]}
window.requests=[]
window.scanCalls=0
window.work=0
window.high=0
window.saved=new Set()
async function simulate(){
  window.high=Math.max(window.high,++window.work)
  await new Promise(resolve=>setTimeout(resolve,60))
  window.work--
}
window.pywebview={api:{
  get_install_sources_by_package_ids:async()=>ok({}),
  mod_localization_missing:async(profile,owner,packs)=>ok(owner==='ship'&&packs[0]==='ship.zh'
    ? ['UpdateNotice_Title','UpdateNotice_Body','UpdateNotice_Confirm',...Array.from({length:55},(_,i)=>'Key_'+i)] : []),
  smart_insert_mod_in_actives:async(added,active)=>ok([...active,...added]),
  mod_localization_inventory:async(profile,ids)=>{
    window.scanCalls++
    if(window.rejectScan)return {status:'error'}
    if(window.slow)await new Promise(r=>setTimeout(r,120))
    return ok(structuredClone(snapshot))
  },
  mod_localization_review:async(profile,ids,recheck)=>{
    requests.push(['pairs',ids,recheck])
    await simulate()
    if(window.fail)return {status:'error',data:{failure_reason:'timeout'}}
    const decisions=Object.fromEntries(ids.map(id=>[id,window.decision||'yes']))
    for(const row of snapshot.links)if(ids.includes(row.id))row.decision=decisions[row.id]
    return ok({decisions,usage:{tokens:7}})
  },
  mod_brief_queue:async(p,action,keys)=>{
    if(action==='add')keys.forEach(k=>saved.add(k))
    if(action==='remove')keys.forEach(k=>saved.delete(k))
    if(action==='clear')saved.clear()
    return ok([...saved])
  },
  mod_brief_analyze:async key=>{requests.push(['brief',key]);await simulate();return ok(ready)},
}}
const s=window.appState=useAppStore()
s.settings.ui.detail_delay=0
s.settings.ui.show_dependency_graph=false
s.settings.ui.mod_details_layout=[{id:'relations_info',visible:true}]
s.settings.ai.max_concurrency=2
s.isLoading=false
const profile=window.profiles=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true}
const mods=window.mods=useModStore()
mods.setMods({all_mods:[
  asset('ship','[DHM] Hybrid-Powered Gravships'),
  asset('ship.zh','[DHM] Hybrid-Powered Gravships 自用汉化',{mod_type:'LanguagePack'}),
  asset('ex','家具扩展'),asset('ex.zh','家具扩展简体汉化包',{mod_type:'LanguagePack'}),
  asset('base','核心扩展'),asset('unknown','纹理增强'),asset('a','中世纪护甲'),asset('b','太空旅行')
],active_load_order:['base','ship','ship.zh','ex','unknown','a','b']})
mods.selectMods(['ship'],'ship')
window.jobs=useBriefStore()
window.lang=useLocalizationStore()
useConfirmStore().confirmAction=async(label,message)=>{window.confirmation=message;return !window.cancel}
app.mount('#app')
window.ready=true
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/localization',
  server:{host:'127.0.0.1',port:0,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'localization-test',resolveId(id){if(id==='/__zh.js')return id},load(id){if(id==='/__zh.js')return entry}}]})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1230,height:700}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.log('error',e.message)})
  await page.route('**/__zh',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__zh.js"></script>'}))
  await page.goto('http://127.0.0.1:'+server.httpServer.address().port+'/__zh')
  await page.waitForFunction(()=>window.ready,null,{timeout:20000})
  page.setDefaultTimeout(5500)
  const el=sel=>page.locator(sel)
  const partial=el('[data-language-filter="partial"]'), missing=el('[data-language-filter="missing"]')
  const order=()=>page.evaluate(()=>[...mods.activeIds])
  const before=await order()
  const click=async scope=>{
    await el('[data-brief-scope="'+scope+'"]').click()
    await page.waitForFunction(()=>!jobs.busy)
  }
  await el('[data-localization-status="partial"]').waitFor()
  assert.match(await partial.innerText(),/部分汉化\s*1/)
  assert.match(await missing.innerText(),/未汉化\s*3/)
  assert.equal(await el('#inactive [data-language-filter]').count(),0)
  assert.match(await el('[data-localization-status]').innerText(),/4\/62/)
  await el('[data-language-examples] summary').click()
  assert.match(await el('[data-language-examples]').innerText(),/UpdateNotice_Body/)
  await el('[data-language-search]').fill('UpdateNotice')
  assert.equal(await el('[data-language-examples] li').count(),3)
  assert.equal(await page.evaluate(()=>requests.length),0)
  if(process.env.RIMCROW_ZH_PREVIEW)await page.screenshot({path:process.env.RIMCROW_ZH_PREVIEW})
  await partial.click()
  await page.waitForFunction(()=>document.querySelectorAll('#active [data-list-mod-title]').length===1)
  assert.match(await el('#active [data-list-mod-title]').first().innerText(),/Gravships/)
  await missing.click()
  await page.waitForFunction(()=>document.querySelectorAll('#active [data-list-mod-title]').length===3)
  await missing.click()
  assert.deepEqual(await order(),before)
  await page.evaluate(()=>window.cancel=true)
  await click('all')
  assert.equal(await page.evaluate(()=>requests.length),0)
  await page.evaluate(()=>window.cancel=false)
  await click('all')
  assert.match(await page.evaluate(()=>confirmation),/1 对汉化关联/)
  assert.deepEqual(await page.evaluate(()=>requests),[['pairs',['possible'],false]])
  await missing.click()
  await el('[data-language-available]').click()
  await page.waitForFunction(()=>document.querySelectorAll('#active [data-list-mod-title]').length===1)
  assert.match(await el('#active [data-list-mod-title]').first().innerText(),/家具扩展/)
  await missing.click()
  assert.deepEqual(await order(),before)
  await click('all')
  assert.equal(await page.evaluate(()=>requests.length),1)
  await click('single')
  assert.deepEqual(await page.evaluate(()=>requests.filter(r=>r[0]==='pairs').at(-1)),['pairs',['ship-link'],true])
  await page.evaluate(()=>mods.selectMods(['ship','ship.zh'],'ship.zh'))
  await el('[data-localization-status="pack"]').waitFor()
  assert.match(await el('[data-localization-status]').innerText(),/AI 已确认/)
  await click('selected')
  assert.equal(await page.evaluate(()=>requests.filter(r=>r[0]==='pairs').length),3)
  assert.deepEqual(await page.evaluate(()=>requests.filter(r=>r[0]==='pairs').at(-1)),['pairs',['ship-link'],true])
  assert.deepEqual(await order(),before)
  await page.evaluate(()=>{mods.selectMods(['ex'],'ex');window.fail=true})
  await el('[data-language-link="ex.zh"]').waitFor()
  await click('single')
  assert.match(await el('[data-language-link="ex.zh"]').innerText(),/AI 已确认/)
  await el('[data-brief-resume]').waitFor()
  await page.evaluate(()=>window.fail=false)
  await el('[data-brief-resume]').click()
  await page.waitForFunction(()=>!jobs.busy&&saved.size===0)
  assert.equal(await page.evaluate(()=>window.high),2)
  await page.evaluate(()=>appState.isGameRunning=true)
  assert.equal(await el('[data-language-enable]').isDisabled(),true)
  await page.evaluate(()=>appState.isGameRunning=false)
  await el('[data-language-locate]').click()
  await page.waitForFunction(()=>mods.currentTargetId==='ex.zh'||mods.selectedMods.some(m=>m.package_id==='ex.zh'))
  assert.deepEqual(await order(),before)
  await page.evaluate(()=>mods.selectMods(['ex'],'ex'))
  await el('[data-language-enable]').click()
  await page.waitForFunction(()=>mods.activeIds.includes('ex.zh'))
  await el('[data-localization-status="covered"]').waitFor()
  assert.match(await missing.innerText(),/未汉化\s*2/)
  await page.evaluate(()=>mods.changeModsActive(['ship.zh'],false))
  await page.waitForFunction(()=>lang.coverage.partial.size===0)
  assert.match(await missing.innerText(),/未汉化\s*3/)
  assert.equal(await page.evaluate(()=>window.scanCalls),1)
  await page.evaluate(()=>{window.rejectScan=true;lang.retry()})
  await el('[data-localization-retry]').waitFor()
  await page.evaluate(()=>window.rejectScan=false)
  await el('[data-localization-retry]').click()
  await missing.waitFor()
  assert.match(await missing.innerText(),/未汉化\s*3/)
  assert.deepEqual(errors,[])
  console.log('Passed filters, displayed keys, manual activation, lock, reveal, review scope, concurrency, checkpoint, retry and coverage')
} finally {
  await browser?.close()
  await server.close()
}
