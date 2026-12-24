<template>
  <section data-graph-preview class="preview">
    <header data-diagnostic-outcome>
      <Workflow class="size-4 shrink-0"/><span class="min-w-0 truncate text-sm" :class="fatal?'red':'text-text-main'">{{ outcome }}</span>
      <span v-if="fatal?.crash_time" class="ml-auto shrink-0 font-mono font-normal text-text-soft">{{ fatal.crash_time.slice(-8) }}</span>
    </header>
    <p v-if="lead" data-diagnostic-lead class="mb-2 select-text text-[.81rem] leading-5 text-text-main [overflow-wrap:anywhere]">{{ lead }}</p>
    <details v-if="flood.length" data-log-flood class="mb-2 rounded-lg bg-bg-overlay/5 px-2 py-1.5 text-xs leading-5 text-text-soft">
      <summary class="cursor-pointer font-medium text-accent-primary">{{ t('graph.flood','日志反复弹出？临时关闭方法') }}</summary>
      <p class="mt-1">{{ flood.join(' · ') }}</p>
      <p>{{ t('graph.autoOpen','在游戏日志窗口点「Auto-open is ON」切到 OFF，再按 Esc。只关本次自动弹窗，仍会记录日志。') }}</p>
    </details>
    <div class="mb-1.5 flex items-center justify-between gap-1 text-[.69rem] text-text-soft">
      <b>{{ t('graph.reviewSummary','关联 {m} 个 Mod · 建议先试停 {n} 个',{n:firstPlan.tokens.length,m:graph.mods.length}) }}</b>
      <span v-if="rows.length">{{ t('graph.score','建议暂停分') }}</span>
    </div>
    <LogIssueCards v-if="rows.length" :summary="expanded?rows:rows.slice(0,6)" :report-id="report.id"
      @focus="pid=>emit('expand','m:'+pid)" @changed="(kind,ids)=>emit('changed',kind,ids)" @located="emit('located')"/>
    <button v-if="rows.length>6" class="mt-2 w-full text-accent-primary" data-more-mods @click="expanded=!expanded">
      {{ expanded?t('graph.foldMods','收起 Mod 列表'):t('graph.showMods','展开其余 {n} 个 Mod',{n:rows.length-6}) }}
    </button>
    <p v-if="!rows.length" class="rounded-md bg-bg-overlay/5 p-2 text-text-soft">{{ t('graph.noOwner','没有可核对的 Mod 来源，请先看对应的错误记录。') }}</p>
    <details v-if="view.mods.length" class="mt-2" data-mini-graph>
    <summary class="mb-1.5 cursor-pointer text-[.7rem] text-text-soft">{{ t('graph.connections','查看主要问题的关联线') }}</summary>
    <div class="items">
      <button v-for="m in view.mods" :key="m.pid" :title="m.name" :class="m.level==='ERROR'?'red':'yellow'"
        @click="emit('expand','m:'+m.pid)">
        <b>{{ m.name }}</b>
        <span v-if="m.score!=null">{{ m.selected?t('graph.try','建议试停'):t('graph.score','建议暂停分') }} {{ m.score }}</span>
        <span v-else>{{ t('graph.unknown','待核对') }}</span>
      </button>
    </div>
    <svg v-if="view.paths.length" class="w-full text-text-dim" height="28" viewBox="0 0 300 28" preserveAspectRatio="none" aria-hidden="true">
      <path v-for="path in view.paths" :key="path" :d="path" fill="none" stroke="currentColor" stroke-width="1.5"/>
    </svg>
    <div class="items">
      <button v-for="p in view.issues" :key="p.line" :title="p.title" @click="emit('expand','i:'+p.line)" class="problem">
        <b :class="p.level==='ERROR'?'red':'yellow'">{{ p.title }}</b>
        <span>{{ evidenceLabel(p) }}<template v-if="p.count>1"> · ×{{ p.count.toLocaleString() }}</template></span>
      </button>
    </div>
    </details>
    <button v-if="view.priority" class="advice" data-graph-plan @click="emit('expand','plan')">
      <FlaskConical class="size-3.5 shrink-0"/><span class="truncate">{{ planLabel }} · {{ firstPlan.tokens.length }} {{ t('graph.items','项') }}</span><ChevronRight class="size-3.5"/>
    </button>
    <p v-else class="mt-2 text-center text-text-dim">{{ !report.id?t('graph.readOnly','证据未归档，仅显示线索'):t('graph.hold','暂不建议试停') }}</p>
    <footer>
      <span class="truncate">{{ t('graph.lines','{n} 组日志证据',{n:graph.problems.reduce((v,p)=>v+1+(p.child_count||0),0)}) }}<template v-if="report.totals?.omitted"> · {{ t('graph.partial','已筛选') }}</template></span>
      <button type="button" data-expand-graph class="flex shrink-0 items-center gap-1 font-bold text-accent-special" @click="emit('expand','')">
        {{ t('graph.expand','展开图谱') }} <ArrowUpRight class="size-4"/>
      </button>
    </footer>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'
