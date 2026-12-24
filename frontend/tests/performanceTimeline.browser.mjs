import assert from 'node:assert/strict'
import {createRequire} from 'node:module'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import {readFileSync} from 'node:fs'
import {createServer} from 'vite'
const {chromium}=createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry=`
import {createApp,h,ref} from 'vue'
import {createPinia} from 'pinia'
import Toast from 'vue-toastification'
import Scroller from 'vue-virtual-scroller'
import 'vue-virtual-scroller/dist/vue-virtual-scroller.css'
import Panel from '/src/features/app-log/UnifiedLogPanel.vue'
import {useAppStore} from '/src/app/stores/appStore'
import {useProfileStore} from '/src/features/profiles/profileStore'
import {useLogStore} from '/src/features/app-log/logStore'
import {useModStore} from '/src/features/mod/stores/modStore'
import {useTitleStore} from '/src/features/mod/stores/titleStore'
import {setLocale} from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const type=window.mode=ref('game')
const app=createApp({render:()=>h(Panel,{sourceType:type.value})})
app.use(createPinia()).use(Toast).use(Scroller)
for(const key of ['selectable-list','tooltip','long-press-feedback'])app.directive(key,{})
await setLocale('zh-CN')
const profile=window.profile=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true}
const store=useAppStore()
const logs=useLogStore()
const inventory=useModStore()
inventory.inventoryProfileId='default'
inventory.allModsMap.set('prf.materials',{name:'Project RimFactory - Materials',title_zh:'边缘工厂计划 · 材料',package_id:'prf.materials'})
const titles=useTitleStore()
titles.chinese=true
logs.setSelectedFile('game','RimCrow_Realtime.log')
const ok=data=>({status:'success',data})
const at=Date.UTC(2026,11,23,23,32,25)
const view={session:'run1',first:at-5000,last:at+8000,start:at-5000,end:at+8000,latestGame:at-5000,
  series:{click:[[at-4000,16,-1,'thing:WoodLog'],[at,357,-2,'thing:PRF_Iron:PRF.Materials'],[at+7000,71,-3,'tab:Architect']],
  frame:[[at-1200,77,-4,''],[at,357,-5,'']],vram:[[at+100,700,44]],warnings:[[at,1,44]]},sampled:true}
const fixture=window.fixture
window.changes=[]
window.historyCalls=[]
let on=false
window.pywebview={api:{
 get_log_files:async source=>ok(source==='app'?[{name:'app.log',size:500}]:[{name:'RimCrow_Realtime.log',size:0},
    {name:'Player.log',size:9000},{name:'History_x_Player.log',original:'Player.log',size:4000,mtime:'01:25',archived:true}]),
 read_log_page:async(src,name,page)=>fixture?.raw && page===fixture.raw.page?ok(fixture.raw):ok({blocks:name==='Player.log'?[{id:'event-44',message:'GPU test row 44',
    timestamp:'2026-12-23 23:32:25.000',level:'WARNING',raw_lines:[44]}]:[],has_more:false}),
 mod_conflict_log_page:async(name,n)=>{window.located=[name,n];return ok(fixture?.raw?.page||2)},
 performance_sampling:async(profile,next)=>{if(typeof next==='boolean'){changes.push(next);on=next};return ok({enabled:on,available:true})},
 performance_timeline:async(profile,name,start,end)=>{
    historyCalls.push([profile,name,start,end])
    if(name.startsWith('History'))return ok({...view,session:'prev',series:{errors:[[at,5,45]]},sampled:false})
    return ok(fixture?.view||view)
 },
 performance_context:async(profile,name,session,line,seconds)=>{
    window.lastContext=[profile,name,session,line,seconds]
    if(window.hold && line===-1) await new Promise(r=>window.resume=r)
    if(window.fail)return {status:'error'}
    if(fixture)return ok(fixture.contexts[line])
    return ok({at,rows:[{line:44,at,level:'WARNING',kind:'uiTexture',message:'Panel evidence '+line,details:'at Demo.Show()'}]})
 }
}}
app.mount('#app')
window.ready=true
`
const server=await createServer({root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/performance',
  server:{host:'127.0.0.1',port:55547,strictPort:false,hmr:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify','markdown-it','highlight.js','vue-virtual-scroller']},
  plugins:[{name:'perf',resolveId(id){if(id==='/__perf.js')return id},load(id){if(id==='/__perf.js')return entry}}]})
let browser
try {
  await server.listen()
  const origin='http://127.0.0.1:'+server.httpServer.address().port
  browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH||undefined,args:['--disable-background-networking']})
  const page=await browser.newPage({viewport:{width:1250,height:790}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
  await page.route('**/*',route=>{
    const u=new URL(route.request().url())
    if(u.origin!==origin)return route.abort()
    if(u.pathname!=='/__perf')return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!DOCTYPE html><meta charset="utf-8"><style>body,#app{height:100vh;background:#101727;margin:0}</style><div id="app"></div><script type="module" src="/__perf.js"></script>'})
  })
  const live=process.env.RIMCROW_TIMING_FIXTURE
  if(live)await page.addInitScript(fixture=>window.fixture=fixture,JSON.parse(readFileSync(live,'utf8')))
  const shot=async key=>{if(process.env.RIMCROW_TIMING_PREVIEW)await page.screenshot({path:join(process.env.RIMCROW_TIMING_PREVIEW,'perf-'+key+'.png')})}
  const el=key=>page.locator('[data-perf-'+key+']')
  const metric=key=>page.locator('[data-perf-metric="'+key+'"]')
  await page.goto(origin+'/__perf')
  await page.waitForFunction(()=>window.ready,null,{timeout:30000})
  page.setDefaultTimeout(5000)
  await el('toggle').click()
  await el('chart').waitFor()
  await el('rows').waitFor()
  assert.equal(await page.evaluate(()=>historyCalls[0][1]),'Player.log')
  assert.equal((await page.evaluate(()=>changes)).length,0)
  if(live){
    await metric('vram').click()
    await page.waitForFunction(()=>window.lastContext?.[3]===108043)
    await el('rows').getByText(/Camera|Render|渲染|角色/).first().waitFor()
    await shot('live')
    await el('prev').click()
    await page.waitForFunction(()=>window.lastContext?.[3]===103809)
    await el('rows').getByText(/ImGui|界面/).first().waitFor()
    await shot('texture')
    if(await page.evaluate(()=>!!fixture.raw)){
      const id=await page.evaluate(()=>fixture.raw.blocks.find(b=>b.raw_lines.includes(103809)).id)
      await el('rows').locator('[data-line="103809"] [data-perf-raw]').click()
      const target=page.locator('[data-id="'+id+'"]')
      await target.waitFor()
      await page.waitForFunction(id=>{
        const el=document.querySelector('[data-id="'+id+'"]')
        if(!el)return false
        const box=el.getBoundingClientRect()
        return box.top>innerHeight*0.3 && box.bottom<innerHeight*0.7
      },id)
      await page.waitForTimeout(300)
      const box=await target.boundingBox()
      assert.ok(box && box.y>225 && box.y<550,'focused row stays centered after virtual rows resize')
      await shot('raw')
      assert.deepEqual(await page.evaluate(()=>located),['Player.log',103809])
      await el('toggle').click()
      await el('rows').waitFor()
      assert.equal(await page.evaluate(()=>lastContext[3]),103809)
    }
  } else {
    assert.equal(await page.evaluate(()=>lastContext[3]),-2)
    assert.match(await el('current').innerText(),/357/)
    assert.match(await el('current').innerText(),/PRF_Iron.*边缘工厂计划 · 材料.*PRF\.Materials/)
    await shot('synthetic')
    await el('sampling').click()
    assert.deepEqual(await page.evaluate(()=>changes),[true])
    await el('sampling').click()
    assert.deepEqual(await page.evaluate(()=>changes),[true,false])
    await page.evaluate(()=>window.hold=true)
    await el('prev').click()
    await page.waitForFunction(()=>window.resume)
    await el('peak').click()
    await page.evaluate(()=>window.resume())
    await el('rows').getByText(/Panel evidence -2/).first().waitFor()
    const svg=await el('chart').boundingBox()
    await page.mouse.click(svg.x+svg.width-65,svg.y+112)
    await page.waitForFunction(()=>window.lastContext[3]===-3)
    await el('chart').press('ArrowLeft')
    await page.waitForFunction(()=>window.lastContext[3]===-2)
    await el('radius').selectOption('15')
    await page.waitForFunction(()=>window.lastContext[4]===15)
    await el('zoom').click()
    await page.waitForFunction(()=>window.historyCalls.some(call=>call[3]-call[2]===60000))
    await metric('vram').click()
    await page.waitForFunction(()=>window.lastContext[3]===44)
    await el('raw').first().click()
    await page.waitForFunction(()=>window.located?.[1]===44)
    await page.locator('[data-id="event-44"]').waitFor()
    await el('toggle').click()
    await el('chart').waitFor()
    await el('rows').waitFor()
    assert.equal(await page.evaluate(()=>lastContext[3]),44)
    assert.equal(await el('radius').inputValue(),'15')
    assert.equal(await el('zoom').getAttribute('aria-pressed'),'true')
    await page.getByRole('button',{name:'全程',exact:true}).click()
    await el('rows').waitFor()
    assert.equal(await metric('vram').getAttribute('aria-pressed'),'true')
    await page.locator('.group\\/file > button').hover()
    await page.locator('[data-log-history]').first().click()
    await page.waitForFunction(()=>window.lastContext?.[2]==='prev')
    assert.equal(await metric('click').count(),0)
    await page.evaluate(()=>window.fail=true)
    await el('peak').click()
    await el('error').waitFor()
    assert.equal(await el('rows').count(),0)
    await page.evaluate(()=>window.fail=false)
    await el('refresh').click()
    await el('rows').waitFor()
  }
  await page.setViewportSize({width:590,height:674})
  await page.waitForTimeout(200)
  await shot(live?'narrow-live':'narrow-test')
  assert.ok(await el('root').evaluate(el=>el.scrollWidth<=el.clientWidth+2))
  await page.evaluate(()=>window.mode.value='app')
  await el('toggle').waitFor({state:'detached'})
  assert.deepEqual(errors,[])
  console.log('PASS replay, log focus, context isolation, off by default and layout',live?'recorded':'synthetic')
}finally{await browser?.close();await server.close()}
