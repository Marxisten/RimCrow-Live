import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp, h, ref } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import Panel from '/src/features/workspace/views/CollectionOrderPreview.vue'
import '/src/features/workspace/views/CollectionCommand.vue'
import '/src/features/mod/GroupList.vue'
import { useModStore } from '/src/features/mod/stores/modStore'
import { useAppStore } from '/src/app/stores/appStore'
import { useProfileStore } from '/src/features/profiles/profileStore'
import { useWorkspaceStore } from '/src/features/workspace/workspaceStore'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const visible=ref(true)
const app=createApp({render:()=>visible.value?h(Panel,{onClose:()=>visible.value=false}):null})
app.use(createPinia()).use(Toast)
await setLocale('zh-CN')
const profile=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true,use_workshop_mods:true}
const mods=window.mods=useModStore()
const state=window.state=useAppStore()
state.isLoading=false
const ws=useWorkspaceStore()
ws.collections.activeDetails={title:'RimWorld 1.7 · 合集预览示例'}
const ids=['ludeon.rimworld','vanilla.expanded','zh.pack','extra.mod','beta','gamma']
const names=['核心','Vanilla Expanded','额外汉化包','自用补丁','Bionic Tools','New Framework']
ws.collections.activeChildren=ids.map((id,i)=>({title:names[i],workshop_id:String(1000000+i)}))
ws.collections.isChildrenLoading=false
const source=ids.map((id,i)=>({name:names[i],package_id:id,store:'local',source:i?'local':'core',path:'Mods/'+id,path_hash:id,coexist_workshop_variant:i===1?{path:'Workshop/'+id,store:'workshop',path_hash:'work'+id}:null}))
mods.setMods({all_mods:source,active_load_order:ids.slice(0,5)})
const report=window.report={profile_id:'default',package_ids:['beta','vanilla.expanded_steam','gamma'],skipped:[{workshop_id:'1000010',reason:'invalid'},{workshop_id:'1000011',reason:'trash'},{workshop_id:'1000012',reason:'missing'}]}
const calls=window.calls=[]
window.pywebview={api:{collection_resolve_load_order:async()=>({status:'success',data:structuredClone(report)})}}
state.downloadWorkshopItems=async ids=>{calls.push(ids);return {success:true}}
app.mount('#app')
window.ready=true
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/collectionplan',
  server:{host:'127.0.0.1',port:55726,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'save-collectionplan',resolveId(id){if(id==='/__collectionplan.js')return id},load(id){if(id==='/__collectionplan.js')return entry}}],
})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1350,height:920},deviceScaleFactor:1.25})
  const errors=[]
  page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)})
  const base='http://127.0.0.1:'+server.httpServer.address().port
  await page.route('**/*',route=>{
    const url=new URL(route.request().url())
    if(url.origin!==base)return route.abort()
    if(url.pathname!=='/__collectionplan')return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__collectionplan.js"></script></body></html>'})
  })
  await page.goto(base+'/__collectionplan')
  await page.waitForFunction(()=>window.ready,null,{timeout:30000})
  page.setDefaultTimeout(6500)
  const mode=m=>page.locator('[data-order-mode="'+m+'"]')
  const tab=m=>page.locator('[data-order-tab="'+m+'"]')
  const apply=page.locator('[data-order-apply]')
  await apply.waitFor()
  assert.equal(await mode('intersection').getAttribute('aria-pressed'),'true')
  assert.match(await tab('moved').innerText(),/2/)
  const initial=await page.evaluate(()=>[...mods.activeIds])
  await mode('merge').click()
  assert.match(await tab('added').innerText(),/1/)
  assert.match(await tab('removed').innerText(),/0/)
  await mode('replace').click()
  assert.match(await tab('removed').innerText(),/2/)
  assert.match(await tab('switched').innerText(),/1/)
  assert.deepEqual(await page.evaluate(()=>[...mods.activeIds]),initial)
  await page.locator('[data-order-download]').click()
  assert.deepEqual(await page.evaluate(()=>calls),[['1000012']])
  await tab('switched').click()
  if(process.env.RIMCROW_COLLECTION_PREVIEW)await page.locator('[role=dialog]').screenshot({path:process.env.RIMCROW_COLLECTION_PREVIEW})
  await page.evaluate(()=>report.skipped.pop())
  await apply.click()
  await page.waitForFunction(()=>document.querySelector('[role=alert]')?.innerText.includes('重新确认'))
  assert.deepEqual(await page.evaluate(()=>[...mods.activeIds]),initial)
  await mode('intersection').click()
  await apply.click()
  await apply.waitFor({state:'detached'})
  assert.deepEqual(await page.evaluate(()=>[...mods.activeIds]),['ludeon.rimworld','beta','zh.pack','extra.mod','vanilla.expanded'])
  await page.evaluate(()=>mods.undoListHistory())
  assert.deepEqual(await page.evaluate(()=>[...mods.activeIds]),initial)
  assert.deepEqual(errors,[])
  console.log('PASS collection preview, three modes, eligible downloads, changed report, source preservation and undo')
} finally {
  await browser?.close()
  await server.close()
}
