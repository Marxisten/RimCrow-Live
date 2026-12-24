<template>
  <CommonModalShell show :z-index="114" size="page" accent="primary" :title="t('lab.title','排错与启动记录')" @close="close">
    <template #header-actions>
      <button data-diagnosis-lab class="tag" @click="app.uiState.diagnosisPane={}">{{ t('diag.title','诊断建议') }}</button>
      <button v-for="(title,k) in pages" :key="k" class="tag" :class="tab===k?'on':''" @click="tab=k">{{ title }}</button>
      <button class="tag" :disabled="busy" @click="read()">{{ t('lab.refresh','刷新') }}</button>
    </template>
    <div class="flex h-full min-h-0 flex-col gap-3 px-5 pb-5 text-sm">
      <div v-if="busy" role="status" class="text-xs text-accent-primary">{{ t('lab.working','正在核对本地文件…') }}</div>
      <div v-if="error" class="text-accent-warn">{{ error }}</div>
      <template v-if="tab==='test'">
        <div class="text-text-soft">{{ t('lab.help','以已保存的平台清单为基准，勾选本轮暂时停用的 Mod。试跑只写入游戏配置，正常启动会重新同步平台清单。请勿覆盖正式存档。') }}</div>
        <div class="flex flex-wrap items-center gap-2">
          <input v-model.trim="q" class="input flex-1" :placeholder="t('lab.filter','筛选名称或包名')"/>
          <button class="tag" @click="picked=mods.selectedIds.filter(i=>base.includes(i))">{{ t('lab.selection','主界面选中') }}</button>
          <button class="tag" @click="picked=filtered.slice(0,Math.ceil(filtered.length/2))">{{ t('lab.first','前半组') }}</button>
          <button class="tag" @click="picked=filtered.slice(Math.ceil(filtered.length/2))">{{ t('lab.last','后半组') }}</button>
          <button class="tag" @click="picked=filtered">{{ t('lab.full','选中筛选结果') }}</button>
          <button class="tag" @click="picked=[]">{{ t('lab.clear','清空') }}</button>
        </div>
        <div class="grid min-h-0 flex-1 grid-cols-2 gap-3">
          <div class="scroll">
            <label v-for="id in filtered" :key="id" class="row">
              <input type="checkbox" :value="id" v-model="picked"/> <span class="truncate" :title="id">{{ name(id) }}</span>
              <small v-if="mods.modIssues.get(id)?.length" class="ml-auto text-accent-warn">⚠ {{ mods.modIssues.get(id).length }}</small>
            </label>
          </div>
          <div class="scroll">
            <strong class="block p-2">{{ t('lab.plan','平台 {a} → 试跑 {b} · 暂停 {c} · 保护 {d}',{a:base.length,b:plan.ids.length,c:plan.remove.length,d:plan.protectedIds.size}) }}</strong>
            <div v-for="[id,why] in plan.protectedIds" :key="id" class="row text-accent-warn">
              {{ name(id) }} · {{ why==='linked'?t('lab.linked','保留联锁'):why==='protected'?t('lab.protected','受保护'):t('lab.needs','{name} 的必要依赖',{name:name(why)}) }}
            </div>
            <div v-for="id in plan.remove" :key="id" class="row">{{ name(id) }} <button class="ml-auto text-accent-primary" @click="picked=picked.filter(i=>i!==id)">{{ t('lab.keep','保留') }}</button></div>
          </div>
        </div>
        <div v-if="mods.isDirty || stale" class="text-xs text-accent-warn">{{ t('lab.dirty','清单与已保存计划不同。试跑只用平台已保存的顺序，请先处理未保存修改。') }}</div>
        <div class="flex flex-wrap gap-2">
          <button class="tag" data-save-test :disabled="locked || mods.isDirty || !plan.remove.length" @click="read('draft',{base,ids:plan.ids})">{{ t('lab.save','保存独立试跑清单') }}</button>
          <button v-if="info.draft" class="tag" @click="read('discard')" :disabled="locked">{{ t('lab.discard','丢弃试跑计划') }}</button>
          <button class="tag on ml-auto" data-launch-test :disabled="locked || !matches || mods.isDirty" @click="launch">{{ t('lab.launch','仅本次启动试跑') }}</button>
        </div>
      </template>
      <template v-else-if="tab==='runs'">
        <p>{{ t('lab.resultHelp','每轮由你判断是否有效。只将确认的暂时停用项合并到编辑区，仍需单独保存。') }}</p>
        <div class="grid min-h-0 flex-1 grid-cols-2 gap-3">
          <div class="scroll">
            <p v-if="!info.runs.length" class="p-3">{{ t('lab.noruns','本环境还没有记录。下一次从管理器启动后自动记录。') }}</p>
            <button v-for="r in info.runs" :key="r.id" class="block w-full rounded-lg p-3 text-left" :class="r===run?'on':''" @click="chooseRun(r)">
              <strong>{{ date(r.date) }} · {{ r.trial?pages.test:t('lab.normal','日常') }} · {{ r.ids.length }}</strong>
              <p>{{ outcomes[r.verdict] }} · {{ r.logs.length?t('lab.logs','已归档'):t('lab.noLog','未关联新日志') }}</p>
              <p v-for="(counts,k) in r.summary" :key="k" class="text-xs">{{ k }}　+{{ counts.new||0 }}　={{ counts.persistent||0 }}　−{{ counts.gone||0 }}</p>
            </button>
          </div>
          <div v-if="run" class="scroll p-3">
            <div class="mb-2 flex flex-wrap gap-2">
              <button v-for="(title,k) in outcomes" :key="k" class="tag" :class="k===run.verdict?'on':''" @click="read('verdict',{id:run.id,value:k})">{{ title }}</button>
            </div>
            <button v-for="key in run.logs" :key="key" class="block truncate text-xs text-accent-primary" :disabled="!info.logs.some(l=>l.name===key)" @click="inspectLog(key)">{{ key }} ↗</button>
            <div v-if="run.trial && run.base && same(base,run.base)" class="space-y-1">
              <div class="my-2 flex gap-2">
                <button class="tag" @click="merge=removed">{{ t('lab.all','全选') }}</button>
                <button class="tag" @click="picked=removed;tab='test'">{{ t('lab.retest','再试这组') }}</button>
                <button class="tag on" :disabled="locked||mods.isDirty||!merge.length||mergePlan.protectedIds.size>0" @click="apply">{{ t('lab.merge','合并勾选项') }} {{ merge.length }}</button>
              </div>
              <label v-for="id in removed" :key="id" class="row"><input v-model="merge" type="checkbox" :value="id"/> {{ name(id) }} <span class="text-accent-warn" v-if="mergePlan.protectedIds.has(id)">{{ t('lab.protected','受保护') }}</span></label>
            </div>
            <p v-else-if="run.trial">{{ t('lab.changed','平台清单已变化，请重新生成试跑计划。') }}</p>
          </div>
        </div>
      </template>
      <template v-else>
        <div class="flex flex-wrap items-center gap-2">
          <select class="input" v-model="family"><option>Player.log</option><option>RimCrow_Realtime.log</option></select>
          <select class="input" v-model="old"><option v-for="f in logs" :key="f.name" :value="f.name">{{ f.mtime }}</option></select> →
          <select class="input" v-model="latest"><option v-for="f in logs" :key="f.name" :value="f.name">{{ f.mtime }}</option></select>
          <input class="input min-w-20 flex-1" v-model.trim="query" :placeholder="t('lab.key','Ref、堆栈或错误类型')" @keyup.enter="compare(1)"/>
          <button class="tag on" :disabled="busy||!old||!latest||old===latest" @click="compare(1)">{{ pages.log }}</button>
        </div>
        <p v-if="logs.length<2">{{ t('lab.less','同类归档不足两份。游戏退出并完成归档后请刷新。') }}</p>
        <template v-if="report">
          <div class="flex flex-wrap items-center gap-2">
            <button v-for="(title,k) in kinds" :key="k" class="tag" :class="mode===k?'on':''" :disabled="busy" @click="mode=k;compare(1)">{{ title }} {{ report.counts[k]||0 }}</button>
            <span class="text-xs">ERROR {{ report.previous.ERROR||0 }} → {{ report.current.ERROR||0 }} · WARN {{ report.previous.WARNING||0 }} → {{ report.current.WARNING||0 }}</span>
            <button class="tag ml-auto" :disabled="busy||page<=1" @click="compare(page-1)">‹</button>{{ page }} / {{ Math.max(1,Math.ceil(report.total/80)) }}<button class="tag" :disabled="busy||page*80>=report.total" @click="compare(page+1)">›</button>
          </div>
          <div class="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_16rem] gap-3">
            <div :key="generation" class="scroll">
              <div v-for="r in report.rows" :key="r.key" class="border-b border-border-base/10 p-3 text-xs">
                <div class="flex items-center gap-2" :class="r.level==='ERROR'?'text-red-400':'text-yellow-300'">
                  <input v-if="r.new" v-model="chosen" type="checkbox" :value="r.key"/>
                  <strong>{{ r.kind }} · {{ kinds[r.status] }} · {{ r.phase }}</strong>
                  <span class="ml-auto font-mono">{{ r.old }} → {{ r.new }}</span>
                </div>
                <p class="my-1 break-all">{{ r.message }}</p>
                <small class="break-all text-text-dim">{{ r.frame }}</small>
                <LogExcerpt :line="r.line" :filename="r.new?latest:old" :reference="r.ref"/>
              </div>
              <p v-if="!report.rows.length" class="p-4">{{ t('lab.none','没有符合条件的问题') }}</p>
            </div>
            <div class="scroll p-3 text-xs">
              <strong>{{ t('lab.types','按类型统计出现次数') }}</strong>
              <button v-for="(n,k) in report.types" :key="k" class="row w-full break-all text-left" @click="query=k;compare(1)">{{ k }} <span class="ml-auto shrink-0">{{ n[0] }} → {{ n[1] }}</span></button>
              <h4 class="mt-4 font-bold">{{ t('lab.changes','同期 Mod 变化') }} {{ changes.length }}</h4>
              <p v-if="!report.before" class="mt-2 text-text-dim">{{ t('lab.noHistory','没有两份对应清单，无法判断当时的 Mod 变化。') }}</p>
              <button v-for="item in changes" :key="item.token+item.kind" class="row text-left" @click="pickChange(item)">
                {{ changeKind[item.kind] }} · {{ name(item.token) }} {{ item.old?.pos || '' }}→{{ item.pos || '' }}
              </button>
            </div>
          </div>
          <div class="flex flex-wrap items-center gap-2 text-xs">
            <span>{{ t('lab.caution','未出现不等于已修复。仅发送本页勾选的本次日志和变化摘要，可能产生模型费用。') }}</span>
            <button class="tag on ml-auto" :disabled="!chosen.length || busy" @click="analyze">{{ t('lab.ai','AI 分析选中变化') }} · {{ chosen.length }}</button>
          </div>
        </template>
      </template>
    </div>
  </CommonModalShell>
