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
import RimHeader from '/src/app/shell/RimHeader.vue'
import {useAppStore} from '/src/app/stores/appStore'
import {useProfileStore} from '/src/features/profiles/profileStore'
import {useModStore} from '/src/features/mod/stores/modStore'
import {useBriefStore} from '/src/features/mod/stores/briefStore'
import {useTitleStore} from '/src/features/mod/stores/titleStore'
import {useSearchStore} from '/src/features/mod/stores/searchStore'
import {useConfirmStore} from '/src/shared/components/modal/confirmStore'
import {setLocale} from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const list=(listId,title,modelValue)=>h('div',{id:listId,style:'height:740px;min-width:0'},h(ModList,{title,listId,modelValue,listColor:listId==='active'?'success':'primary'}))
const app=createApp({render(){return h('div',{},[h(RimHeader),h('main',{style:'display:grid;grid-template-columns:390px minmax(0,1fr) minmax(0,1fr);gap:9px'},[
  h('aside',{style:'height:740px'},h(ModDetails)),list('inactive','停用',mods.inactiveViewIds),list('active','启用',mods.activeIds)])])}})
app.use(createPinia()).use(Toast)
for(const directive of ['viewer','preview','tooltip','selectable-list','long-press-feedback']) app.directive(directive,{})
await setLocale('zh-CN')
const ok=data=>({status:'success',data})
let mode=false
window.requests=[]
window.pywebview={api:{
  get_install_sources_by_package_ids:async()=>ok({}),
  mod_title_display:async(_,value)=>ok(mode=value??mode),
  mod_title_translate:async items=>{
    requests.push(['title',items.map(x=>x.name)])
    if(window.rejectTitle)throw new Error('no title')
    return ok(items.map(x=>({...x,title_zh:'新译名'})))
  },
  mod_brief_analyze:async key=>{
    requests.push(['brief',key])
    if(window.rejectBrief)throw new Error('no brief')
    return ok({state:'ready',source_text:'Text',translation:'单独的简介',related:[],conflicts:[]})
  },
}}
const s=useAppStore()
s.settings.ui.detail_delay=0
s.settings.ui.show_dependency_graph=false
s.settings.debug_mode=true
s.settings.ai.max_concurrency=2
s.isLoading=false
const profile=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true}
const mods=window.mods=useModStore()
const asset=(package_id,name,title_zh)=>({package_id,name,title_zh,path_hash:package_id,path:'Mods/'+package_id,store:'workshop'})
mods.setMods({all_mods:[
  asset('a','Optional Icons for Architect Icons','建筑菜单图标扩展 · 可选图标包'),
  asset('b','Loading Progress','加载进度'), asset('c','Already Chinese 中文',''), asset('d','Missing Name',''),asset('e','Other Title',''),
],active_load_order:['a','c','e']})
mods.selectMods(['a'],'a')
window.jobs=useBriefStore()
window.titles=useTitleStore()
window.engine=useSearchStore()
window.confirmations=[]
useConfirmStore().confirmAction=async(_,message)=>{ confirmations.push(message);return !window.cancelRun }
app.mount('#app')
window.ready=true
`
const server=await createServer({root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/title-switch',
  server:{host:'127.0.0.1',port:55719,strictPort:false},optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},plugins:[{
    name:'title-switch',resolveId(id){if(id==='/__titles.js')return id},load(id){if(id==='/__titles.js')return entry}
  }]})
let browser
try{
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1536,height:860}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.log('error',e.message)})
  await page.route('**/__titles',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__titles.js"></script>'}))
  await page.goto('http://127.0.0.1:'+server.httpServer.address().port+'/__titles')
  await page.waitForFunction(()=>window.ready,null,{timeout:20000})
  page.setDefaultTimeout(3800)
  const text=sel=>page.locator(sel).innerText()
  const titles=id=>page.locator('#'+id+' [data-list-mod-title]').allInnerTexts()
  const original='Optional Icons for Architect Icons', zh='建筑菜单图标扩展 · 可选图标包'
  await page.waitForFunction(()=>document.querySelector('[data-title-switch]'))
  await page.locator('#active [data-list-mod-title]').first().waitFor()
  const order=()=>page.evaluate(()=>[[...mods.activeIds],[...mods.inactiveViewIds],mods.isDirty])
  const start=await order()
  assert.equal(await text('[data-mod-original-title]'),original)
  assert.equal(await text('[data-mod-subtitle]'),zh)
  assert.ok((await titles('active')).includes(original))
  assert.ok((await titles('inactive')).includes('Loading Progress'))
  await page.click('[data-title-mode=zh]')
  assert.ok((await titles('active')).includes(zh))
  assert.ok((await titles('inactive')).includes('加载进度'))
  assert.ok((await titles('active')).includes('Already Chinese 中文'))
  assert.equal(await text('[data-mod-original-title]'),original)
  assert.deepEqual(await order(),start)
  assert.deepEqual(await page.evaluate(()=>requests),[])
  for(const width of [1536,1280]){
    await page.setViewportSize({width,height:860})
    assert.ok(await page.evaluate(()=>document.querySelector('header').scrollWidth<=window.innerWidth))
  }
  await page.setViewportSize({width:1536,height:860})
  if(process.env.RIMCROW_TITLE_PREVIEW) await page.screenshot({path:process.env.RIMCROW_TITLE_PREVIEW,clip:{x:0,y:0,width:1536,height:390}})
  await page.click('[data-title-mode=original]')
  assert.deepEqual(await order(),start)
  assert.equal(await text('[data-mod-subtitle]'),zh)
  assert.ok((await titles('inactive')).includes('Loading Progress'))
  console.log('PASS both list modes, fixed headings, no calls, order and dirty state unchanged')
  await page.evaluate(async()=>{window.rejectTitle=true;mods.selectMods(['d'],'d');await jobs.run('single',mods.takeModById('d'))})
  assert.deepEqual(await page.evaluate(()=>requests.map(v=>v[0]).sort()),['brief','title'])
  assert.equal(await text('[data-brief-translation]'),'单独的简介')
  assert.equal(await page.evaluate(()=>jobs.audit.failed),0)
  await page.evaluate(async()=>{window.rejectTitle=false;await jobs.run('single',mods.takeModById('d'))})
  assert.equal(await text('[data-mod-subtitle]'),'新译名')
  assert.equal(await page.evaluate(()=>requests.filter(x=>x[0]==='brief').length),1)
  await page.getByText('查看原文',{exact:true}).click()
  await page.click('[data-title-mode=zh]')
  assert.equal(await text('[data-brief-translation]'),'Text')
  assert.equal(await text('[data-mod-subtitle]'),'新译名')
  assert.ok((await titles('inactive')).includes('新译名'))
  await page.evaluate(async()=>{window.rejectBrief=true;await jobs.run('single',mods.takeModById('e'))})
  assert.deepEqual(await page.evaluate(()=>[mods.takeModById('e').title_zh,mods.takeModById('e').ai_brief.state]),['新译名','partial'])
  assert.deepEqual(await order(),start)
  assert.deepEqual(await page.evaluate(()=>['加载进度','Loading Progress'].map(value=>
    engine.engine.search([{type:'text',value}]).map(m=>m.package_id))),[['b'],['b']])
  await page.evaluate(async()=>{
    window.rejectBrief=false
    window.requests=[]
    for(const pid of ['a','b']) {
      const item=mods.takeModById(pid)
      item.title_zh=''
      item.ai_brief={state:'ready',translation:'已审计'}
    }
    mods.takeModById('c').ai_brief={state:'ready'}
    await jobs.run('all')
  })
  assert.deepEqual(await page.evaluate(()=>requests.filter(r=>r[0]==='brief')), [['brief','e']])
  assert.deepEqual(await page.evaluate(()=>requests.find(r=>r[0]==='title')[1].sort()),['Loading Progress',original])
  assert.deepEqual(await page.evaluate(()=>[mods.takeModById('a').ai_brief.translation,jobs.audit.failed]),['已审计',0])
  await page.evaluate(async()=>{
    window.requests=[]
    for(const pid of ['d','e']) mods.takeModById(pid).title_zh=''
    mods.selectMods(['b','d'],'b')
    await jobs.run('selected')
  })
  assert.deepEqual(await page.evaluate(()=>requests),[['title',['Missing Name']]])
  assert.equal(await page.evaluate(()=>mods.takeModById('e').title_zh),'')
  console.log('PASS bilingual search, full and selected title-only work, unchanged audit and unselected rows')
  await page.evaluate(async()=>{
    const mod=mods.allModsMap.get('e')
    mod.coexist_workshop_variant={...mod,name:'Steam Edition',title_zh:'',path_hash:'steamcopy',path:'Steam/E'}
    mods.selectMods(['e_steam'],'e_steam')
    if (mods.lastSelectedMod.path_hash !== 'steamcopy') throw Error('unexpected workshop variant')
    await titles.translate(mods.lastSelectedMod)
  })
  assert.equal(await page.evaluate(()=>mods.lastSelectedMod.title_zh),'新译名')
  assert.equal(await page.evaluate(()=>mods.allModsMap.get('e').title_zh),'')
  await page.evaluate(async()=>{
    window.requests=[]
    window.rejectTitle=true
    const rows=Array.from({length:33},(_,idx)=>({path_hash:String(idx),name:'Batch '+idx}))
    const run=titles.begin(rows)
    await run.process(run.batches[0].titles)
    window.rejectTitle=false
    await run.process(run.batches[1].titles)
    run.finish()
  })
  assert.deepEqual(await page.evaluate(()=>requests.map(r=>r[1].length)),[32,1])
  console.log('PASS separate Steam selection and next title batch after transient error')
  assert.deepEqual(errors,[])
  console.log('PASS isolated batch, retry-only, and independent title and description switches')

  await page.evaluate(() => {
    window.rejectTitle = true
    window.rejectBrief = true
    window.cancelRun = true
    window.requests = []
    window.confirmations = []
    delete mods.allModsMap.get('e').coexist_workshop_variant
    for (const m of mods.allModsMap.values()) {
      m.title_zh = '其余标题'
      m.ai_brief = {state:'ready', translation:'已翻译', steps:{translation:true,conflicts:true,related:true}}
    }
    const a = mods.allModsMap.get('a')
    a.title_zh = ''
    a.previous_title_zh = '建筑菜单图标扩展'
    a.ai_brief = {state:'updated', previous_translation:'在建筑菜单中添加可选图标。', source:'steam',
      source_text:'Latest English description.', steps:{translation:false,conflicts:false,related:false}}
    mods.allModsMap.get('b').ai_brief.updated = true
    mods.selectMods(['a'], 'a')
    titles.setChinese(true)
    jobs.audit = null
  })
  await page.locator('[data-title-previous]').waitFor()
  assert.equal(await text('[data-mod-original-title]'), original)
  assert.equal(await text('[data-mod-subtitle]'), '建筑菜单图标扩展')
  assert.ok((await titles('active')).includes('建筑菜单图标扩展'))
  assert.equal(await text('#active [data-brief-updated]'),'旧译')
  assert.equal(await text('[data-brief-translation]'),'在建筑菜单中添加可选图标。')
  assert.match(await text('[data-brief-previous]'),/待更新/)
  if(process.env.RIMCROW_PREVIOUS_PREVIEW) await page.screenshot({path:process.env.RIMCROW_PREVIOUS_PREVIEW})
  await page.getByText('查看原文',{exact:true}).click()
  assert.equal(await text('[data-brief-translation]'),'Latest English description.')
  await page.getByText('查看旧译',{exact:true}).click()
  await page.click('[data-brief-scope=all]')
  await page.waitForFunction(()=>confirmations.length>0&&!jobs.busy)
  assert.match(await page.evaluate(()=>confirmations.at(-1)),/1 个标题、1 份简介待更新.*1 份简介原文未变/)
  assert.deepEqual(await page.evaluate(()=>requests),[])
  await page.evaluate(async()=>{ window.cancelRun=false;await jobs.run('all') })
  assert.equal(await text('[data-mod-subtitle]'),'建筑菜单图标扩展')
  assert.equal(await text('[data-brief-translation]'),'在建筑菜单中添加可选图标。')
  assert.match(await text('[data-previous-summary]'),/标题 1 → 1.*简介 1 → 1/)
  await page.evaluate(async()=>{ window.rejectBrief=false;await jobs.run('all') })
  assert.equal(await text('[data-mod-subtitle]'),'建筑菜单图标扩展')
  assert.equal(await text('[data-brief-translation]'),'单独的简介')
  assert.match(await text('[data-previous-summary]'),/标题 1 → 1.*简介 1 → 0/)
  assert.equal(await page.locator('[data-brief-previous]').count(),0)
  await page.evaluate(async()=>{ window.rejectTitle=false;window.requests=[];await jobs.run('all') })
  assert.deepEqual(await page.evaluate(()=>requests),[['title',[original]]])
  assert.equal(await text('[data-mod-subtitle]'),'新译名')
  assert.match(await text('[data-previous-summary]'),/标题 1 → 0.*简介 0 → 0/)
  assert.equal(await page.locator('[data-title-previous], [data-brief-updated]').count(),0)
  assert.deepEqual(await order(),start)
  assert.deepEqual(errors,[])
  console.log('PASS updated original, previous translation, cancellation, failed retry and independent refresh counts')
}finally{
  await browser?.close()
  await server.close()
}
