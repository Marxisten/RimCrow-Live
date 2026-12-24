<template>
  <section data-diagnosis-graph ref="surface" class="graph-view">
    <MinimumTrial v-if="showPlan" :report="report" @refreshed="g=>verified=g" @close="showPlan=false" @review="openLab"
      @focus="id=>{showPlan=false;select(id,true)}" @saved="emit('saved')"/>
    <template v-else>
      <div class="headline">
        <div class="min-w-0 flex-1">
          <div class="flex items-center gap-1.5 text-xs">
            <span class="flex shrink-0 items-center gap-1 font-bold text-accent-special">
              <Sparkles class="size-4"/>{{ aiChoice?t('graph.ai','AI 试停建议'):t('graph.advice','排查建议') }}
            </span>
            <button v-if="lead" class="flex min-w-0 items-center gap-1.5 font-bold" data-graph-lead @click="select('m:'+lead.pid,true)">
              <span class="truncate text-sm text-text-main hover:underline">{{ t('graph.firstPause','先试停 {name}',{name:lead.name}) }}</span>
              <span v-if="lead.score!=null" class="shrink-0 rounded bg-accent-primary/10 px-1.5 py-0.5 text-accent-primary">{{ t('graph.points','{n} 分',{n:lead.score}) }}</span>
            </button>
            <strong v-else class="truncate text-text-main">{{ t('graph.hold','暂不建议试停') }}</strong>
          </div>
          <p class="mt-1 line-clamp-2 break-words text-xs leading-5 text-text-soft" :title="reason">{{ reason }}</p>
        </div>
        <div class="flex shrink-0 flex-wrap items-center gap-2">
          <button class="tool" data-graph-score :aria-pressed="scores" @click="scores=!scores"><Info/>{{ t('graph.formula','评分依据') }}</button>
          <button class="tool accent" data-graph-minimum :disabled="!report.id" @click="showPlan=true">
        <FlaskConical/>{{ defaultPlan.exact?t('graph.minimum','最小停用方案'):t('graph.approx','精简停用方案 · 近似') }}
        <b>{{ defaultPlan.tokens.length }}</b>
          </button>
        </div>
      </div>
      <aside v-if="scores" class="explainer">
        <p>{{ t('graph.rules1','每个 Mod 只取证据最强、影响最大的一条路径。启动、读档或地图失败计 100，核心玩法异常计 80，局部功能异常计 50，图标或贴图问题计 10。') }}</p>
        <p>{{ t('graph.rules2','直接证据乘 0.9，间接证据乘 0.6，仅被提及乘 0.2。重复次数不加分。分值表示试停优先级，不代表致错概率。没有明确影响时显示「—」。') }}</p>
        <p v-if="report.totals?.omitted">{{ t('graph.omitted','本次报告未纳入 {n} 组日志。可在原文勾选其他行再分析。',{n:report.totals.omitted}) }}</p>
      </aside>
      <NetworkBoard :net="net" ref="board" :focus="focusId" @select="select" @menu="menu" @line="line=>nextTick(()=>{if(selected?.events.some(e=>e.line===line))chosenLine=line})"/>
      <div class="inspector" :class="{expanded:details}" data-graph-detail>
        <template v-if="selected">
          <div class="flex flex-wrap items-center gap-2">
            <b class="min-w-0 flex-1 truncate text-sm" :title="title">{{ title }}</b>
            <button v-if="selected.kind==='mod' && report.id" class="tool" data-graph-mod-menu @click="menu($event,selected)">
              <Ellipsis/>{{ t('ui.log_issue.actions','更多操作') }}
            </button>
            <button v-if="selected.events.length" class="tool" data-graph-evidence :aria-expanded="details" @click="details=!details">
              <FileSearch/>{{ details?t('graph.collapse','收起依据'):t('graph.evidence','查看依据') }}
            </button>
            <button v-if="canQuote && selected.events.length" class="tool accent" data-graph-ask @click="quote"><MessageCirclePlus/>{{ t('graph.ask','追问此处') }}</button>
          </div>
          <p class="mt-1.5 select-text text-xs leading-5 text-text-soft" :class="{'line-clamp-2':!details}" :title="summary">{{ summary }}</p>
          <div class="mt-1.5 flex flex-wrap items-center gap-1.5 text-[.7rem] text-text-soft">
            <span v-if="selected.kind==='mod' && selected.score!=null" data-graph-formula class="rounded bg-accent-primary/10 px-1.5 py-0.5 font-semibold text-accent-primary">
              {{ t('graph.score','建议暂停分') }} {{ selected.score }} = {{ selected.impact }} × {{ selected.weight/100 }}
            </span>
            <span v-if="selected.kind==='mod' && selected.blocked" class="text-accent-warn">{{ reasons[selected.blocked] }}</span>
            <button v-for="row in selected.events.slice(0,4)" :key="row.line"
              @click="chooseLine(row.line)" class="rounded bg-bg-overlay/5 px-1.5 py-0.5 font-mono text-accent-primary hover:underline"
              :class="{'ring-1 ring-accent-primary/60':details&&entry?.line===row.line}">{{ evidenceLabel(row) }}</button>
            <button v-if="selected.events.length>4" class="text-text-dim" @click="details=true">+{{ selected.events.length-4 }}</button>
            <span v-if="report.totals?.omitted" class="ml-auto text-text-dim">{{ t('graph.notShown','另有 {n} 组未纳入',{n:report.totals.omitted}) }}</span>
          </div>
          <div v-if="details && entry" class="mt-2.5 space-y-2 text-xs">
            <select v-if="selected.events.length>1" v-model.number="chosenLine" data-graph-lines class="w-full rounded-md bg-bg-inset px-2 py-1.5">
              <option v-for="e in selected.events" :key="e.line" :value="e.line">{{ evidenceLabel(e) }} · {{ e.title }} ×{{ e.count }}</option>
            </select>
            <p v-if="selected.total>selected.events.length" class="text-accent-warn">{{ t('graph.sample','本组共 {n} 条，保留 {m} 条代表日志。',{n:selected.total,m:selected.events.length}) }}</p>
            <p v-if="currentLink?.advice" data-graph-ai class="text-text-soft">
              <b class="text-accent-special">AI · {{ advice[currentLink.advice] }}</b> {{ currentLink.why }}
            </p>
            <p v-if="currentLink?.advice==='pause'&&!selected.selected" class="text-accent-warn">{{ t('graph.notSelected','该条 AI 建议未纳入当前方案。请以依赖检查和整体覆盖结果为准。') }}</p>
            <p v-if="currentLink?.evidence==='mention'" class="text-text-dim">{{ t('graph.mention','出现在日志或调用栈中，尚不能确认由它引起。') }}</p>
            <p v-if="selected.kind==='child'||entry.related?.length" class="text-accent-warn">{{ t('graph.hypothesis','虚线为待验证的联系，不能单凭出现先后判断因果。') }}</p>
            <pre class="select-text whitespace-pre-wrap break-all rounded-md bg-bg-inset p-2 font-mono leading-5 text-text-soft">{{ entry.evidence }}</pre>
            <pre v-if="entry.stack" class="select-text whitespace-pre-wrap break-all rounded-md bg-bg-inset p-2 font-mono leading-5 text-text-soft">{{ entry.stack }}</pre>
            <LogExcerpt v-if="report.id && selected.kind==='child'" :filename="report.filename" :report-id="report.id" :line="entry.line" :reference="entry.ref"/>
          </div>
          <div v-show="details" v-if="card && report.id" class="mt-2">
            <LogIssueCards ref="actions" :issues="[card]" :report-id="report.id" :filename="report.filename"
              @changed="(kind,ids)=>emit('changed',kind,ids)" @located="emit('located')"/>
          </div>
        </template>
        <p v-else class="text-xs leading-5 text-text-soft">{{ t('graph.highlightHint','已高亮关联多个问题的节点。点选节点可查看它的上下游和证据。') }}</p>
      </div>
    </template>
  </section>
