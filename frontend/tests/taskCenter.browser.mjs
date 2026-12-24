import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright')
const entry = `
import { createApp,h } from 'vue'
import { createPinia } from 'pinia'
import Toast from 'vue-toastification'
import Panel from '/src/app/shell/StatusBar.vue'
import { useTaskStore } from '/src/app/stores/taskStore'
import { useWorkspaceStore } from '/src/features/workspace/workspaceStore'
import { useProfileStore } from '/src/features/profiles/profileStore'
import { setLocale } from '/src/shared/i18n.js'
import '/src/app/styles/style.css'
const app=createApp({render:()=>h('main',[h(Panel)])})
app.use(createPinia()).use(Toast)
for(const name of ['viewer','tooltip','preview','long-press-feedback'])app.directive(name,{})
await setLocale('zh-CN')
const profile=window.profile=useProfileStore()
profile.activeContext={profile_id:'default',game_version:'1.7',is_healthy:true}
const ids=Array.from({length:7},(_,i)=>'9000000'+i)
const results=[
  {key:'1',type:'steamcmd-download',timestamp:Date.now(),status:'failed',total:20,completed:13,failed:ids,reasons:{[ids[0]]:'unavailable'},reason:'transfer'},
  {key:'2',type:'scan',timestamp:Date.now(),status:'success',failed:[]},
  {key:'3',type:'ai-task',timestamp:Date.now(),status:'success',failed:[]},
]
useWorkspaceStore().collections.activeChildren=ids.map((workshop_id,i)=>({workshop_id,title:['Medical Tools Framework','Medical Tools Framework - 简体中文','Bionic Operations','Enhanced Instruments','Improved Medicine','Expanded Surgery','Workshop Sample'][i]}))
window.calls=[]
window.pywebview={api:{
  task_history_list:async(p,dismiss)=>({status:'success',data:p==='default'?results.filter(item=>item.key!==dismiss):[]}),
  steam_retry_missing:async(p,k)=>{calls.push([p,k]); return {status:'success',data:{retried:[ids[1]],skipped:{}}}}
}}
window.tasks=useTaskStore()
app.mount('#app')
`
const server=await createServer({
  root:fileURLToPath(new URL('..',import.meta.url)),cacheDir:'node_modules/.vite-tests/task-center',
  server:{host:'127.0.0.1',port:55726,strictPort:false},
  optimizeDeps:{entries:[],include:['vue','pinia','vue-toastification','@vueuse/core','vue-i18n','motion-v','vue3-colorpicker','lucide-vue-next','@tanstack/vue-virtual','driver.js','dompurify']},
  plugins:[{name:'task-center',resolveId(id){if(id==='/__tasks.js')return id},load(id){if(id==='/__tasks.js')return entry}}],
})
let browser
try{
  await server.listen()
  browser=await chromium.launch({executablePath:process.env.PLAYWRIGHT_EXECUTABLE_PATH || undefined})
  const page=await browser.newPage({viewport:{width:1350,height:920}})
  const errors=[]
  page.on('pageerror',err=>{errors.push(err.message);console.error(err.message)})
  const base='http://127.0.0.1:'+server.httpServer.address().port
  await page.route('**/*',route=>{
    const url=new URL(route.request().url())
    if(url.origin!==base)return route.abort()
    if(url.pathname!=='/__tasks')return route.continue()
    return route.fulfill({contentType:'text/html',body:'<!doctype html><html><head><meta charset="utf-8"></head><body><div id="app"></div><script type="module" src="/__tasks.js"></script></body></html>'})
  })
  await page.goto(base+'/__tasks')
  page.setDefaultTimeout(9000)
  await page.locator('[data-task-center]').click()
  await page.locator('[data-task-state=failed] summary').click()
  assert.equal(await page.locator('[data-task-state]').count(),3)
  await page.getByText('90000006',{exact:true}).waitFor()
  await page.getByText('Expanded Surgery',{exact:true}).waitFor()
  if(process.env.RIMCROW_TASK_PREVIEW){
    await page.waitForTimeout(350)
    await page.getByRole('dialog').screenshot({path:process.env.RIMCROW_TASK_PREVIEW})
  }
  await page.locator('[data-task-retry]').click()
  assert.deepEqual(await page.evaluate(()=>calls),[['default','1']])
  assert.equal(await page.locator('[data-task-retry]').isDisabled(),true)
  await page.evaluate(()=>profile.activeContext={profile_id:'new',game_version:'1.7'})
  await page.locator('[data-task-center]').click()
  await page.getByText('暂无符合条件的任务').waitFor()
  assert.deepEqual(errors,[])
  console.log('PASS complete workshop ID list, only one retry request, profile isolation')
}finally{
  await browser?.close()
  await server.close()
}
