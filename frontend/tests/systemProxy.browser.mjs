import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp, h } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import SettingsNetworkTab from '/src/features/settings/panel/SettingsNetworkTab.vue'
import { useAppStore } from '/src/app/stores/appStore.js'
import { vTooltip } from '/src/shared/directives/vTooltip.js'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'

const ok = data => ({ status: 'success', data })
window.port = 7897
window.preview = []
window.pywebview = {api: new Proxy({
  network_system_proxy_status: async () => {
    const endpoint = window.port ? 'http://127.0.0.1:' + window.port : ''
    return ok({ readable: true, automatic: false, http: endpoint, https: endpoint })
  },
  network_check_access: async form => {
    if ('username' in form.network.proxy || 'host' in form.network.proxy) throw new Error('Unexpected manual proxy for system preview')
    window.preview.push(form.network.proxy.use_system)
    return ok({ targets: [{ id: 'github', label: 'GitHub', route: 'proxy', status: 'ok', http_status: 200 }] })
  },
}, { get: (o, k) => o[k] || (async () => ok({})) })}

const app = createApp({render: () => h('main', { style: 'width:960px;padding:24px' }, [h(SettingsNetworkTab, { formData: form })])})
app.use(createPinia())
app.use(Toast)
app.directive('tooltip', vTooltip)
await setLocale('zh-CN')
const form = window.form = useAppStore().settings
Object.assign(form.network, { use_proxy_on_ai: true, use_proxy_on_steamcmd: true, github_hosts_enabled: false })
Object.assign(form.network.proxy, { enabled: true, host: 'proxy.example', port: 1234 })
app.mount('#app')
`

const server = await createServer({
  root: fileURLToPath(new URL('..', import.meta.url)),
  cacheDir: 'node_modules/.vite-tests/system-proxy',
  server: { port: 0, host: '127.0.0.1', strictPort: false },
  plugins: [{
    name: 'system-proxy-check',
    resolveId(id) { if (id === '/__proxy.js') return id },
    load(id) { if (id === '/__proxy.js') return entry },
    configureServer(instance) {
      instance.middlewares.use((req, res, next) => {
        if (req.url !== '/__proxy') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<link rel="icon" href="data:,"><div id="app"></div><script type="module" src="/__proxy.js"></script>')
      })
    },
  }],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined, headless: true })
  const page = await browser.newPage({ viewport: { width: 1000, height: 810 } })
  const errors = []
  page.on('pageerror', error => { console.error(error); errors.push(error.message) })
  await page.goto('http://127.0.0.1:' + server.httpServer.address().port + '/__proxy')
  const manual = page.locator('[data-proxy-source="manual"]')
  const system = page.locator('[data-proxy-source="system"]')
  const preview = page.locator('[data-system-proxy]')
  await manual.waitFor({ timeout: 22000 })
  assert.equal(await manual.getAttribute('aria-pressed'), 'true')
  await system.click()
  await preview.getByText(/127\.0\.0\.1:7897/).waitFor()
  assert.equal(await page.locator('input[placeholder="127.0.0.1"]').count(), 0)
  if (process.env.RIMCROW_TEST_SCREENSHOT) {
    await page.screenshot({ path: process.env.RIMCROW_TEST_SCREENSHOT, clip: { x: 0, y: 0, width: 960, height: 500 } })
  }
  await page.getByRole('button', {name: '检测访问', exact: true}).click()
  await page.waitForFunction(() => window.preview.length === 2)
  assert.deepEqual(await page.evaluate(() => window.preview), [true, true])
  await page.evaluate(() => { window.port = 0 })
  await preview.getByRole('button').click()
  await preview.getByText(/当前将直连/).waitFor()
  await page.evaluate(() => { window.port = 7123 })
  await preview.getByRole('button').click()
  await preview.getByText(/127\.0\.0\.1:7123/).waitFor()
  await manual.click()
  assert.equal(await page.locator('input[placeholder="127.0.0.1"]').inputValue(), 'proxy.example')
  assert.deepEqual(await page.evaluate(() => {
    const n = window.form.network
    return [n.proxy.use_system, n.proxy.port, n.use_proxy_on_steamcmd, n.use_proxy_on_ai]
  }), [false, 1234, true, true])
  assert.deepEqual(errors, [])
  console.log('PASS system proxy selection, access preview, direct fallback, live port and manual restoration')
} finally {
  await browser?.close()
  await server.close()
}