</template>

<script setup>
import { computed,ref,shallowRef,nextTick,watch,onMounted,onBeforeUnmount } from 'vue'
import { useContextMenuStore } from '../../shared/components/context-menu/contextMenuStore'
import { useConfirmStore } from '../../shared/components/modal/confirmStore'
import { Ellipsis, FileSearch, FlaskConical, Info, MessageCirclePlus, Sparkles } from 'lucide-vue-next'
import { t } from '../../shared/i18n'
import { useAppStore } from '../../app/stores/appStore'
import { useProfileStore } from '../profiles/profileStore'
import LogIssueCards from '../ai/LogIssueCards.vue'
import LogExcerpt from '../app-log/LogExcerpt.vue'
import MinimumTrial from './MinimumTrial.vue'
import NetworkBoard from './NetworkBoard.vue'
import { evidenceLabel,layoutNetwork, quoteEvidence } from './logGraph'
import { effects, blockers, adviceLabels } from './graphLabels'

const props=defineProps({report:{type:Object,required:true},focus:{type:String,default:''},canQuote:Boolean})
const emit=defineEmits(['quote','located','changed','saved'])
const app=useAppStore(),profile=useProfileStore()
const popup=useContextMenuStore(),confirm=useConfirmStore(),surface=ref(null)
function closeMenu(event){
  if(event.key==='Escape' && !confirm.isVisible && popup.show && surface.value?.getClientRects().length){
    event.stopPropagation()
    popup.close()
  }
}
onMounted(()=>window.addEventListener('keydown',closeMenu,true))
onBeforeUnmount(()=>window.removeEventListener('keydown',closeMenu,true))
const focusId=ref(props.focus==='plan'?'':props.focus),showPlan=ref(props.focus==='plan'&&!!props.report.id)
const scores=ref(false), details=ref(false),chosenLine=ref(0),board=ref(null),actions=ref(null)
const verified=shallowRef(null)
watch(()=>props.report,()=>{verified.value=null})
const graph=computed(()=>verified.value||props.report.graph),net=computed(()=>layoutNetwork(graph.value))
const targets=computed(()=>graph.value.mods.filter(m=>m.selected))
const defaultPlan=computed(()=>graph.value.problems.some(p=>p.effect==='fatal_exit'&&graph.value.priority?.covered?.includes(p.line))
  ?graph.value.priority:graph.value.plan)