import { Workflow, FlaskConical, ChevronRight, ArrowUpRight } from 'lucide-vue-next'
import { t } from '../../shared/i18n'
import { evidenceLabel,graphPreview } from './logGraph'
import { blockers,effects } from './graphLabels'
import LogIssueCards from '../ai/LogIssueCards.vue'
const props=defineProps({report:{type:Object,required:true}})
const emit=defineEmits(['expand','located','changed'])
const expanded=ref(false)
const graph=computed(()=>props.report.graph)
const flood=computed(()=>{
  const counts=graph.value.repeated||{}
  if(!Object.values(counts).some(n=>n>=30))return []
  return [
    counts.menu_art && t('graph.menuCount','菜单背景 {n} 次',{n:counts.menu_art.toLocaleString()}),
    counts.screenshot_key && t('graph.keyCount','截图按键 {n} 次',{n:counts.screenshot_key.toLocaleString()}),
    counts.toolbar && t('graph.drawCount','调试按钮 {n} 次',{n:counts.toolbar.toLocaleString()}),
  ].filter(Boolean)
})
const view=computed(()=>graphPreview(graph.value))
const fatal=computed(()=>graph.value.problems.find(p=>p.effect==='fatal_exit'))
const failed=computed(()=>graph.value.problems.find(p=>p.effect==='recovery_failed'))
const firstPlan=computed(()=>fatal.value&&graph.value.priority?.covered?.includes(fatal.value.line)?graph.value.priority:graph.value.plan)
const planLabel=computed(()=>firstPlan.value.exact?t('graph.minimum','最小停用方案'):t('graph.approx','精简停用方案 · 近似'))
const outcome=computed(()=>effects()[fatal.value?.effect||failed.value?.effect||view.value.first?.effect] || t('graph.diagnosis','排查结果'))
const lead=computed(()=>{
  const m=view.value.priority
  if(!m)return blockers()[graph.value.plan.unavailable] || t('graph.hold','暂不建议试停')
  if(fatal.value&&m.line===fatal.value.line)
    return t('graph.firstTest','先单独试停 {name}。若不再闪退但仍进不了主菜单，再查加载错误。',{name:m.name})
  if(graph.value.problems.some(p=>p.line===m.line&&p.event==='recipe_parent')){
    const info=props.report.issues?.find(i=>i.target_line===m.line)?.recipe
    if(info?.provider?.name)return t('graph.firstRecipe','先试停 {name}。它引用的 {provider} 未启用，{n} 项配方缺少定义。复测能否进入主菜单。',{name:m.name,provider:info.provider.name,n:info.count})
  }
  return t('graph.firstPause','先试停 {name}',{name:m.name})
})
const rows=computed(()=>{
  const labels=blockers(), events=new Map(graph.value.problems.map(p=>[p.line,p]))
  const list=graph.value.mods.map(m=>{
    const problem=events.get(m.line)||{}
    const lead=m.selected && m.pid===view.value.priority?.pid
    const next=m.selected && !lead
    const role=m.links.find(l=>l.line===m.line)?.role
    const inactive=m.blocked==='inactive'
    const badge=lead?t('graph.pauseFirst','先试停'):
      next?(firstPlan.value===graph.value.plan?t('graph.try','建议试停'):t('graph.pauseLater','再复测')):
      inactive?t('graph.notActive','未启用'):t('graph.retain','保留')
    let note=m.why||labels[m.blocked]||problem.title||t('graph.unknown','待核对')
    if(problem.effect==='fatal_exit')note=m.weight===90?
      t('graph.crashSource','崩溃发生在它的文件中，调用位置也吻合。'):t('graph.caller','参与了加载，暂时没有直接致错证据。')
    else if(problem.event==='recipe_parent')note=role==='dependency'?
      t('graph.recipeSource','提供缺失的配方定义，需核对版本。'):t('graph.recipeAddon','扩展缺少前置，可能影响配方生成。')
    else if(problem.event==='mods_reset')note=t('graph.resetTrace','出现在首次加载失败的调用中，原因待查。')
    else if(problem.event==='patch_failure')note=t('graph.patchTrace','补丁未生效，尚无证据表明它阻止了启动。')
    else if(problem.symptom==='menu_art')note=t('graph.menuTrace','本地有背景图，重置后才读取失败。')
    else if(problem.event==='after_reset')note=t('graph.afterTrace','加载失败后才报错，先处理前面的错误。')
    else if(problem.event==='recovery_exception')note=t('graph.retryTrace','重试时出错，无法据此判定首次失败的原因。')
    else if(!m.selected&&role==='observer')note=t('graph.reporter','负责记录错误，先保留。')
    else if(!m.selected&&m.blocked==='reference'&&!m.why)note=t('graph.mention','出现在日志或调用栈中，尚不能确认由它引起。')
    if(!m.selected&&['keep','review','protected','dependency','linked','changed','unverified','duplicate'].includes(m.blocked)&&m.weight>=60)note=labels[m.blocked]
    const title=[m.name,m.pid,note].join(' · ')
    const stage=['fatal_exit','mods_reset','recovery_exception','after_reset'].indexOf(problem.event)
    return {pid:m.pid,name:m.name,title,lead,next,badge,score:m.score,inactive,note,
      tone:m.level==='ERROR'?'text-red-400':'text-yellow-300',rank:lead?0:next?1:role==='dependency'&&inactive?2:stage>=0?3+stage:7}
  })
  return list.sort((a,b)=>a.rank-b.rank)
})
</script>

<style scoped>
@reference "../../app/styles/style.css";
.preview { @apply mb-2 min-w-0 overflow-hidden rounded-xl border border-accent-special/35 bg-bg-inset/65 p-3 text-xs; }
header,footer { @apply flex items-center gap-1.5; }
header { @apply mb-2.5 font-bold text-accent-special; }
footer { @apply -mx-3 -mb-3 mt-2.5 justify-between border-t border-border-base/10 bg-bg-overlay/5 px-3 py-2 text-text-dim; }
.items { @apply flex justify-center gap-1.5; }
.items button { @apply flex min-w-0 flex-1 flex-col items-center gap-1 rounded-lg bg-accent-primary/10 px-2 py-2 hover:bg-accent-primary/20; }
.items button:nth-child(even) { @apply bg-accent-special/10 hover:bg-accent-special/20; }
.items button.problem { @apply bg-bg-overlay/5 hover:bg-bg-overlay/10; }
.items b,.items span { @apply max-w-full truncate; }
.items span { @apply text-[.68rem] text-text-soft; }
.advice { @apply mx-auto mt-2.5 flex max-w-full items-center gap-1 text-accent-primary hover:underline; }
.red { @apply text-red-400; }
.yellow { @apply text-yellow-300; }
</style>
