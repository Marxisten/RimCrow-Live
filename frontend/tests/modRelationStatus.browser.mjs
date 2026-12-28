import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp, computed, ref } from 'vue'
import { useConfirmStore } from '/src/shared/components/modal/confirmStore.js'
import { useBriefStore } from '/src/features/mod/stores/briefStore.js'
import { useLocalVersionRows } from '/src/features/mod/list/useLocalVersionRows.js'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import ModDetails from '/src/features/mod/ModDetails.vue'
import { useModStore } from '/src/features/mod/stores/modStore.js'
import { useAppStore } from '/src/app/stores/appStore.js'
import { useProfileStore } from '/src/features/profiles/profileStore.js'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'

const app = createApp(ModDetails)
app.use(createPinia()).use(Toast)
for (const name of ['viewer', 'preview', 'tooltip']) app.directive(name, {})
await setLocale('zh-CN')
useProfileStore().activeContext = { profile_id: 'default', game_version: '1.7' }
Object.assign(useAppStore().settings.ui, {
  detail_delay: 0, mod_details_layout: [{ id: 'relations_info', visible: true }, { id: 'description', visible: true }],
})
const mods = window.mods = useModStore()
window.appState = useAppStore()
const mod = (package_id, extra) => ({ package_id, name: package_id, path_hash: package_id, path: 'Mods/' + package_id, store: 'self', ...extra })
const library = { package_id: 'Demo.Lib', version_requirement: ['1.6'] }
mods.setMods({
  all_mods: [
    mod('demo.lib', { coexist_workshop_variant: mod('demo.lib', { store: 'workshop', path_hash: 'online', workshop_id: '1234567' }) }),
    mod('demo.core'),
    mod('demo.addon', {
      dependencies_mods: [library, { package_id: 'demo.missing' }],
      load_after_mods: [{ package_id: 'demo.core' }],
      load_before_mods: [{ package_id: 'demo.lib' }],
      incompatible_mods: [{ package_id: 'demo.core' }],
    }),
  ],
  active_load_order: ['demo.lib_steam'],
})
useConfirmStore().confirmAction = async () => true
window.calls = []
const ok = data => ({ status: 'success', data })
window.pywebview = { api: {
  mod_brief_check: async () => { throw new Error('No network preflight') },
  mod_brief_analyze: async (key, prepared, profile, recheck) => {
    calls.push(key)
    if (recheck) (window.reviews ||= []).push(key)
    return ok({
      state: 'ready', translation: '独立的中文译文', summary: '单独的用途解读', source_text: 'Source',
      conflicts: [{ name: 'A', package_id: 'demo.core' }], related: [{ name: 'B', workshop_id: '1234567' }],
    })
  },
} }
window.briefs = useBriefStore()
window.versions = useLocalVersionRows({
  props: { listId: 'inactive' }, appStore: useAppStore(), modStore: mods,
  internalListProxy: computed(() => mods.inactiveViewIds.map(id => ({ id }))),
  itemHeight: ref(34), isFiltered: ref(false),
})
mods.selectMods(['demo.addon'], 'demo.addon')
app.mount('#app')
`

const server = await createServer({
  root: fileURLToPath(new URL('..', import.meta.url)),
  cacheDir: 'node_modules/.vite-tests/relation-status',
  server: { host: '127.0.0.1', port: 0, strictPort: false },
  optimizeDeps: { entries: [] },
  plugins: [{
    name: 'relation-status-test',
    resolveId(id) { if (id === '/__relation.js') return id },
    load(id) { if (id === '/__relation.js') return entry },
  }],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined })
  const page = await browser.newPage({ viewport: { width: 380, height: 750 } })
  const errors = []
  page.on('pageerror', err => errors.push(err.message))
  await page.route('**/__relation', route => route.fulfill({
    contentType: 'text/html',
    body: '<div id="app"></div><script type="module" src="/__relation.js"></script>',
  }))
  await page.goto('http://127.0.0.1:' + server.httpServer.address().port + '/__relation')
  const states = page.locator('[data-relation-state]')
  await states.first().waitFor({ timeout: 18000 })
  const suggested = page.getByText('建议排序', { exact:true })
  await suggested.scrollIntoViewIfNeeded()
  assert.equal(await suggested.count(), 1)
  assert.equal(await page.getByText('前置加载', {exact:true}).count(), 0)
  assert.equal(await page.getByText('依赖于', {exact:true}).count(), 1)
  if(process.env.RIMCROW_LIVE28_PREVIEW){
    await page.waitForTimeout(250)
    await page.screenshot({path:process.env.RIMCROW_LIVE28_PREVIEW+'-relation.png'})
  }
  console.log('PASS independent dependency and suggested order headings')
  assert.deepEqual(await page.evaluate(() => appState.DEFAULT_DETAILS_LAYOUT.slice(0,3).map(item=>item.id)),
    ['relations_info', 'basic_info', 'files_info'])
  const coverUrls = await page.evaluate(() => {
    const data = { package_id:'demo', preview_path:'D:/示例 1/Preview.png', file_modify_time:10 }
    return [appState.getCoverUrl(data), appState.getCoverUrl({...data}), appState.getCoverUrl({...data,file_modify_time:11}),
      appState.getCoverUrl({...data,preview_path:'D:/local/Preview.png'})]
  })
  assert.equal(coverUrls[0],coverUrls[1])
  assert.notEqual(coverUrls[0],coverUrls[2])
  assert.notEqual(coverUrls[0],coverUrls[3])
  assert.equal(new URL(coverUrls[0]).searchParams.get('variant'),'cover')
  assert.equal(new URL(coverUrls[0]).searchParams.get('path'),'D:/示例 1/Preview.png')
  console.log('PASS default detail order and versioned cover URLs')
  await page.evaluate(() => {
    const item = mods.allModsMap.get('demo.addon')
    Object.assign(item, {
      file_create_time:new Date(2026,11,25).getTime(), file_modify_time:new Date(2026,11,27).getTime(),
      time_subscribed:new Date(2026,11,20,13,46,41).getTime(), subscription_time_source:'observed',
    })
    appState.settings.ui.mod_details_layout.push({ id:'time_info', visible:true })
  })
  const subscription=page.locator('[data-detail-subscription]')
  await subscription.waitFor({timeout:3000})
  assert.match(await subscription.innerText(),/订阅时间[\s\S]*≈.*2026.*12.*20.*13:46:41/)
  assert.match(await subscription.getAttribute('title'),/估算/)
  await page.evaluate(()=>{mods.allModsMap.get('demo.addon').subscription_time_source='steam'})
  assert.doesNotMatch(await subscription.innerText(),/≈/)
  assert.equal(await subscription.getAttribute('title'),null)
  assert.match(await subscription.locator('..').innerText(),/文件创建时间[\s\S]*25[\s\S]*文件修改时间[\s\S]*27/)
  await page.evaluate(()=>{
    const item=mods.allModsMap.get('demo.addon')
    for (const key of ['file_create_time','file_modify_time','time_subscribed','subscription_time_source']) delete item[key]
    appState.settings.ui.mod_details_layout.pop()
  })
  console.log('PASS subscription details separate exact and estimated dates from file dates')
  assert.deepEqual(await states.allInnerTexts(), ['已启用', '未启用', '未启用', '未启用', '已启用'])
  assert.equal(await page.getByText('未生效', { exact: true }).count(), 1)
  assert.equal(await states.evaluateAll(nodes => nodes.filter(n => n.nextElementSibling?.querySelector('svg')).length), 4)
  assert.deepEqual(await page.evaluate(() => [...mods.activeIds]), ['demo.lib_steam'])
  await page.evaluate(() => { mods.activeIds = ['demo.core']; mods.updateInactiveIds() })
  assert.deepEqual(await states.allInnerTexts(), ['未启用', '未启用', '已启用', '已启用', '未启用'])
  await page.evaluate(() => { mods.activeIds = ['demo.addon']; mods.updateInactiveIds() })
  assert.deepEqual(await states.allInnerTexts(), Array(5).fill('未启用'))
  // The same selection must keep all five badges, including both directions of load order.
  await page.evaluate(() => { mods.activeIds = ['demo.lib_steam', 'demo.addon']; mods.updateInactiveIds() })
  assert.deepEqual(await states.allInnerTexts(), ['已启用', '未启用', '未启用', '未启用', '已启用'])
  assert.equal(await states.evaluateAll(nodes => nodes.filter(n => n.nextElementSibling?.querySelector('svg')).length), 4)
  assert.equal(await page.getByText('未生效', { exact: true }).count(), 1)
  await page.evaluate(() => {
    mods.activeIds = ['demo.core', 'demo.addon']
    mods.updateInactiveIds()
    mods.selectMods(['demo.core'], 'demo.core')
    mods.selectMods(['demo.addon'], 'demo.addon')
  })
  assert.deepEqual(await states.allInnerTexts(), ['未启用', '未启用', '已启用', '已启用', '未启用'])
  await page.evaluate(() => { mods.activeIds = ['demo.core']; mods.updateInactiveIds() })
  assert.deepEqual(await states.allInnerTexts(), ['未启用', '未启用', '已启用', '已启用', '未启用'])
  await page.evaluate(() => { mods.activeIds = ['demo.addon']; mods.updateInactiveIds() })
  console.log('PASS relation states persist across enable, reselection, Steam dependency changes and disable')
  await page.locator('[data-brief-scope=single]').click()
  assert.equal(await page.locator('[data-brief-translation]').innerText(), '独立的中文译文')
  assert.equal(await page.locator('[data-brief-summary]').count(), 0)
  assert.equal(await page.getByText('冲突', { exact: true }).count(), 1)
  assert.equal(await page.getByText('关联', { exact: true }).count(), 1)
  await page.getByText('查看原文', { exact: true }).click()
  assert.equal(await page.locator('[data-brief-translation]').innerText(), 'Source')
  await page.evaluate(() => { mods.activeIds = ['demo.lib_steam']; mods.updateInactiveIds() })
  const badges = page.locator('[data-brief-relation] [data-relation-state]')
  assert.deepEqual(await badges.allInnerTexts(), ['未启用', '已启用'])
  await page.locator('[data-brief-relation=related] [data-brief-locate]').click()
  assert.equal(await page.evaluate(() => mods.currentTargetId), 'demo.lib_steam')
  await page.evaluate(() => {
    mods.allModsMap.get('demo.addon').ai_brief.related.push({ name:'Blueprints' },{ name:'未下载的链接',workshop_id:'7654321' })
  })
  const missing = page.locator('[data-brief-relation]').filter({hasText:'Blueprints'})
  assert.equal(await missing.locator('[data-relation-state]').innerText(), '未知')
  assert.equal(await missing.locator('[data-brief-locate]').count(), 0)
  await page.evaluate(() => {
    window.nav = []
    appState.openUrl = url => nav.push(['web', url])
    appState.openSteamWorkshopUrl = url => nav.push(['client', url])
    window.pywebview.api.mod_brief_workshop_targets = async rows =>
      ({status:'success', data:rows.map(r=>r.package_id==='aranmaho.makai.psycast'?'2959816991':'')})
    mods.allModsMap.get('demo.addon').ai_brief.related.push({name:'魔界科技-灵能职业包'})
  })
  const makai = page.locator('[data-brief-relation]').filter({hasText:'魔界科技-灵能职业包'})
  await makai.locator('[data-brief-steam=direct]').click({timeout:4000})
  await makai.locator('[data-brief-steam=direct]').click({button:'middle'})
  await missing.locator('[data-brief-steam=search]').click()
  assert.equal(await makai.locator('[data-relation-state]').innerText(), '未知')
  assert.equal(await makai.locator('[data-brief-locate]').count(), 0)
  assert.equal(await page.locator('[data-brief-relation]').filter({hasText:'未下载的链接'}).locator('[data-brief-steam=direct]').count(), 1)
  assert.deepEqual(await page.evaluate(()=>nav), [
    ['web','https://steamcommunity.com/sharedfiles/filedetails/?id=2959816991'],
    ['client','https://steamcommunity.com/sharedfiles/filedetails/?id=2959816991'],
    ['web','https://steamcommunity.com/workshop/browse/?appid=294100&searchtext=Blueprints'],
  ])
  assert.equal(await page.evaluate(()=>calls.length),1)
  console.log('PASS Steam links and scoped search, preserved unknown state and no extra AI calls')
  await page.evaluate(() => { mods.allModsMap.get('demo.addon').ai_brief.related.splice(1) })
  // Compatibility and installation are independent. A pending recheck keeps the previous translation.
  await page.evaluate(() => {
    const brief = mods.allModsMap.get('demo.addon').ai_brief
    brief.state = 'review'
    brief.conflicts[0].condition = '开启高级护甲时'
    brief.conflicts[0].evidence = 'Conflicts with A when armor is on'
    brief.related[0].relation = 'compatible'
    brief.related.push({name:'C', relation:'uncertain'})
  })
  assert.equal(await page.getByText('条件冲突', {exact:true}).count(), 1)
  assert.equal(await page.getByText('开启高级护甲时', {exact:true}).count(), 1)
  assert.equal(await page.getByText('兼容', {exact:true}).count(), 1)
  assert.equal(await page.getByText('未确定', {exact:true}).count(), 1)
  assert.match(await page.locator('[data-brief-toolbar]').innerText(), /兼容清单待复核/)
  assert.equal(await page.locator('[data-brief-relation=related]').first().locator('[data-relation-state]').innerText(), '已启用')
  await page.evaluate(() => {
    const brief = mods.allModsMap.get('demo.addon').ai_brief
    brief.state = 'ready'
    delete brief.conflicts[0].condition
    delete brief.related[0].relation
    brief.related.splice(1)
  })
  // Link-only mentions load without a model and update an existing cached title.
  await page.evaluate(() => {
    const mod=mods.allModsMap.get('demo.addon')
    mod.brief_has_links=true
    window.linkReads=[]
    window.pywebview.api.mod_brief_links=async(key,profile,refresh)=>{
      linkReads.push([key,profile,refresh])
      return {status:'success', data:{links:{items:[{name:refresh?'API title':'HTML title',workshop_id:'7654321',source:refresh?'api':'http'}],
        topics:[{title:'Supported Mods List',count:1,url:'https://steamcommunity.com/workshop/filedetails/discussion/1966995052/2447091420213612747/'}],
        incomplete:!refresh,checked:0},links_pending:true}}
    }
  })
  await page.getByText('HTML title',{exact:true}).waitFor({timeout:4000})
  assert.equal(await page.locator('[data-brief-links-status]').count(),1)
  assert.match(await page.locator('[data-brief-topic]').innerText(),/Supported Mods List/)
  await page.locator('[data-brief-links-refresh]').click()
  await page.getByText('API title',{exact:true}).waitFor({timeout:3000})
  assert.equal(await page.getByText('HTML title',{exact:true}).count(),0)
  assert.deepEqual(await page.evaluate(()=>linkReads.map(r=>r[2])),[false,true])
  assert.equal(await page.evaluate(()=>calls.length),1)
  // One manual click audits new link evidence even when the base description was already translated.
  await page.locator('[data-brief-scope=single]').click()
  await page.waitForFunction(()=>!briefs.busy && calls.length===2,{},{timeout:3000})
  await page.evaluate(()=>{ calls.pop();mods.allModsMap.get('demo.addon').brief_has_links=false })
  // Preserve original-only images in translations and proxy each URL exactly once.
  let retries=0
  await page.route('**/remote?**', async route=>{
    const query=new URL(route.request().url()).searchParams
    if (query.get('url')?.includes('a.png')) {
      if (!query.has('retry')) return route.fulfill({status:502,body:''})
      retries++
    }
    return route.fulfill({status:200,contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64')})
  })
  await page.evaluate(()=>{
    appState.settings.asset_port=50505
    const record=mods.allModsMap.get('demo.addon').ai_brief
    record.source_text='[h1]Original[/h1][img]https://example.org/a.png?sig=a%2Fb&v=1[/img] <img src="https://example.org/b.jpg">'
    record.translation='[h1]译文[/h1][img]https://example.org/a.png?sig=a%2Fb&v=1[/img][img]https://example.org/unverified.jpg[/img]'
  })
  await page.getByText('显示译文',{exact:true}).click()
  const desc=page.locator('[data-brief-translation]')
  await desc.locator('h1').filter({hasText:'译文'}).waitFor({timeout:4000})
  assert.equal(await desc.locator('img').count(),2)
  assert.equal(new URL(await desc.locator('img').first().getAttribute('src')).searchParams.get('url'),'https://example.org/a.png?sig=a%2Fb&v=1')
  const retryImg=desc.locator('[data-brief-image-retry]')
  await desc.scrollIntoViewIfNeeded()
  await retryImg.click({timeout:4000})
  await page.waitForFunction(()=>[...document.querySelectorAll('[data-brief-translation] img')].every(i=>i.complete && i.naturalWidth>0),{},{timeout:3000})
  assert.equal(await retryImg.count(),0)
  assert.equal(retries,1)
  await page.getByText('查看原文',{exact:true}).click()
  assert.equal(await desc.locator('img').count(),2)
  assert.equal(await desc.locator('h1').innerText(),'Original')
  console.log('PASS unknown label, link preview, API replacement, new audit, source images and manual retry')
  await page.evaluate(() => { mods.activeIds = ['demo.lib_steam']; mods.updateInactiveIds() })
  await page.evaluate(() => { mods.activeIds = ['demo.core']; mods.updateInactiveIds() })
  assert.deepEqual(await badges.allInnerTexts(), ['已启用', '未启用'])
  await page.locator('[data-brief-relation=related] [data-brief-locate]').click()
  assert.equal(await page.evaluate(() => mods.currentTargetId), 'demo.lib_steam')
  assert.deepEqual(await page.evaluate(() => [...mods.activeIds]), ['demo.core'])
  assert.equal(await page.evaluate(() => mods.inactiveSource), 'online')
  await page.evaluate(() => {
    mods.setInactiveSource('all')
    mods.selectMods(['demo.addon'],'demo.addon')
    mods.allModsMap.get('demo.addon').ai_brief.related.push({ name:'Disabled example' })
    mods.disabledMods = [{ name:'Disabled example', path:'Mods/Disabled', path_hash:'off', package_id:'example.off', disabled:true, store:'local' }]
  })
  const disabled = page.locator('[data-brief-relation]').filter({hasText:'Disabled example'})
  assert.equal(await disabled.locator('[data-relation-state]').innerText(), '已禁用')
  await disabled.locator('[data-brief-locate]').click()
  assert.deepEqual(await page.evaluate(() => [appState.activeSidebarTab, appState.uiState.disabledModTarget]), ['disabled','off'])
  await page.evaluate(() => {
    mods.allModsMap.get('demo.addon').ai_brief.related.pop()
    mods.disabledMods = []
    mods.selectMods(['demo.addon', 'demo.core'], 'demo.addon')
  })
  await page.evaluate(() => { window.reviews = [] })
  await page.locator('[data-brief-scope=selected]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => reviews), ['demo.addon'])
  assert.equal(await page.evaluate(() => calls.length), 3)
  await page.locator('[data-brief-scope=all]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => [...calls].sort()), ['demo.addon', 'demo.addon', 'demo.core', 'demo.lib', 'online'])
  assert.match(await page.locator('[data-brief-scope=single]').innerText(), /复核本项/)
  assert.match(await page.locator('[data-brief-scope=selected]').innerText(), /复核选中 2/)
  assert.match(await page.locator('[data-native-conflict]').innerText(), /About\.xml/)
  await page.locator('[data-brief-scope=single]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => reviews), ['demo.addon','demo.addon'])
  assert.match(await page.locator('[data-brief-audit]').innerText(), /复核 1\/1/)
  await page.locator('[data-brief-scope=selected]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => reviews.slice(2).sort()), ['demo.addon','demo.core'])
  await page.locator('[data-brief-scope=all]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.equal(await page.evaluate(() => calls.length), 8)
  await page.evaluate(() => {
    const api = window.pywebview.api
    window.goodReview = api.mod_brief_analyze
    api.mod_brief_analyze = async () => ({status:'success',data:{state:'partial',retained:true,failure_reason:'timeout'}})
  })
  await page.locator('[data-brief-scope=single]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => {
    const b = mods.allModsMap.get('demo.addon').ai_brief
    return [briefs.audit.failed,b.state,b.translation,b.conflicts[0].name]
  }), [1,'ready','独立的中文译文','A'])
  assert.match(await page.locator('[data-brief-toolbar]').innerText(), /复核失败.*已保留.*模型响应超时/)
  await page.evaluate(() => { window.pywebview.api.mod_brief_analyze = window.goodReview })
  await page.locator('[data-brief-retry]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.equal(await page.evaluate(() => reviews.length), 5)
  assert.equal(await page.locator('[data-brief-retry]').count(), 0)
  console.log('PASS explicit single and selected reviews, mixed and incremental runs, preserved results and retry')

  const locked = await page.evaluate(() => {
    const item = mods.allModsMap.get('demo.lib')
    item.local_versions = [{ id: 'a', current: true }, { id: 'b', current: false }]
    versions.toggle(item)
    const row = () => versions.rows.value.find(r => r.id === 'demo.lib')
    const before = row().rowSize
    mods.activeIds = ['demo.lib']
    mods.updateInactiveIds()
    if (row()) throw new Error('Active archive remained visible in the default inactive list')
    mods.setShowInactiveCopies(true)
    const state = [row().locked, row().open, row().rowSize === before, mods.inactiveIds.includes('demo.lib')]
    mods.activeIds = []
    mods.updateInactiveIds()
    return [...state, row().locked, row().open]
  })
  assert.deepEqual(locked, [true, true, true, false, false, true])
  await page.evaluate(() => mods.setShowInactiveCopies(false))
  const batches = await page.evaluate(async () => {
    const activeCalls = []
    const cold = []
    let count = 0
    const api = window.pywebview.api
    const analyze = api.mod_brief_analyze
    api.mod_brief_prefetch = async keys => { cold.push(keys.length); return { status: 'success' } }
    api.mod_brief_analyze = async (key, prefetched) => {
      activeCalls.push([key, ++count, prefetched])
      if (activeCalls.length === 3) briefs.stop()
      await new Promise(resolve => setTimeout(resolve, 30))
      --count
      return analyze(key)
    }
    for (const mod of mods.allModsMap.values()) {
      for (const item of [mod, mod.coexist_workshop_variant].filter(Boolean)) {
        item.ai_brief = { state: 'updated' }
        item.brief_needs_steam = true
      }
    }
    await briefs.run('all')
    const before = activeCalls.length
    await briefs.run('all')
    await briefs.run('all')
    return { cold, before, after: activeCalls.length, workers: activeCalls.map(call => call[1]) }
  })
  assert.deepEqual(batches, { cold: [4], before: 3, after: 4, workers: [1, 2, 3, 1] })
  // A timeout in each of the three concurrent workers used to end the entire run.
  const progress = await page.evaluate(async () => {
    const records = Array.from({ length: 14 }, (_, i) => ({
      package_id: 'test.item' + i, name: 'Item ' + i, store: 'workshop',
      path_hash: String(i), path: 'Mods/' + i,
    }))
    mods.setMods({ all_mods: records, active_load_order: ['test.item0'] })
    mods.selectMods(['test.item0'], 'test.item0')
    const jobs = window.tried = []
    const ok = { status: 'success', data: { state: 'ready', translation: '完成', conflicts: [], related: [] } }
    window.pywebview.api.mod_brief_analyze = async key => {
      const i = jobs.push(key)
      if (i <= 5) return { status: 'success', data: { state: 'partial', failure_reason: 'timeout', failure_ms: 60330, failure_http: 504 } }
      if (i === 6) return { status: 'error', error_code: 'BRIEF.UNAVAILABLE' }
      if (i === 7) throw new Error('failed item')
      return ok
    }
    await briefs.run('all')
    return [jobs.length, new Set(jobs).size, briefs.stopping, briefs.busy]
  })
  assert.deepEqual(progress, [14, 14, false, false])
  await page.locator('[data-brief-failure-toggle]').click()
  assert.equal(await page.locator('[data-brief-failure]').count(), 7)
  assert.equal(await page.locator('[data-brief-failure="timeout"]').count(), 5)
  assert.match(await page.locator('[data-brief-failure="timeout"]').first().innerText(), /HTTP 504 · 60\.3 s/)
  await page.locator('[data-brief-retry]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => tried.slice(14).sort()), await page.evaluate(() => tried.slice(0,7).sort()))
  assert.equal(await page.locator('[data-brief-retry]').count(), 0)
  const paused = await page.evaluate(async () => {
    let calls = 0
    for (const m of mods.allModsMap.values()) m.ai_brief = { state: 'updated' }
    window.pywebview.api.mod_brief_analyze = async () => {
      calls++
      return { status: 'success', data: { state: 'partial', failure_reason: 'auth' } }
    }
    await briefs.run('all')
    return [calls, briefs.pauseReason]
  })
  // Only one active mod is eligible in phase one. Do not pay for later phases on authentication failure.
  assert.deepEqual(paused, [1, 'auth'])
  // Hold real store actions at the API boundary, then enqueue from a different selection.
  await page.evaluate(() => {
    const jobs = Array.from({length: 7}, (_, i) => ({
      package_id: 'live.' + i, name: 'Mod ' + i, path: 'Mods/live.' + i, path_hash: 'key' + i, store: 'workshop',
    }))
    mods.setMods({ all_mods: jobs, active_load_order: ['live.0'] })
    window.focusMod = i => mods.selectMods(['live.' + i], 'live.' + i)
    window.started = []
    window.release = {}
    window.pywebview.api.mod_brief_analyze = key => new Promise(resolve => {
      started.push(key)
      release[key] = (data = { state: 'ready', translation: '中文简介', conflicts: [], related: [] }) =>
        resolve({status: 'success', data})
    })
    focusMod(0)
  })
  const pick = async i => {
    await page.evaluate(i => focusMod(i), i)
    await page.getByText('Mod ' + i, { exact: true }).first().waitFor({timeout: 2500})
  }
  const add = page.locator('[data-brief-add]')
  const start = page.locator('[data-brief-scope=single]')
  await start.click()
  await page.waitForFunction(() => started.length === 1)
  await pick(1)
  assert.equal(await add.count(), 1, 'running a single item must allow adding another')
  assert.equal(await add.innerText(), '加入队列')
  await add.click()
  await pick(2)
  await add.click()
  await pick(3)
  await add.click()
  assert.equal(await add.isDisabled(), true)
  assert.equal(await add.innerText(), '已排队')
  await page.evaluate(() => briefs.run('single', mods.allModsMap.get('live.3')))
  await pick(1)
  assert.equal(await add.isDisabled(), true)
  assert.equal(await add.innerText(), '处理中')
  assert.deepEqual(await page.evaluate(() => [started, briefs.progress, briefs.runningIds.size, briefs.queuedIds.size]),
    [['key0', 'key1', 'key2'], '0/4', 3, 1])
  await page.evaluate(() => release.key0())
  await page.waitForFunction(() => started.length === 4)
  assert.equal(await page.evaluate(() => briefs.progress), '1/4')
  await pick(0)
  assert.equal(await add.isDisabled(), true)
  await page.evaluate(() => { release.key1(); release.key2() })
  await page.waitForFunction(() => briefs.progress === '3/4')
  await pick(4)
  await add.click()
  assert.deepEqual(await page.evaluate(() => [started, briefs.progress]),
    [['key0','key1','key2','key3','key4'], '3/5'])
  await page.evaluate(() => { release.key3(); release.key4() })
  await page.waitForFunction(() => !briefs.busy)
  // Cached translations go first, even when foreign descriptions could fill free slots.
  await page.evaluate(() => {
    started.length = 0
    for (const [i, item] of [...mods.allModsMap.values()].entries()) {
      item.ai_brief = i === 3 ? {state:'partial',translation:'上次的中文译文'} : {state:'new'}
      item.brief_mode = i === 5 ? 'relations' : 'translate'
    }
  })
  await page.locator('[data-brief-scope=all]').click()
  await page.waitForFunction(() => started.length >= 2)
  assert.deepEqual(await page.evaluate(() => started.slice().sort()), ['key3','key5'])
  await page.evaluate(() => release.key5())
  await page.waitForFunction(() => briefs.progress === '1/7')
  assert.equal(await page.evaluate(() => started.length), 2)
  await page.evaluate(() => release.key3())
  await page.waitForFunction(() => started.length === 3)
  assert.equal(await page.evaluate(() => started[2]), 'key0', 'active work precedes remaining inactive mods')
  await page.evaluate(() => release.key0())
  await page.waitForFunction(() => started.length === 6)
  await page.locator('[data-brief-stop]').click()
  await page.evaluate(() => { for (const key of started.slice(3)) release[key]() })
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => [started.length, briefs.runningIds.size, briefs.queuedIds.size]), [6,0,0])
  assert.deepEqual(await page.evaluate(() => [briefs.audit.start,briefs.audit.end,briefs.audit.unstarted]),
    [{total:7,ready:0,pending:7},{total:7,ready:6,pending:1},1])
  await page.evaluate(async () => {
    window.pywebview.api.mod_brief_inventory = async () => ({
      status: 'success', data: Object.fromEntries(Array.from({length:7},(_,i)=>['key'+i,{ready:i!==1}]))
    })
    window.pywebview.api.mod_brief_analyze = async () => ({status:'success', data:{state:'ready',translation:'中文'}})
    await briefs.run('all')
  })
  assert.equal(await page.locator('[data-brief-audit]').count(), 1)
  assert.deepEqual(await page.evaluate(()=>[briefs.audit.start.ready,briefs.audit.end.ready,briefs.audit.mismatch,briefs.audit.matches]),[6,6,1,false])
  assert.match(await page.locator('[data-brief-audit]').innerText(),/已审 6 → 6/)
  // A selected item that already failed cannot silently be submitted twice in the same run.
  await page.evaluate(() => {
    started.length = 0
    for (const item of mods.allModsMap.values()) item.ai_brief = {state:'new'}
    window.pywebview.api.mod_brief_analyze = key => new Promise(resolve => {
      started.push(key)
      release[key] = data => resolve({status:'success',data})
    })
    window.pywebview.api.mod_brief_inventory = undefined
    focusMod(0)
  })
  await start.click()
  await pick(1)
  await add.click()
  await page.evaluate(() => release.key1({state:'partial', failure_reason:'timeout'}))
  await page.waitForFunction(() => briefs.progress === '1/2')
  assert.equal(await add.isDisabled(),true)
  await page.evaluate(() => release.key0({state:'empty'}))
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => [briefs.audit.failed,briefs.audit.empty,briefs.audit.end.pending]), [1,1,2])
  // A pending job survives a store remount and resumes only after an explicit action.
  await page.evaluate(async () => {
    const items = Array.from({length: 14}, (_,i) => ({
      package_id:'batch.'+i,path_hash:'b'+i,path:'Mods/b'+i,name:'Batch '+i,
      brief_short:true, brief_mode:'translate', store:'workshop',
    }))
    mods.setMods({all_mods:items,active_load_order:[]})
    mods.selectMods(['batch.1'],'batch.1')
    const api = window.pywebview.api
    window.pendingIds = new Set()
    api.mod_brief_queue = async (profile, action, ids) => {
      if (action === 'add') for (const id of ids) pendingIds.add(id)
      if (action === 'remove') for (const id of ids) pendingIds.delete(id)
      if (action === 'clear') pendingIds.clear()
      return {status:'success', data:[...pendingIds]}
    }
    window.bulk = []
    const answer = key => ({state:'ready',translation:'中文'+key,steps:{translation:true,conflicts:true,related:true},usage:{tokens:10,estimated:false}})
    api.mod_brief_analyze=async key=>({status:'success',data:answer(key)})
    api.mod_brief_batch=async keys=>{
      bulk.push(keys)
      if(bulk.length===3) briefs.stop()
      await new Promise(resolve=>setTimeout(resolve,20))
      return {status:'success', data:Object.fromEntries(keys.map(k=>[k,answer(k)]))}
    }
    await briefs.run('all')
  })
  assert.deepEqual(await page.evaluate(()=>[bulk.map(b=>b.length),pendingIds.size,briefs.audit.unstarted]),[[4,4,4],2,2])
  await page.evaluate(async()=>{ await briefs.restoreQueue() })
  assert.equal(await page.locator('[data-brief-resume]').count(), 1)
  assert.equal(await page.evaluate(()=>bulk.length),3)
  await page.locator('[data-brief-resume]').click()
  await page.waitForFunction(()=>!briefs.busy)
  assert.deepEqual(await page.evaluate(()=>[bulk.length,new Set(bulk.flat()).size,pendingIds.size,briefs.stats.tokens]),[4,14,0,20])
  assert.equal(await page.locator('[data-brief-steps]').count(), 1)
  console.log('PASS persistent stop, explicit resume, grouped calls and token counters')
  // A full run includes skipped ready items in its inventory count. Explicitly
  // adding one of these should schedule it, not inflate or reset the count.
  await page.evaluate(() => {
    window.prevLimit = appState.settings.ai.max_concurrency
    appState.settings.ai.max_concurrency = 1
    mods.allModsMap.get('batch.0').ai_brief = {state:'new'}
    mods.selectMods(['batch.0'],'batch.0')
    window.reviewCalls = []
    window.pywebview.api.mod_brief_analyze = async (key, prepared, profile, review) => {
      reviewCalls.push([key, review])
      if (key === 'b0') await new Promise(resolve => { window.finishFirst = resolve })
      return {status:'success', data:{state:'ready', translation:'中文'+key, conflicts:[], related:[],
        steps:{translation:true,conflicts:true,related:true},usage:{tokens:12,estimated:false}}}
    }
  })
  await page.locator('[data-brief-scope=all]').click()
  await page.waitForFunction(() => window.finishFirst)
  await page.evaluate(() => mods.selectMods(['batch.1'],'batch.1'))
  await page.getByText('加入复核',{exact:true}).waitFor({timeout:3000})
  await add.click()
  await page.evaluate(() => mods.selectMods(['batch.1','batch.2'],'batch.1'))
  const appendSelection = page.locator('[data-add-brief-selected]')
  assert.match(await appendSelection.innerText(), /追加复核 1/)
  await appendSelection.click()
  assert.equal(await appendSelection.isDisabled(), true)
  assert.equal(await page.evaluate(() => briefs.progress), '0/3')
  await page.locator('[data-brief-stop]').click()
  await page.evaluate(() => finishFirst())
  await page.waitForFunction(() => !briefs.busy && briefs.resumable.length === 2, null, {timeout:3000})
  assert.deepEqual(await page.evaluate(() => [briefs.audit.start.total,briefs.audit.end.total,briefs.audit.unstarted]),[14,14,2])
  await page.evaluate(async () => { await briefs.restoreQueue(); await briefs.run('all') })
  assert.deepEqual(await page.evaluate(() => reviewCalls), [['b0',false]])
  await page.locator('[data-brief-resume]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => reviewCalls), [['b0',false],['b1',true],['b2',true]])
  assert.deepEqual(await page.evaluate(() => [briefs.audit.reviewed,briefs.audit.start.ready,briefs.audit.end.ready,
    briefs.stats.tokens,pendingIds.size]), [2,2,2,24,0])
  assert.equal(await page.locator('[data-brief-resume]').count(),0)
  await page.evaluate(() => { appState.settings.ai.max_concurrency = prevLimit })
  console.log('PASS append ready to full run, skip duplicates, stop and explicitly resume only unstarted reviews')
  console.log('PASS append, concurrency, FIFO, duplicate clicks, progress, phase order and stop')
  // Hold calls open at the bridge. Count simultaneous requests independently of the toolbar.
  await page.evaluate(() => {
    window.startParallel = (limit, groupSize, manual = false) => {
      appState.settings.ai.max_concurrency = limit
      const items = Array.from({length: 8 * groupSize}, (_, i) => ({
        package_id: 'parallel.' + i, name: 'Parallel ' + i, path: 'Mods/p' + i, path_hash: 'p' + i,
        brief_short: groupSize > 1, brief_mode: 'translate', store: 'workshop',
      }))
      mods.setMods({all_mods: items, active_load_order: []})
      mods.selectMods(['parallel.0'], 'parallel.0')
      const tracker = window.parallel = { groups: [], peak: 0, waiting: [], hold: true }
      async function request(keys) {
        tracker.groups.push(keys)
        if (tracker.hold) await new Promise(resolve => {
          tracker.waiting.push(resolve)
          tracker.peak = Math.max(tracker.peak, tracker.waiting.length)
        })
        if (tracker.limited) return { status: 'success', data: { state: 'partial', failure_reason: 'rate_limit' } }
        const result = { state: 'ready', translation: '中文' }
        return { status: 'success', data: keys.length === 1 ? result : Object.fromEntries(keys.map(k => [k, result])) }
      }
      window.pywebview.api.mod_brief_analyze = key => request([key])
      window.pywebview.api.mod_brief_batch = request
      if (manual) void briefs.run('single', items[0])
      else void briefs.run('all')
    }
  })
  const assertParallel = async limit => {
    await page.waitForFunction(() => parallel.waiting.length > 0)
    assert.deepEqual(await page.evaluate(() => [parallel.waiting.length, briefs.stats.active, briefs.stats.limit]),
      [limit, limit, limit], 'bridge and UI should honor the AI concurrency setting')
    assert.match(await page.locator('[data-brief-stats]').innerText(), new RegExp('并发 ' + limit + '/' + limit))
  }
  const finishParallel = async (peak, count) => {
    await page.evaluate(() => { parallel.hold = false; parallel.waiting.splice(0).forEach(resolve => resolve()) })
    await page.waitForFunction(() => !briefs.busy)
    assert.deepEqual(await page.evaluate(() => [
      parallel.peak, parallel.groups.length, new Set(parallel.groups.flat()).size, briefs.audit.done, pendingIds.size,
    ]), [peak, 8, count, count, 0])
  }
  for (const [limit, groupSize] of [[5, 4], [1, 1], [7, 1]]) {
    await page.evaluate(([n, size]) => startParallel(n, size), [limit, groupSize])
    await assertParallel(limit)
    if (limit === 5 && process.env.BRIEF_CONCURRENCY_SCREENSHOT) {
      await page.locator('[data-brief-toolbar]').screenshot({path:process.env.BRIEF_CONCURRENCY_SCREENSHOT})
    }
    await finishParallel(limit, 8 * groupSize)
  }
  // Lowering the limit lets outstanding requests drain. Raising it fills slots immediately.
  await page.evaluate(() => startParallel(5, 1, true))
  await page.waitForFunction(() => parallel.waiting.length === 1)
  assert.match(await page.locator('[data-brief-stats]').innerText(), /并发 1\/5/)
  await page.evaluate(() => {
    for (const item of [...mods.allModsMap.values()].slice(1)) void briefs.run('single', item)
  })
  await assertParallel(5)
  await page.evaluate(() => { appState.settings.ai.max_concurrency = 2 })
  await page.evaluate(() => parallel.waiting.splice(0, 3).forEach(resolve => resolve()))
  await page.waitForFunction(() => briefs.progress === '3/8')
  await assertParallel(2)
  assert.equal(await page.evaluate(() => parallel.groups.length), 5)
  await page.evaluate(() => { appState.settings.ai.max_concurrency = 4 })
  await assertParallel(4)
  await finishParallel(5, 8)
  console.log('PASS configured 5 grouped, 1 and 7 single, manual queue 5 -> 2 -> 4, no duplicates or omissions')
  // Raising the limit must not bypass a shared rate-limit pause or submit work on stop.
  await page.evaluate(() => startParallel(2, 1))
  await assertParallel(2)
  await page.evaluate(() => {
    parallel.limited = true
    parallel.waiting.splice(0).forEach(resolve => resolve())
  })
  await page.waitForFunction(() => briefs.cooling && !briefs.stats.active)
  await page.evaluate(() => { appState.settings.ai.max_concurrency = 5 })
  await page.waitForFunction(() => briefs.stats.limit === 5)
  await page.locator('[data-brief-stop]').click()
  await page.waitForFunction(() => !briefs.busy)
  assert.deepEqual(await page.evaluate(() => [
    parallel.groups.length, briefs.audit.failed, briefs.audit.unstarted, pendingIds.size, briefs.cooling,
  ]), [2, 2, 6, 6, false])
  console.log('PASS no new calls during shared rate-limit pause and stop')
  assert.deepEqual(errors, [])
  console.log('PASS relation status, translations, selective batch, inactive and active coverage, dim group and restore')
} finally {
  await browser?.close()
  await server.close()
}
