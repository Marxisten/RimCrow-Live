import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp, h, nextTick } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import { useAppStore } from '/src/app/stores/appStore'
import { useProfileStore } from '/src/features/profiles/profileStore'
import { useModStore } from '/src/features/mod/stores/modStore'
import { useModResidueStore } from '/src/features/mod-residue/modResidueStore'
import { useTextureStore } from '/src/features/texture-opt/textureStore'
import { registerBuiltinCommands } from '/src/app/commands/builtinCommands'
import Keys from '/src/features/settings/panel/SettingsKeybindingsTab.vue'
import Finder from '/src/app/shell/CommandFinder.vue'
import Lab from '/src/features/load-order/TrialLab.vue'
import Residue from '/src/features/mod-residue/ModResidueCleanupModal.vue'
import Texture from '/src/features/texture-opt/TextureOptModal.vue'
import { useConfirmStore } from '/src/shared/components/modal/confirmStore'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const app=createApp({render:()=>h('main', [
  ui.showFinder && h(Finder), ui.trialPane && h(Lab),
  ui.showSettingsPanel && ui.settingsTab==='keybindings' && h(Keys,{formData:state.settings}),
  ui.showModResidueCleanup && h(Residue), ui.showTextureOptModal && h(Texture)
])})
app.use(createPinia()).use(Toast)
for (const directive of ['viewer','preview','tooltip','long-press-feedback']) app.directive(directive,{})
await setLocale('zh-CN')
registerBuiltinCommands()
const state = window.state = useAppStore(), ui=window.ui=state.uiState
state.isLoading=false
state.saveSetting=async()=>true
const profiles=useProfileStore()
profiles.currentProfileId='default'
profiles.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true,use_workshop_mods:true}
const mods=window.mods=useModStore()
const ids=['ludeon.rimworld','v1024.ebframework','akarthus.thecosmicodyssey.bionic','taranchuk.performanceoptimizer']
const names=['Core','Elite Bionics Framework','The Cosmic Odyssey - Bionic Enhancement','Performance Optimizer']
const all_mods=ids.map((package_id,i)=>({name:names[i],package_id,path:'Mods/'+package_id,path_hash:package_id,
   store:'local',source:i?'local':'core',supported_versions:['1.7'],
   dependencies_mods:i===2?[{package_id:ids[1],display_name:names[1]}]:[],
   rules:{dependencies:i===2?[{target_id:ids[1]}]:[]}}))
