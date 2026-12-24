<template>
  <section data-minimum-trial class="flex min-h-0 flex-1 flex-col gap-3 bg-bg-inset/60 p-4 text-sm">
    <header class="flex items-center justify-between gap-2">
      <button class="flex shrink-0 items-center gap-1 text-xs font-semibold text-accent-primary" @click="emit('close')">
        <ArrowLeft class="size-4"/>{{ t('graph.back','返回图谱') }}</button>
      <b class="truncate">{{ plan.exact ? t('graph.minimum','最小停用方案') : t('graph.approx','精简停用方案 · 近似') }}</b>
    </header>
    <div v-if="checking" class="flex-1 p-4 text-text-soft" role="status">{{ t('graph.verifying','正在核对清单…') }}</div>
    <div v-else class="flex-1 space-y-3 overflow-y-auto pr-1">
      <div v-if="graph.priority" class="flex flex-wrap gap-2">
        <button class="scope" :disabled="busy" :aria-pressed="scope==='priority'" @click="scope='priority'">
          {{ crashFirst?t('graph.crashFirst','先排查崩溃'):t('graph.urgent','先排查严重问题') }} · {{ graph.priority.tokens.length }}
        </button>
        <button class="scope" :disabled="busy" :aria-pressed="scope==='plan'" @click="scope='plan'">
          {{ t('graph.allSafe','覆盖全部可验证问题') }} · {{ graph.plan.tokens.length }}
        </button>
      </div>
      <div class="rounded-xl border border-accent-primary/20 bg-accent-primary/5 p-3.5">
        <div class="flex flex-wrap items-center gap-x-4 gap-y-1 text-base font-bold">
          <span>{{ t('graph.pauseCount','暂时停用 {n} 项',{n:targets.length}) }}</span>
          <span class="text-accent-primary">{{ t('graph.branchCount','可验证 {done}/{total} 条线索',{done:plan.branches||0,total:plan.total||0}) }}</span>
          <span v-if="targets.length" class="ml-auto font-mono text-xs text-text-soft">{{ report.base.length }} → {{ report.base.length-targets.length }}</span>
        </div>
        <p class="mt-1.5 text-xs leading-5 text-text-soft">{{ t('graph.planHint','只从安全候选中选择。多个问题共用同一个 Mod 时仅试停一次，冲突双方只需试停一方。结果仍要通过同场景复测。') }}</p>
        <p v-if="plan.total && !plan.exact" class="mt-1 text-xs text-accent-warn">{{ t('graph.bound','交叉关系较多，已合并重复候选，未证明数量最少。') }}</p>
      </div>
      <p v-if="!targets.length" class="text-sm text-text-soft">{{ reasons[plan.unavailable]||t('graph.hold','暂不建议试停') }}</p>
      <button v-for="m in targets" :key="m.pid" class="row" @click="emit('focus','m:'+m.pid)">
        <span class="flex items-center gap-2 font-bold">
          <span :class="m.level==='ERROR'?'text-red-400':'text-yellow-300'" class="min-w-0 truncate">{{ m.name }}</span>
          <span v-if="m.score!=null" class="shrink-0 text-xs text-accent-primary">{{ t('graph.score','建议暂停分') }} {{ m.score }}</span>
          <ChevronRight class="ml-auto size-4 shrink-0"/>
        </span>
        <span class="my-1 block break-all font-mono text-xs text-text-dim">{{ m.token }} · {{ m.links.filter(l=>l.weight>=60).map(l=>source(l.line)).join(' / ') }}</span>
        <span class="text-xs text-text-soft">{{ m.advice==='pause'?'AI · '+m.why:findReason(m.line) }}</span>
      </button>
      <div v-if="targets.length && !blocker" data-trial-steps class="rounded-xl border border-border-base/10 bg-bg-overlay/5 p-3 text-xs leading-5 text-text-soft">
        <div class="flex gap-2"><FlaskConical class="mt-0.5 size-4 shrink-0 text-accent-primary"/>
          <b class="text-text-main">{{ retest }}</b>
        </div>
        <div class="ml-6 mt-1">{{ t('graph.control','用原清单再做一次对照。若一次停了多项，请逐项恢复，确认哪一项会让问题重现。') }}</div>
      </div>
      <details v-if="kept.length" class="rounded-xl border border-border-base/10 p-3">
        <summary class="cursor-pointer font-semibold">{{ t('graph.kept','保留的关联 Mod · {n}',{n:kept.length}) }}</summary>
        <button v-for="m in kept" :key="m.pid" class="item" @click="emit('focus','m:'+m.pid)">
          <span class="truncate">{{ m.name }}</span>
          <span class="ml-auto max-w-[65%] text-right text-text-dim">{{ reasons[m.blocked]||(m.lines.every(line=>plan.deferred?.includes(line))?t('graph.defer','稍后排查'):t('graph.enough','其他候选已覆盖')) }}</span>
        </button>
      </details>
      <details v-if="plan.deferred?.length" class="rounded-xl border border-border-base/10 p-3" open>
        <summary class="cursor-pointer font-semibold">{{ t('graph.deferred','稍后排查 · {n} 个问题',{n:plan.deferred.length}) }}</summary>
        <button v-for="line in plan.deferred" :key="line" class="item" @click="emit('focus','i:'+line)">
          {{ source(line) }} · {{ graph.problems.find(p=>p.line===line)?.title }}
        </button>
      </details>
      <details v-if="plan.skipped?.length" class="rounded-xl border border-border-base/10 p-3" :open="!targets.length">
        <summary class="cursor-pointer font-semibold">{{ t('graph.uncovered','需另行排查 · {n} 个问题',{n:plan.skipped.length}) }}</summary>
        <button class="item" v-for="s in plan.skipped" :key="s.line" @click="emit('focus','i:'+s.line)">
          <span class="min-w-0 truncate">{{ source(s.line) }} · {{ graph.problems.find(p=>p.line===s.line)?.title }}</span>
          <span class="ml-auto shrink-0 text-text-dim">{{ s.reason==='protected'?t('graph.noSafe','没有安全候选'):reasons[s.reason] }}</span>
        </button>
      </details>
    </div>
    <footer v-if="!checking" class="space-y-2 text-xs leading-5 text-text-soft">
      <p v-if="error || blocker" class="text-accent-warn" role="alert">{{ error||blocker }}</p>
      <p v-else-if="saved" data-minimum-saved class="text-accent-success">{{ t('diag.savedTest','已保存独立试跑清单。正式清单未改变，游戏尚未启动。') }}</p>
      <p v-else>{{ t('graph.isolated','仅保存独立清单，保留其余 Mod 及原顺序。到排错页确认后才会启动，建议使用测试存档。') }}</p>
      <button v-if="saved" data-minimum-review class="primary" @click="emit('review')">{{ t('diag.review','前往排错页确认启动') }}<ArrowRight class="size-4"/></button>
      <button v-else data-save-minimum class="primary" @click="save" :disabled="!!blocker||busy||!targets.length">
        <FlaskConical class="size-4"/>{{ busy?t('graph.verifying','正在核对清单…'):t('graph.saveTrial','保存独立试跑清单') }}
      </button>
    </footer>
  </section>