</template>
<script setup>
import {ref,computed,watch,onMounted} from 'vue'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import LogExcerpt from '../app-log/LogExcerpt.vue'
import {t} from '../../shared/i18n'
import {useAppStore} from '../../app/stores/appStore'
import {useProfileStore} from '../profiles/profileStore'
import {useModStore} from '../mod/stores/modStore'
import {trialPlan} from './trialPlan'
import {compareOrders} from './orderDiff'
const app=useAppStore(),mods=useModStore(),profile=useProfileStore()
const id=profile.currentProfileId, tab=ref(app.uiState.trialPane)
const busy=ref(false),error=ref(''),q=ref(''),picked=ref([]),merge=ref([]),info=ref({logs:[],runs:[]}),runId=ref('')
const pages={test:t('lab.test','独立试跑'),runs:t('lab.runs','验证记录'),log:t('lab.delta','比较两次启动')}
const outcomes={passed:t('lab.passed','问题未复现'),failed:t('lab.failed','仍有问题'),unknown:t('lab.unknown','待验证')}
const kinds={new:t('lab.new','新增'),persistent:t('lab.same','持续'),gone:t('lab.gone','本次未出现')}
const changeKind={add:t('lab.add','新增'),remove:t('lab.remove','移除'),source:t('lab.source','换源'),move:t('lab.move','移动'),update:t('lab.update','更新')}
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
const date=n=>new Date(n*1000).toLocaleString()
const close=()=>{app.uiState.trialPane=''}
const name=i=>mods.displayModName(i)||i
const base=computed(()=>mods.savedActiveIds)
const filtered=computed(()=>base.value.filter(i=>(name(i)+' '+i).toLowerCase().includes(q.value.toLowerCase())))
const protect=ids=>trialPlan(base.value,ids,mods.takeModById,mods.getModInterlockChain,profile.activeContext?.game_version)
const plan=computed(()=>protect(picked.value)), mergePlan=computed(()=>protect(merge.value))
const locked=computed(()=>busy.value || app.isLoading || app.isScanRunning || mods.activeLocked || id!==profile.currentProfileId)
const stale=computed(()=>!!info.value.draft && !same(info.value.draft.base,base.value))
const matches=computed(()=>!stale.value && same(info.value.draft?.ids,plan.value.ids))
const run=computed(()=>info.value.runs.find(r=>r.id===runId.value)||info.value.runs[0])
const removed=computed(()=>base.value.filter(i=>!run.value.ids.includes(i)))
function chooseRun(r){runId.value=r.id;merge.value=[]}
async function call(action,data){
  const r=await window.pywebview.api.diagnostics_lab(id,action,data)
  if(id!==profile.currentProfileId || r?.status!=='success')throw Error(r?.message||t('lab.error','无法读取排错数据'))
  return r.data
}
async function read(action='inspect',data={}){
  busy.value=true;error.value=''
  try{
    info.value=await call(action,data)
    if(action==='inspect')picked.value=info.value.draft&&!stale.value?base.value.filter(i=>!info.value.draft.ids.includes(i)):[...mods.selectedIds]
    if(action==='discard')picked.value=[]
    if(action==='draft')picked.value=[...plan.value.remove]
    if(action==='inspect' && tab.value==='log')resetLogs()
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
async function launch(){
  if(locked.value||!matches.value||mods.isDirty)return
  busy.value=true
  try{if(await app.launchGame(id,info.value.draft.token))close()}
  finally{busy.value=false}
}
async function apply(){
  if (!run.value?.trial||!same(base.value,run.value.base)||locked.value||mods.isDirty||mergePlan.value.protectedIds.size)return
  if(await mods.changeModsActive(mergePlan.value.remove,false))close()
}
const family=ref('Player.log'),old=ref(''),latest=ref(''),mode=ref('new'),query=ref(''),report=ref(null),chosen=ref([]),page=ref(1),generation=ref(0)
const logs=computed(()=>info.value.logs.filter(r=>r.original===family.value))
const changes=computed(()=>report.value?.before?[...compareOrders(report.value.before,report.value.after),...report.value.updated.map(token=>({kind:'update',token}))]:[])
function resetLogs(){
  latest.value=logs.value[0]?.name||''
  old.value=logs.value[1]?.name||''
  report.value=null
}
function inspectLog(key){
  const item=info.value.logs.find(l=>l.name===key)
  if(!item)return
  tab.value='log';family.value=item.original;latest.value=key
  old.value=logs.value[logs.value.indexOf(item)+1]?.name||''
}
function pickChange(item){
  if(base.value.includes(item.token)){picked.value=[item.token];tab.value='test'}
}
async function compare(p){
  const ticket=++generation.value
  busy.value=true;error.value='';chosen.value=[]
  try{
    const r=await call('delta',{old:old.value,new:latest.value,mode:mode.value,query:query.value,page:p})
    if(ticket===generation.value){report.value=r;page.value=p}
  }catch(e){report.value=null;error.value=e.message}
  finally{busy.value=false}
}
function analyze(){
  const rows=report.value.rows.filter(r=>r.new && chosen.value.includes(r.key))
  if(!rows.length)return
  const logs=rows.map(r=>({id:'delta-'+r.line,raw_lines:[r.line],message:r.message,level:r.level,count:r.new}))
  const question='请核对两次启动的变化，按问题列出证据与验证方法，不要把相关性当成原因。'+
    JSON.stringify({previous:old.value,current:latest.value,changes:changes.value.slice(0,60),issues:rows.map(r=>[r.line,r.old,r.new,r.frame])})
  app.uiState.gameLogTarget={filename:latest.value,line:rows[0].line,delta:{logs,question,filename:latest.value}}
  app.uiState.showLogDrawer=true
  close()
}
watch(family,resetLogs,{flush:'sync'})
watch([old,latest],()=>{generation.value++;report.value=null;chosen.value=[]},{flush:'sync'})
watch(tab,v=>{if(v==='log'&&!latest.value)resetLogs()})
watch(()=>profile.currentProfileId,close)
onMounted(()=>read())
</script>
<style scoped>
@reference "../../app/styles/style.css";
.tag{ @apply rounded-lg bg-bg-overlay/10 px-3 py-2 text-xs hover:text-accent-primary disabled:opacity-40; }
.on{ @apply bg-accent-primary/15 text-accent-primary; }
.input{ @apply rounded-lg bg-bg-inset p-2 text-xs text-text-main; }
.scroll{ @apply min-h-0 overflow-auto rounded-xl border border-border-base/10 bg-bg-inset/50; }
.row{ @apply flex items-center gap-2 border-b border-border-base/10 p-2 hover:bg-bg-overlay/5; }
</style>
