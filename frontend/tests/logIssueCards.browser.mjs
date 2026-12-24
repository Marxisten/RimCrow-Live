import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const black = 'none1637.hkjblacktech.core'
const core = 'ludeon.rimworld'
const dlc = 'ludeon.rimworld.royalty'
const hugs = 'unlimitedhugs.hugslib'
const original = ['brrainz.harmony', black, core, dlc, hugs]
const issues = [
  {target_line:10152, level:'ERROR', ref:'', title:'遥控门的父定义未加载', cause:'order',
    reason:'黑科技在核心之前加载，找不到 DoorBase。建议将黑科技移到官方扩展之后。',
    mods:[{package_id:black,name:'黑科技',role:'suspect'},{package_id:core,name:'Core',role:'dependency'}],
    moves:[{package_id:black,after:core}]},
  {target_line:946334, repeat_count:5448, level:'WARNING', ref:'', title:'调试按钮缺少贴图', cause:'other',
    reason:'HugsLib 绘制调试按钮时收到了空贴图。重置后需重新核对实际加载列表。',
    mods:[{package_id:hugs,name:'HugsLib',role:'related'}],moves:[]},
  {target_line:950585, repeat_count:5450, level:'ERROR', ref:'3E71416D', title:'截图快捷键读取失败', cause:'unknown',
    reason:'异常位于游戏按键读取流程，现有堆栈不足以确认由哪个 Mod 引起。',mods:[],moves:[]},
]
const entry = `
import { createApp, h, ref, nextTick } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import Panel from '/src/features/ai/AiAssistantPanel.vue'
import ContextMenu from '/src/shared/components/context-menu/ContextMenu.vue'
import { useContextMenuStore } from '/src/shared/components/context-menu/contextMenuStore'
import { useConfirmStore } from '/src/shared/components/modal/confirmStore'
import { useAiStore } from '/src/features/ai/aiStore'
import { useModStore } from '/src/features/mod/stores/modStore'
import { useAppStore } from '/src/app/stores/appStore'
import { useProfileStore } from '/src/features/profiles/profileStore'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'

const source = ref('game')
const app = createApp({render(){
  const type = source.value
  return h('main', {style:'height:100vh;width:490px'}, [
    h(Panel, {key:type, modelValue:true, assistantId:'assistant.log_'+type, title:'游戏日志分析',
      ownerType:'log_viewer', ownerKey:'test-'+type, sessionMeta:{sourceType:type, filename:type==='game'?'Player.log':'app.log'}}),
    h(ContextMenu),
  ])
}})
app.use(createPinia()).use(Toast)
for (const directive of ['viewer','preview','tooltip','long-press-feedback']) app.directive(directive,{})
await setLocale('zh-CN')
window.saves = []
window.archived = []
const onSave = async (...args)=>{ window.saves.push(args); return {status:'error'} }
window.pywebview = {api:{
  diagnosis_reports:async(profile,action,data)=>{
    archived.push({profile,action,data})
    return {status:'success',data:{id:'log-test'}}
  },
  diagnostics_lab:async(profile,action,request)=>{
    window.excerptRequest={action,request}
    return {status:'success',data:{line:123, lines:[[122,'Initial call'],[123,'Root exception [Ref 3E71416D]'],[124,'at Input.GetKeyDown()']]}}
  },
  get_install_sources_by_package_ids:async()=>({status:'success',data:{}}),
  load_order_save_with_token:onSave, load_order_save:onSave, game_launch:onSave,
}}
const state = window.rimcrow = useAppStore()
state.isLoading = false
state.settings.debug_mode = true
useProfileStore().activeContext = {profile_id:'default',game_version:'1.7',is_healthy:true}
const ai = useAiStore()
const mods = window.mods = useModStore()
window.menu = useContextMenuStore()
window.dialog = useConfirmStore()
const names=['Harmony','黑科技','Core','Royalty','HugsLib']
mods.setMods({all_mods:fixture.original.map((package_id,i)=>({
  package_id, name:names[i], path_hash:package_id, path:'Mods/'+package_id,
  source:['workshop','workshop','core','dlc','workshop'][i], store:i===2||i===3?'local':'workshop',
})),active_load_order:fixture.original})
app.mount('#app')
let counter = 0
window.answer = async (type, rows) => {
  source.value = type
  await nextTick()
  const id=ai.getCurrentSessionIdForOwner('test-'+type)
  const request_id='test-'+(++counter)
  ai.appendMessage(id,{role:'assistant',session_id:id,request_id,content:''})
  const result=ai.applyAssistantSessionResult(id,request_id,{
    analysis:type==='game'?'逐条核对启动前的加载问题。'.repeat(26):'加载顺序和运行时异常需要分别核对。',actions:[],log_issues:rows,
  })
  await nextTick()
  return result.assistantMessage.logIssues?.length || 0
}
window.ready = true
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/log-issues',
  server:{host:'127.0.0.1',port:55724,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'log-cards',resolveId(id){if(id==='/__cards.js')return id},load(id){if(id==='/__cards.js')return entry}}],
})
let browser
try {
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:500,height:1080},deviceScaleFactor:1.5})
  const errors=[]
  page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)})
  const base='http://127.0.0.1:'+server.httpServer.address().port
  await page.addInitScript(data=>{window.fixture=data},{original,issues})
  await page.route('**/*',route=>{
    const url = new URL(route.request().url())
    if (url.origin!==base) return route.abort()
    if (url.pathname!=='/__cards') return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!DOCTYPE html><html><head><meta charset="utf-8"><style>main > div:first-child{width:100% !important}</style></head><body><div id="app"></div><script type="module" src="/__cards.js"></script></body></html>'})
  })
  await page.goto(base+'/__cards')
  await page.waitForFunction(()=>window.ready,null,{timeout:30000})
  page.setDefaultTimeout(4500)
  const cards=page.locator('[data-log-issue]')
  const row=pid=>page.locator('[data-log-mod="'+pid+'"]')
  const order=()=>page.evaluate(()=>[...mods.activeIds])
  const checkDialog=async accept=>{
    await page.waitForFunction(()=>dialog.isVisible)
    return page.evaluate(ok=>{
      const {title,message}=dialog.state
      if (ok) dialog.confirm()
      else dialog.cancel()
      return title+'\n'+message
    },accept)
  }
  assert.equal(await page.evaluate(()=>answer('game',fixture.issues)),3)
  await cards.first().waitFor()
  await page.locator('[data-answer-diagnosis]').click()
  assert.deepEqual(await page.evaluate(()=>rimcrow.uiState.diagnosisPane),{id:'log-test',filename:'Player.log'})
  assert.deepEqual(await page.evaluate(()=>archived.map(a=>a.action)),['assistant'])
  const detail = page.locator('[data-log-analysis-detail]')
  assert.equal(await detail.count(),1)
  assert.equal(await detail.evaluate(el=>el.open),false)
  assert.equal(await detail.locator('div').first().isVisible(),false)
  await detail.locator('summary').click()
  assert.equal(await detail.locator('div').first().isVisible(),true)
  await detail.locator('summary').click()
  assert.deepEqual(await cards.evaluateAll(els=>els.map(n=>[n.dataset.logIssue,n.dataset.level])),
    [['10152','ERROR'],['946334','WARNING'],['950585','ERROR']])
  assert.equal(await page.locator('[data-log-repeats]').count(),2)
  assert.equal(await row(black).locator('.text-red-400').innerText(),'黑科技')
  assert.equal(await row(hugs).locator('.text-yellow-300').innerText(),'HugsLib')
  assert.equal(await cards.first().locator('[data-log-mod]').count(),2)
  assert.match(await cards.nth(2).innerText(),/3E71416D/)
  const unknownCard=cards.nth(2)
  const excerpt=unknownCard.locator('[data-log-excerpt]')
  assert.equal(await unknownCard.locator('button:not([data-log-excerpt])').count(),0)
  assert.equal(await unknownCard.locator('[data-log-mod]').count(),0)
  await excerpt.click()
  await unknownCard.locator('[data-log-original]').waitFor()
  assert.match(await unknownCard.innerText(),/Input.GetKeyDown/)
  assert.deepEqual(await page.evaluate(()=>window.excerptRequest),{action:'context',request:{name:'Player.log',line:950585,ref:'3E71416D'}})
  assert.deepEqual(await order(),original)
  await excerpt.click()
  await page.evaluate(()=>document.fonts.ready)
  if (process.env.RIMCROW_ISSUES_PREVIEW)
    await cards.first().locator('..').screenshot({path:process.env.RIMCROW_ISSUES_PREVIEW})
  assert.deepEqual(await order(),original)

  const sort=page.locator('[data-log-sort]')
  await sort.click()
  assert.match(await checkDialog(false),/黑科技\s+#2\s*→\s*#4/)
  assert.deepEqual(await order(),original)
  await sort.click()
  assert.match(await checkDialog(true),/黑科技/)
  await page.waitForFunction(()=>mods.activeIds[3]===fixture.original[1])
  const sorted = [original[0],core,dlc,black,hugs]
  assert.deepEqual(await order(),sorted)
  assert.ok(await sort.isDisabled())
  console.log('PASS real game reply, grouped rows, unknown, localized order preview and DLC protection')

  await row(core).click({button:'right'})
  await page.waitForFunction(()=>menu.show)
  assert.ok(await page.evaluate(()=>!menu.items.some(item=>item.label==='停用'&&!item.disabled)))
  await page.evaluate(()=>menu.close())
  const disable=async ok=>{
    await row(hugs).click({button:'right'})
    await page.getByRole('button',{name:'停用',exact:true}).click()
    assert.match(await checkDialog(ok),/HugsLib/)
  }
  await disable(false)
  assert.deepEqual(await order(),sorted)
  await disable(true)
  await page.waitForFunction(()=>mods.activeIds.length===4)
  assert.deepEqual(await order(),sorted.slice(0,-1))
  assert.equal(await row(hugs).locator('[data-relation-state]').innerText(),'未启用')
  assert.deepEqual(await page.evaluate(()=>saves),[])
  await page.waitForFunction(()=>archived.some(row=>row.data.kind==='disable'))
  assert.deepEqual(await page.evaluate(()=>archived.filter(a=>a.action==='record').map(a=>a.data.kind)),['order','disable'])
  await page.evaluate(()=>answer('game', [
    ...fixture.issues, ...[201,202,203].map(target_line=>({...fixture.issues[2],target_line})),
  ]))
  const latest = page.locator('[data-log-filter="all"]').last().locator('xpath=../..')
  await latest.locator('[data-log-filter="order"]').click()
  assert.equal(await latest.locator('[data-log-issue]').count(),1)
  await latest.locator('[data-log-filter="all"]').click()
  assert.equal(await latest.locator('[data-log-issue]').count(),5)
  await latest.locator('[data-log-expand]').click()
  assert.equal(await latest.locator('[data-log-issue]').count(),6)
  assert.equal(await page.evaluate(()=>answer('app',fixture.issues)),0)
  assert.equal(await cards.count(),0)
  assert.equal(await page.locator('[data-answer-diagnosis]').count(),0)
  assert.equal(await page.evaluate(()=>archived.filter(a=>a.action==='assistant').length),2)
  assert.ok(await page.getByText('加载顺序和运行时异常需要分别核对。',{exact:true}).count())
  assert.deepEqual(errors,[])
  console.log('PASS shared menu, cancel and confirm one disable, no save or launch, system-log isolation')
} finally {
  await browser?.close()
  await server.close()
}
