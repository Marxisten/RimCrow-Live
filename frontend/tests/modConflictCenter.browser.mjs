import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import VueVirtualScroller from 'vue-virtual-scroller'
import 'vue-virtual-scroller/dist/vue-virtual-scroller.css'
import Center from '/src/features/mod/ModConflictCenter.vue'
import Viewer from '/src/features/app-log/LogViewer.vue'
import { useModStore } from '/src/features/mod/stores/modStore.js'
import { useAppStore } from '/src/app/stores/appStore.js'
import { useProfileStore } from '/src/features/profiles/profileStore.js'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const app = createApp({ render() {
  return [state.showModConflicts && h(Center, { initialFile: state.conflictLogFile, onOpenLog: store.openConflictLog,
    onClose: () => { state.showModConflicts = false } }), state.showLogDrawer && h(Viewer)]
} })
app.use(createPinia()).use(Toast).use(VueVirtualScroller)
for (const name of ['viewer', 'preview', 'tooltip']) app.directive(name, {})
await setLocale('zh-CN')
useProfileStore().activeContext = { profile_id: 'default', game_version: '1.7' }
const store = useAppStore()
const state = window.state = store.uiState
const mods = window.mods = useModStore()
const mod = (package_id, name, extras) => ({ package_id, name, path_hash: package_id, path: 'Mods/' + package_id, store: 'self', ...extras })
mods.setMods({
  all_mods: [mod('demo.core', '测试核心'), mod('demo.addon', '扩展包', {
      dependencies_mods: [{package_id:'demo.missing'}], incompatible_mods: [{package_id:'demo.core'}]
  })],
  active_load_order: ['demo.core','demo.addon']
})
window.calls = []
const ok = data => ({ status: 'success', data })
window.pywebview = { api:{
  mod_conflict_logs: async name => {
    calls.push(['scan', name])
    return ok({files:['Player.log','Player-prev.log'],filename:name || 'Player.log',version:'1.7.5041',
      scanned:5000,mtime:1797230100,rows:[{pids:['demo.addon'],kind:'patch',line:35,match:'stack',count:2,
      message:'Patch operation failed',detail:'Example: Demo.Addon'}]})
  },
  get_log_files: async () => ok([{name:'Player.log'},{name:'Player-prev.log'}]),
  mod_conflict_log_page: async (name,line) => { calls.push(['line',name,line]); return ok(3) },
  read_log_page: async (source,name,page) => {
    calls.push(['page',source,name,page])
    return ok({has_more:false,blocks:[{id:'block'+page, raw_lines:page===3?[34,35,36]:[2000],
      message:'Patch operation failed', level:'ERROR', time:'01:02:03'}]})
  },
}}
state.showModConflicts = true
app.mount('#app')
`
const server = await createServer({
  root: fileURLToPath(new URL('..', import.meta.url)),
  cacheDir: 'node_modules/.vite-tests/conflict-center',
  server: { host: '127.0.0.1', port: 0, strictPort: false },
  optimizeDeps: { entries: [] },
  plugins: [{
    name: 'conflict-center-test',
    resolveId(id) { if (id === '/__center.js') return id },
    load(id) { if (id === '/__center.js') return entry },
  }],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined })
  const page = await browser.newPage({ viewport: { width: 1440, height: 830 } })
  const errors = []
  page.on('pageerror', err => { errors.push(err.message); console.error(err.message) })
  page.setDefaultTimeout(8000)
  await page.route('**/__center', route => route.fulfill({
    contentType:'text/html', body:'<div id="app"></div><script type="module" src="/__center.js"></script>',
  }))
  await page.goto('http://127.0.0.1:' + server.httpServer.address().port + '/__center')
  await page.locator('[data-mod-conflict-center]').waitFor({ timeout: 20000 })
  await page.locator('[data-conflict-category=declared]').click()
  assert.equal(await page.locator('[data-conflict-row]').count(), 1)
  await page.locator('[data-conflict-tab=logs]').click()
  const open = page.locator('[data-conflict-open-log]')
  await open.waitFor()
  assert.match(await open.innerText(), /Player.log:35/)
  if (process.env.RIMCROW_SCREENSHOT) await page.screenshot({ path:process.env.RIMCROW_SCREENSHOT })
  await open.click()
  await page.locator('[data-id=block3].ring-2').waitFor()
  assert.deepEqual(await page.evaluate(() => calls.filter(c=>c[0]==='line')), [['line','Player.log',35]])
  assert.deepEqual(await page.evaluate(() => calls.at(-1)), ['page','game','Player.log',3])
  await page.locator('[data-tour=log-conflict-center]').click()
  await open.waitFor()
  assert.deepEqual(await page.evaluate(() => calls.at(-1)), ['scan','Player.log'])
  assert.deepEqual(await page.evaluate(() => [...mods.activeIds]), ['demo.core','demo.addon'])
  assert.deepEqual(errors, [])
  console.log('PASS declared incompatibility, local evidence, game log page and line, and return to same source')
} finally {
  await browser?.close()
  await server.close()
}