</template>
<script setup>
import { computed,onBeforeUnmount,onMounted,ref,shallowRef,watch } from 'vue'
import { ArrowRight, ArrowLeft, FlaskConical, ChevronRight } from 'lucide-vue-next'
import { useAppStore } from '../../app/stores/appStore'
import { useModStore } from '../mod/stores/modStore'
import { useProfileStore } from '../profiles/profileStore'
import { useConfirmStore } from '../../shared/components/modal/confirmStore'
import { trialPlan } from '../load-order/trialPlan'
import { t } from '../../shared/i18n'
import { blockers } from './graphLabels'
import { evidenceLabel } from './logGraph'

const props=defineProps({report:{type:Object,required:true}})
const emit=defineEmits(['close','review','focus','saved','refreshed'])
const app=useAppStore(), mods=useModStore(), profile=useProfileStore(), confirm=useConfirmStore()
const checked=shallowRef(null),checking=ref(true)
const graph=computed(()=>checked.value||props.report.graph)
const crashFirst=computed(()=>graph.value.problems.some(p=>p.effect==='fatal_exit'&&graph.value.priority?.covered?.includes(p.line)))
const scope=ref(crashFirst.value?'priority':'plan')
const source=line=>evidenceLabel(graph.value.problems.find(p=>p.line===line)||{line})
const plan=computed(()=>graph.value[scope.value] || graph.value.plan)
const retest=computed(()=>{
  const branch=graph.value.problems.find(p=>plan.value.covered?.includes(p.line))
  switch(branch?.effect){
    case 'fatal_exit':return t('graph.retestCrash','先看是否还会崩溃退出，再核对加载是否完成。若仍然重置 Mod，需另查启动失败的原因。')
    case 'map':return t('graph.retestMap','用相同地图种子、地点和设置重新生成地图，核对首条报错。')
    case 'save':return t('graph.retestSave','载入同一存档的测试副本，检查能否进入地图，不要覆盖正式存档。')
    case 'recipe':case 'recovery_failed':case 'load':case 'startup':return t('graph.retestStart','重新启动游戏，检查能否进入主菜单并保留启用列表。')
    default:return t('graph.retest','重复触发问题的操作，检查同一处报错是否仍然出现。')
  }
})
const targets=computed(()=>graph.value.mods.filter(m=>plan.value.tokens.includes(m.token)))
const kept=computed(()=>graph.value.mods.filter(m=>!plan.value.tokens.includes(m.token)))
const findReason=line=>graph.value.problems.find(p=>p.line===line)?.reason
const reasons=computed(blockers)
const error=ref(''),busy=ref(false),saved=ref(false)
watch(scope,()=>{saved.value=false;error.value=''})
const profileId=profile.currentProfileId
let disposed=false
onBeforeUnmount(()=>{disposed=true})
onMounted(async()=>{
  const r=props.report
  try {
    if(!r.id||r.profile!==profileId)return
    const response=await window.pywebview.api.diagnosis_reports(profileId,'read',{id:r.id})
    const current=response?.data
    if(disposed||profile.currentProfileId!==profileId)return
    if(response?.status!=='success'||current?.id!==r.id||current?.profile!==profileId||
       !current?.graph?.plan||JSON.stringify(current.base)!==JSON.stringify(r.base))throw Error()
    checked.value=current.graph
    if(!crashFirst.value && scope.value==='priority')scope.value='plan'
    emit('refreshed',current.graph)
  } catch {
    if(!disposed)checked.value={...r.graph,priority:null,
      mods:r.graph.mods.map(m=>({...m,selected:false,blocked:'inventory'})),
      plan:{tokens:[],unavailable:'inventory'}}
  } finally {checking.value=false}
})
const safe=computed(()=>trialPlan(props.report.base,plan.value.tokens,mods.takeModById,mods.getModInterlockChain,profile.activeContext?.game_version))
const blocker=computed(()=>{
  const r=props.report
  if(!r.id||plan.value.unavailable)return reasons.value[plan.value.unavailable]||reasons.value.unverified
  if(r.profile!==profile.currentProfileId||profileId!==profile.currentProfileId)return t('diag.changed','环境已切换，请重新打开诊断建议。')
  if(mods.activeLocked||app.isLoading||app.isScanRunning)return t('graph.busy','游戏运行、启动或扫描时无法保存试跑清单。')
  if(mods.isDirty)return t('graph.dirty','编辑区还有未保存的更改，请先处理后再试跑。')
  if(JSON.stringify(mods.savedActiveIds)!==JSON.stringify(r.base))return reasons.value.stale
  if(!plan.value.tokens.length)return ''
  if(safe.value.remove.length!==plan.value.tokens.length || safe.value.protectedIds.size)
    return t('graph.protection','有候选受到依赖或联动保护，请重新分析。')
  return ''
})
async function save(){
  if(disposed || busy.value || blocker.value || !targets.value.length)return
  const api=window.pywebview.api, report=props.report
  const snapshot=()=>JSON.stringify([props.report.id,mods.dataVersion,safe.value.ids])
  const before=snapshot()
  busy.value=true
  error.value=''
  try {
    const result=await api.diagnostics_lab(profileId,'inspect',{})
    if(disposed)return
    if(result?.status!=='success')throw Error(t('diag.readTrial','无法读取现有试跑清单'))
    const previous=result.data?.draft?.token
    if(previous&&!await confirm.confirmAction(t('diag.replace','替换试跑清单'),t('diag.existing','已有独立试跑清单，确认替换？正式清单保持不变。')))return
    if(disposed||blocker.value)return
    if(before!==snapshot())throw Error(reasons.value.stale)
    const response=await api.diagnosis_reports(profileId,'minimum_trial',{id:report.id,base:report.base,ids:safe.value.ids,previous,scope:scope.value})
    if(disposed || profile.currentProfileId!==profileId)return
    if(response?.status!=='success'||!response.data?.token)throw Error(response?.user_message||response?.message||reasons.value.stale)
    saved.value=true
    emit('saved')
  } catch(e){error.value=e.message||reasons.value.stale}
  finally{busy.value=false}
}
</script>
<style scoped>
@reference "../../app/styles/style.css";
.primary { @apply inline-flex items-center gap-1.5 rounded-lg bg-accent-primary px-4 py-2 font-bold text-on-accent-primary hover:brightness-110 disabled:opacity-40; }
.row { @apply block w-full rounded-xl border border-border-base/10 bg-bg-overlay/5 p-3 text-left hover:border-accent-primary/60; }
.item { @apply mt-2 flex w-full items-center gap-3 rounded-md px-2 py-1.5 text-left text-xs text-text-soft hover:bg-bg-overlay/5; }
.scope { @apply rounded-lg border border-border-base/20 px-3 py-2 text-xs font-semibold text-text-soft; }
.scope[aria-pressed="true"] { @apply border-accent-primary/50 bg-accent-primary/10 text-accent-primary; }
</style>
