<template>
  <section data-runtime-issues class="space-y-1">
    <header class="flex flex-wrap items-center gap-x-2 gap-y-1 text-[.7rem] font-bold">
      <button type="button" class="heading" data-runtime-current :aria-pressed="!history"
        :disabled="!current.length" :title="hint" @click="past=false">
        <Activity class="size-3.5"/>{{ t('runtimeIssues.title','运行问题') }} {{ current.length }}
      </button>
      <button v-if="archived.length" type="button" data-runtime-history class="heading"
        :aria-pressed="history" :disabled="!current.length" @click="past=true">
        {{ t('runtimeIssues.history','历史') }} {{ archived.length }}
      </button>
      <button type="button" class="ml-auto flex items-center gap-1 font-medium text-accent-primary hover:underline"
        data-runtime-graph @click="open(visible[0])"><Workflow class="size-3.5"/>{{ t('graph.title','排查图谱') }}</button>
    </header>
    <div :key="String(history)" data-runtime-scroll :class="['records custom-scrollbar',{'is-history':history}]"
      :tabindex="visible.length>3?0:undefined" :aria-label="hint">
      <div v-for="row in visible" :key="row.report+':'+row.line+':'+row.peer?.pid"
        :data-runtime-row="row.line" :data-runtime-state="row.status" class="slot">
        <div class="item" :class="row.score>=80?'severe':row.score>=60?'high':'direct'">
          <button class="content" type="button" :title="tooltip(row)" @click="open(row)" data-runtime-open>
            <span class="score">{{ row.score }}</span>
            <span class="min-w-0 flex-1">
              <span class="flex min-w-0 items-center gap-1.5 leading-tight">
                <b class="category shrink-0">{{ labels[row.kind] }}</b>
                <span v-if="row.peer" class="truncate font-medium text-text-main">{{ name(row) }}</span>
                <span v-else class="truncate text-text-soft">{{ name(row) }}</span>
              </span>
              <span class="mt-1 flex items-center gap-1.5 text-[.68rem] leading-tight text-text-dim">
                <span v-if="note(row)" class="shrink-0 text-text-soft">{{ note(row) }}</span>
                <span class="truncate">{{ row.title }}</span>
              </span>
            </span>
          </button>
          <ModRelationStatus :enabled="row.enabled"/>
          <button v-if="row.locate" type="button" data-runtime-locate :aria-label="locate" :title="locate"
            class="shrink-0 text-text-soft hover:text-accent-primary" @click="mods.revealModReference(row.peer.pid)">
            <Crosshair class="size-4"/>
          </button>
        </div>
      </div>
    </div>
  </section>
</template>

<script setup>
import { computed, ref } from 'vue'
import { Activity, Crosshair, Workflow } from 'lucide-vue-next'
import { t } from '../../shared/i18n'
import { useAppStore } from '../../app/stores/appStore'
import { useModStore } from './stores/modStore'
import ModRelationStatus from './ModRelationStatus.vue'

const props=defineProps({rows:{type:Array,required:true}})
const app=useAppStore(), mods=useModStore()
const past=ref(false)
const current=computed(()=>props.rows.filter(row=>!row.history))
const archived=computed(()=>props.rows.filter(row=>row.history))
const history=computed(()=>!current.value.length || (past.value && !!archived.value.length))
const visible=computed(()=>history.value ? archived.value : current.value)
const hint=t('runtimeIssues.hint','按建议暂停分排列。仅列出同次启动可核对的高分问题，45–59 分须有直接依据。已启用状态跟随当前清单。')
const labels={
  conflict:t('runtimeIssues.pair','运行冲突'),
  self:t('runtimeIssues.self','自身异常'),
  related:t('runtimeIssues.related','疑似关联'),
}
const locate=t('tooltip.mod_details.locate_mod', '定位Mod位置')
const note=row=>{
  if(row.status==='clear') return t('runtimeIssues.clear','复测未见')
  if(row.status==='changed') return t('runtimeIssues.changed','副本有变 · 待复核')
  if(row.status==='unverified' || row.status==='review') return t('runtimeIssues.review','待复核')
  return row.history ? t('runtimeIssues.history','历史') : ''
}
function name(row) {
  const member=row.peer||row.members[0]
  return mods.hasRealModById(member.pid) ? mods.displayModName(member.pid) : member.name
}
function tooltip(row) {
  const basis=row.source==='log'?t('runtimeIssues.logged','游戏日志中的加载名单'):t('runtimeIssues.snapshot','同一次启动的清单，未取得完整加载名单')
  const time=new Date(row.date*1000).toLocaleString()
  return [
    name(row)+' · '+labels[row.kind]+' · '+t('graph.score','建议暂停分')+' '+row.score,
    row.title, time+' · '+basis,
    (row.line?'#'+row.line:t('graph.exit','本次游戏已崩溃退出'))+' · '+t('graph.repeats','重复 {n} 次',{n:row.repeats}),
    row.evidence, row.status==='absent'?t('runtimeIssues.absent','最近一次启动未包含全部相关 Mod。'):'',
    hint,
  ].filter(Boolean).join('\n')
}
function open(row) {
  if (row) app.uiState.diagnosisPane={id:row.report, line:row.line}
}
</script>

<style scoped>
@reference "../../app/styles/style.css";
.heading { @apply inline-flex items-center gap-1 text-text-dim hover:text-text-main; }
.heading[aria-pressed=true] { @apply text-accent-primary; }
.records {
  --row-height:3.35rem;
  max-height:calc(3 * var(--row-height));
  overflow-y:auto;
  scroll-snap-type:y proximity;
}
.slot { height:var(--row-height); padding-bottom:.22rem; scroll-snap-align:start; }
.item { @apply flex h-full items-center gap-2 rounded-md border-l-2 bg-bg-deep/95 px-1.5 text-xs;
  border-color:var(--tone); }
.direct { --tone:var(--color-accent-warn); }
.high { --tone:var(--color-accent-warning); }
.severe { --tone:var(--color-accent-danger); }
.is-history .item { --tone:var(--color-text-dim); }
.content { @apply flex min-w-0 flex-1 items-center gap-2 rounded-sm text-left hover:brightness-125; }
.category,.score { color:var(--tone); }
.score { @apply min-w-7 shrink-0 rounded py-1 text-center font-bold tabular-nums;
  background:color-mix(in srgb, var(--tone) 12%, transparent); }
button:focus-visible,.records:focus-visible { @apply outline-2 -outline-offset-2 outline-accent-primary; }
</style>