const ok=data=>({status:'success',data})
const calls=window.calls={writes:[],drafts:[],analysis:[]}
let draft=null
const logs=[{name:'Run-2.log',original:'Player.log',mtime:'12:20'},{name:'Run-1.log',original:'Player.log',mtime:'11:10'}]
window.pywebview={api:{
  get_install_sources_by_package_ids:async()=>ok({}),
  diagnostics_lab:async(profile,action,data)=>{
    if(action==='draft'){draft={...data,token:'example'};calls.drafts.push(data.ids)}
    if(action==='delta')return ok({before:ids,after:ids.slice(0,3),updated:[],counts:{new:1},current:{ERROR:5},previous:{ERROR:0},total:1,
      types:{NullReferenceException:[0,5]},rows:[{key:'a',level:'ERROR',kind:'NullReferenceException',phase:'Update',old:0,new:5,
        status:'new',message:'Missing texture',line:123,ref:'3E71416D',frame:'at RimWorld.Example.Draw()'}]})
    return ok({runs:[],logs,draft})
  },
  texture_get_env_status:async()=>ok({available:true}),texture_get_result_history:async()=>ok([]),
  texture_get_exclusions:async()=>ok({}),
  texture_analyze_mods:async(ids,data)=>{calls.analysis.push(data);return ok({task_id:'test'})},
  texture_start_task:async()=>calls.writes.push('texture'),
  game_launch:async()=>calls.writes.push('launch'), game_trial_launch:async()=>calls.writes.push('trial'),
  mod_residue_archive:async()=>calls.writes.push('archive'),
  load_order_save_with_token:async()=>calls.writes.push('save'),
}}
mods.setMods({all_mods,active_load_order:ids})
mods.selectMods([ids[3]],ids[3])
window.dialog=useConfirmStore()
window.tex=useTextureStore()
window.openResidue=()=>{
  const categories=['residue','unknown','reusable'],labels=['旧版贴图','未知设置','跨环境配置']
  const groups = categories.map((category,i)=>({key:category,mod_name:labels[i],item_count:1,items:[{
      id:category,type:i?'settings_file':'directory',type_label:i?'模组设置文件':'残留文件夹',
      path:'D:/example/'+i,name:i?'Mod_example.xml':'Example',total_size:440,category,protected:i===2,referenced_by:i===2?['稳定环境']:[]
  }]}))
  useModResidueStore().setOverview({summary:{residue:1,reusable:1,unknown:1,item_count:3},groups,whitelist:[]})
  ui.showModResidueCleanup=true
}
app.mount('#app')
await nextTick()
window.ready=true
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/workflow',
  server:{host:'127.0.0.1',port:55728,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'workflow',resolveId(id){if(id==='/__workflow.js')return id},load(id){if(id==='/__workflow.js')return entry}}],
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
    if(url.pathname!=='/__workflow')return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__workflow.js"></script></body></html>'})
  })
  await page.goto(base+'/__workflow')
  await page.waitForFunction(()=>window.ready,null,{timeout:30000})
  page.setDefaultTimeout(5500)

  const capture=async name=>{
    if(!process.env.RIMCROW_LIVE28_PREVIEW)return
    await page.waitForTimeout(340)
    await page.screenshot({path:process.env.RIMCROW_LIVE28_PREVIEW+'-'+name+'.png'})
  }
  const search=async term=>{
    await page.evaluate(()=>{ui.showSettingsPanel=false;ui.showFinder=true})
    const field=page.getByRole('searchbox')
    await field.fill(term)
    return field
  }
  const field=await search('代理')
  const network=page.locator('[data-destination="page.network"]')
  await network.waitFor()
  await network.locator('..').getByRole('button',{name:'固定或取消固定'}).click()
  await capture('finder')
  await field.press('Enter')
  assert.equal(await page.evaluate(()=>ui.settingsTab),'network')
  await search('')
  assert.equal(await page.locator('[data-destination]').first().getAttribute('data-destination'),'page.network')
  await field.fill('deleteSelectedFiles')
  await field.press('Enter')
  await page.locator('[data-jump-command="mods.deleteSelectedFiles"].ring-1').waitFor()
  assert.deepEqual(await page.evaluate(()=>calls.writes),[])
  console.log('PASS settings, pin persistence and navigation-only destructive command')
  await search('试运行')
  await page.locator('[data-destination="tool.trialPane"]').click()
  const save=page.locator('[data-save-test]')
  await save.waitFor()
  const launch=page.locator('[data-launch-test]')
  assert.equal(await launch.isDisabled(),true)
  const original=await page.evaluate(()=>[...mods.activeIds])
  await page.locator('label').filter({hasText:'Elite Bionics Framework'}).locator('input').check()
  await capture('trial')
  await save.click()
  await page.waitForFunction(()=>window.calls.drafts.length===1)
  assert.deepEqual(await page.evaluate(()=>calls.drafts[0]),original.slice(0,3))
  assert.deepEqual(await page.evaluate(()=>[...mods.activeIds]),original)
  assert.equal(await launch.isEnabled(),true)
  await page.getByRole('button',{name:'比较两次启动'}).first().click()
  await page.getByRole('button',{name:'比较两次启动'}).last().click()
  await page.getByText('Missing texture',{exact:true}).waitFor()
  await capture('delta')
  console.log('PASS draft respects required framework and never writes stable list or launches, log delta visible')
  await page.evaluate(()=>{ui.trialPane='';openResidue()})
  await page.getByRole('button',{name:'选择失效项'}).click()
  await page.getByText('备份并清理 1').waitFor()
  await capture('residue')
  await page.getByRole('button',{name:/归属不明/}).click()
  await page.getByText('备份并清理 0').waitFor()
  assert.equal(await page.getByRole('button',{name:'选择失效项'}).isDisabled(),true)
  console.log('PASS reusable and unknown settings excluded from bulk archive')
  await page.evaluate(()=>{ui.showModResidueCleanup=false;ui.showTextureOptModal=true})
  await page.locator('[data-preset=quality]').click()
  await page.waitForFunction(()=>calls.analysis.length===1)
  const opts=await page.evaluate(()=>calls.analysis[0])
  assert.equal(opts.process_mode,'all_overwrite')
  assert.equal(opts.scale_factor,1)
  await page.evaluate(()=>tex.handleProgressEvent({id:'test',type:'texture-opt-analyze',status:'success',progress:100,
    metrics:{summary:{additional_disk_est:12000,generate_required_count:2}}}))
  await page.getByText(/待处理 2 张/).waitFor()
  await page.locator('[data-tour=texture-opt-generate]').click()
  await page.waitForFunction(()=>window.dialog.isVisible)
  await page.evaluate(()=>window.dialog.cancel())
  assert.deepEqual(await page.evaluate(()=>calls.writes),[])
  assert.deepEqual(errors,[])
  console.log('PASS preset analysis and overwrite cancellation without file operations')
} finally {
  await browser?.close()
  await server.close()
}