const lead=computed(()=>targets.value[0])
const aiChoice=computed(()=>lead.value?.advice==='pause')
const labels=computed(effects), reasons=computed(blockers), advice=computed(adviceLabels)
const find=line=>graph.value.problems.find(p=>p.line===line)
const reason=computed(()=>reasons.value[graph.value.plan.unavailable] ||
  (aiChoice.value?lead.value.why:find(lead.value?.line)?.reason) ||
  graph.value.problems[0]?.reason || t('graph.inconclusive','证据不足'))
const selected=computed(()=>focusId.value==='shared'?null:net.value.ids.get(focusId.value)||
  net.value.ids.get('m:'+lead.value?.pid)||net.value.ids.get('i:'+graph.value.problems[0]?.line))
const entry=computed(()=>selected.value?.events.find(e=>e.line===chosenLine.value)||selected.value?.events[0])
const currentLink=computed(()=>selected.value?.links?.find(link=>link.line===entry.value?.line))
const card=computed(()=>props.report.issues?.find(c=>c.target_line===(selected.value?.parent||entry.value?.line)))
const title=computed(()=>selected.value?.kind==='effect'?labels.value[selected.value.effect]:
  selected.value?.selected?t('graph.why','为什么试停 {name}？',{name:selected.value.name}):selected.value?.title)
const summary=computed(()=>{
  const n=selected.value
  if(!n)return ''
  if(n.kind==='mod') {
    const why=currentLink.value?.why
    if(why && (n.selected||currentLink.value?.advice!=='pause')) return why
    return reasons.value[n.blocked]||entry.value?.reason||entry.value?.evidence
  }
  if(n.kind==='child')return t('graph.cascade','与 #{line} 可能有关。需对照首条异常复测。',{line:n.parent})
  return n.reason||entry.value?.title||entry.value?.evidence
})
watch(selected,n=>{
  chosenLine.value=n?.line||0
  details.value=!!n && n.kind==='issue' && props.focus===n.id
},{immediate:true})
function chooseLine(line){chosenLine.value=line;details.value=true}
function select(id,pan=false){
  focusId.value=id
  if(pan)nextTick(()=>board.value?.reveal(id,true))
}
function quote(){emit('quote',quoteEvidence(selected.value,props.report.filename,details.value?entry.value:null))}
async function menu(event,node){
  if(!props.report.id||props.report.profile!==profile.currentProfileId)return
  select(node.id)
  await nextTick()
  if(selected.value?.pid===node.pid)actions.value?.menuFor(event,node.pid)
}
async function openLab(){
  if(props.report.profile!==profile.currentProfileId)return
  app.uiState.diagnosisPane=null
  app.uiState.trialPane=''
  await nextTick()
  if(props.report.profile===profile.currentProfileId)app.uiState.trialPane='test'
}
</script>

<style scoped>
@reference "../../app/styles/style.css";
.graph-view { @apply relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-bg-surface text-text-main;
  container-type:inline-size; }
.headline { @apply flex shrink-0 items-center justify-between gap-3 border-y border-border-base/10 bg-accent-special/5 px-4 py-2.5; }
.tool { @apply inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-border-base/15 bg-bg-inset/35 px-2.5 py-1.5 text-xs font-semibold text-text-soft hover:bg-bg-overlay/10 disabled:opacity-40; }
.tool :deep(svg) { @apply size-3.5; }
.tool.accent,.tool[aria-pressed=true] { @apply border-accent-special/35 bg-accent-special/10 text-accent-special hover:bg-accent-special/20; }
.explainer { @apply absolute right-3 top-16 z-20 max-h-[50%] w-[min(94%,31rem)] space-y-2 overflow-y-auto rounded-xl border border-border-base/20 bg-bg-surface p-4 text-xs leading-5 text-text-soft shadow-xl; }
.inspector { @apply shrink-0 overflow-auto border-t border-border-base/15 bg-bg-surface px-4 py-2.5; max-height:31%; }
.inspector.expanded { max-height:54%; }
@container(max-width:655px){.headline{align-items:flex-start;flex-direction:column;gap:.35rem;padding:.55rem .75rem}.headline>div:first-child{width:100%;}.headline p{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.tool{padding:.32rem .45rem}.inspector{padding:.5rem .65rem}.explainer{top:6rem}}
</style>
