import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const original=['brrainz.harmony','ludeon.rimworld','aelanna.arimreborn.core','aelanna.arimreborn.classesandjobs','second.mod']
const issue={target_line:844,level:'ERROR',ref:'',title:'ClassesAndJobs · 程序集加载失败，12 个类型无法解析',
  confidence:'suspected',cause:'other',basis:'assembly',repeat_count:1,trial:[original[3]],child_repeats:116,child_count:116,
  mods:[{package_id:original[3],role:'suspect'},{package_id:original[2],role:'dependency'}],
  reason:'缺失类型来自两个程序集。建议先检查主体及前置，再单独试跑。',assembly:{consumer:'ClassesAndJobs',dependencies:['0EccentricProjectiles','ARimReborn'],examples:['ARimReborn.PotionEffect','EccentricProjectiles.VerbCastInfo']},
  evidence:'ReflectionTypeLoadException getting types in assembly ClassesAndJobs',children:[
  {target_line:14218,evidence:'Could not find a type named ARimReborn.AethericJumper',level:'ERROR',repeat_count:1},
  {target_line:15402,evidence:'Exception loading def from file AbilityDefs_WhiteMage.xml',level:'ERROR',repeat_count:3}]}
const report={id:'local',source:'local',filename:'Player.log',base:original,created:1797840000,actions:[],checks:[],totals:{groups:120,omitted:1,repeats:5590,omitted_repeats:1},issues:[issue,
  {target_line:950585,level:'ERROR',title:'截图快捷键读取异常',ref:'3E71416D',confidence:'unknown',cause:'unknown',basis:'unknown',
   reason:'不能确认来源。',evidence:'NullReferenceException',repeat_count:5450,mods:[],children:[]},
  {target_line:947234,level:'WARNING',title:'绘制调试按钮时缺少贴图',confidence:'related',ref:'',basis:'trace',cause:'unknown',mods:[{package_id:'second.mod',role:'related'},{name:'缺失模组',unresolved:true,package_id:''}],repeat_count:4,children:[]},
]}
const entry=`
import { createApp, h, ref, nextTick } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import Diagnosis from '/src/features/diagnosis/DiagnosisPage.vue'
import ContextMenu from '/src/shared/components/context-menu/ContextMenu.vue'
import { useContextMenuStore } from '/src/shared/components/context-menu/contextMenuStore'
import { useConfirmStore } from '/src/shared/components/modal/confirmStore'
import { useModStore } from '/src/features/mod/stores/modStore'
import { useAppStore } from '/src/app/stores/appStore'
import { useProfileStore } from '/src/features/profiles/profileStore'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const app=createApp({render(){return h('main',[state.uiState.diagnosisPane?h(Diagnosis):null,h(ContextMenu)])}})
app.use(createPinia()).use(Toast)
for (const directive of ['viewer','preview','tooltip','long-press-feedback']) app.directive(directive,{})
await setLocale('zh-CN')
window.saves = []
const onSave = async (...args)=>{ window.saves.push(args); return {status:'error'} }
window.pywebview = {api:{
  diagnosis_reports:async(p,a,d)=>{
    calls.push({p,a,d})
    const r = window.fixture.report
    let result=r
    if(a==='index')result={history:[r],logs:[{name:'Player.log',mtime:'2026-12-21 23:30:24'}]}
    if(a==='import')result={...r,source:'agent',id:'agent'}
    if(a==='save')result={saved:true}
    if(a==='trial')result={...d,report_id:d.id,token:'trial'}
    if(a==='track')result={...r,tracking:true}
    if(a==='context')result={line:d.line,lines:[[844,'mock-evidence-from-original']]}
    if(a==='record')result={...r,actions:[{kind:d.kind,ids:d.ids,date:r.created}]}
    return {status:'success',data:result}
  },
  diagnostics_lab:async()=>({status:'success',data:{draft:null}}),
  get_install_sources_by_package_ids:async()=>({status:'success',data:{}}),
  load_order_save_with_token:onSave, load_order_save:onSave, game_launch:onSave,
}}
const state = window.state = useAppStore()
state.isLoading = false
state.settings.debug_mode = true
useProfileStore().activeContext = {profile_id:'default',game_version:'1.7',is_healthy:true}
window.calls=[]
state.uiState.diagnosisPane={filename:'Player.log'}
const mods = window.mods = useModStore()
window.menu = useContextMenuStore()
window.dialog = useConfirmStore()
const names=['Harmony','Core','A Rim Reborn - Core','A Rim Reborn - Classes and Jobs','HugsLib']
mods.setMods({all_mods:fixture.original.map((package_id,i)=>({
  package_id, name:names[i], path_hash:package_id, path:'Mods/'+package_id,
  source:i===1?'core':'workshop', store:i===1?'local':'workshop',
})),active_load_order:fixture.original})
app.mount('#app')
window.ready = true
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/diagnosis',
  server:{host:'127.0.0.1',port:55729,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'log-cards',resolveId(id){if(id==='/__cards.js')return id},load(id){if(id==='/__cards.js')return entry}}],
})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1470,height:940},deviceScaleFactor:1})
  const errors=[]
  page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)})
  const base='http://127.0.0.1:'+server.httpServer.address().port
  await page.addInitScript(data=>{window.fixture=data},{original,report})
  await page.route('**/*',route=>{
    const url = new URL(route.request().url())
    if (url.origin!==base) return route.abort()
    if (url.pathname!=='/__cards') return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!DOCTYPE html><html><head><meta charset="utf-8"><style>body{background:#0e1422}</style></head><body><div id="app"></div><script type="module" src="/__cards.js"></script></body></html>'})
  })
  await page.goto(base+'/__cards')
  await page.waitForFunction(()=>window.ready,null,{timeout:30000})
  page.setDefaultTimeout(4500)
  const loc=attr=>page.locator('[data-diag-'+attr+']')
  await loc('local').click()
  await loc('issue').first().waitFor()
  assert.equal(await loc('issue').count(),3)
  assert.equal(await page.locator('[data-log-mod]').count(),2)
  const screenshot=async name=>{
    if(process.env.RIMCROW_LIVE28_PREVIEW)await page.screenshot({path:process.env.RIMCROW_LIVE28_PREVIEW+'-diagnosis-'+name+'.png'})
  }
  await page.waitForTimeout(400)
  await screenshot('page')
  await page.locator('[data-log-excerpt]').first().click()
  await page.getByText('mock-evidence-from-original',{exact:false}).waitFor()
  await loc('search').fill('15402')
  assert.equal(await loc('issue').count(),1)
  await loc('search').fill('3E71416D')
  assert.equal(await loc('issue').count(),1)
  assert.equal(await page.locator('[data-log-mod]').count(),0)
  await loc('search').fill('')
  await loc('issue').last().click()
  assert.equal(await page.locator('[data-log-locate]').count(),1)
  await loc('issue').first().click()
  await loc('tab-trial').click()
  await screenshot('trial')
  const picks=loc('candidate')
  assert.equal(await picks.count(),1)
  assert.ok(await picks.first().isChecked())
  await picks.first().uncheck()
  assert.ok(await loc('trial').isDisabled())
  await picks.first().check()
  await loc('trial').click()
  await loc('review').waitFor()
  const payload=await page.evaluate(()=>calls.find(c=>c.a==='trial').d)
  assert.deepEqual(payload.ids,original.filter(p=>p!==original[3]))
  assert.deepEqual(await page.evaluate(()=>[...mods.activeIds]),original)
  assert.deepEqual(await page.evaluate(()=>saves),[])
  await loc('tab-results').click()
  await loc('track').click()
  await page.waitForFunction(()=>calls.some(c=>c.a==='track'))
  await page.evaluate(()=>{
    fixture.report.checks=[{run:'trial',trial:true,removed:[fixture.original[3]],added:[],counts:{new:2,persistent:3,gone:5},date:fixture.report.created+480,
      verdict:'unknown',outcomes:{'844':{status:'gone',old:1,new:0}},new_items:[{level:'ERROR',line:168,message:'new failure'}]}]
  })
  await loc('refresh').click()
  await loc('tab-results').click()
  await page.getByText('new failure',{exact:false}).first().waitFor()
  await screenshot('results')
  await loc('file').setInputFiles({name:'report.json',mimeType:'application/json',buffer:Buffer.from('{"test":true}')})
  await page.waitForFunction(()=>calls.some(c=>c.a==='import'))
  await loc('export').click()
  await page.waitForFunction(()=>calls.some(c=>c.a==='save'))
  await page.setViewportSize({width:1040,height:730})
  await loc('tab-evidence').click()
  await page.waitForTimeout(100)
  await screenshot('small')
  assert.ok(await page.locator('[data-diag-root]').evaluate(el=>el.scrollWidth<=el.clientWidth+1))
  const row=page.locator('[data-log-mod]').first()
  await row.click({button:'right'})
  await page.getByText('停用',{exact:true}).last().click()
  await page.waitForFunction(()=>dialog.isVisible)
  await page.evaluate(()=>dialog.confirm())
  await page.waitForFunction(()=>calls.some(c=>c.a==='record'&&c.d.kind==='disable'))
  assert.equal(await page.evaluate(()=>mods.activeIds.length),4)
  assert.deepEqual(await page.evaluate(()=>saves),[])
  assert.deepEqual(errors,[])
  console.log('Diagnosis report, local evidence, review, guarded trial, follow-up, agent and disable passed')
}finally{await browser?.close();await server.close()}
