<template>
  <div class="mx-1 space-y-1.5 py-1.5 text-xs" data-brief-toolbar>
    <div class="flex flex-wrap items-center gap-1.5">
      <span class="mr-auto inline-flex items-center gap-1 font-semibold text-accent-special">
        <Sparkles class="size-3.5" />{{ t('ui.brief.title', 'AI 简介') }}
      </span>
      <span v-if="jobs.libraryState === 'loading'" class="text-text-dim" data-library-loading>
        {{ t('ui.brief.loading_cache', '正在读取本地简介…') }}
      </span>
      <button v-else-if="jobs.libraryState === 'failed'" @click="jobs.hydrateLibrary()">
        {{ t('ui.brief.retry_cache', '重试读取本地简介') }}
      </button>
      <template v-else-if="!jobs.busy">
        <button v-if="canReadBrief(mod)" data-brief-scope="single" @click="jobs.review('single', mod)"
          :title="ready ? reviewHint : t('ui.brief.hint', '翻译简介并补齐中文标题，分别保存译文和冲突、关联信息。') + ' ' + languageHint">
          {{ ready ? t('ui.brief.review_single', '复核本项') : t('ui.brief.single', '本项') }}
        </button>
        <button v-if="jobs.selected.length > 1" data-brief-scope="selected" @click="jobs.review('selected')"
          :title="hasReadySelection ? reviewHint : languageHint">
          {{ hasReadySelection ? t('ui.brief.review_selected', '复核选中 {n}', {n: jobs.selected.length})
            : t('ui.brief.selected', '选中 {n}', { n: jobs.selected.length }) }}
        </button>
        <button data-brief-scope="all" @click="jobs.run('all')" :disabled="!jobs.overview.available"
          :title="t('ui.brief.all_hint', '覆盖启用和停用列表，补译缺失的中文标题，检查新增、更新或未完成的简介') + '。' + t('ui.localization.all_hint', '汉化关联仅审核新增或已变化的待确认项。')">
          {{ t('ui.brief.all', '全部') }}
        </button>
      </template>
      <template v-else>
        <span class="min-w-0 flex-1 truncate text-text-soft" data-brief-progress role="status">
          {{ progressLabel }} {{ jobs.phase === 'titles' ? titles.progress : jobs.phase === 'language' ? '' : jobs.progress }}
        </span>
        <button v-if="jobs.phase !== 'verify'" data-brief-stop :disabled="jobs.stopping" @click="jobs.stop">{{ jobs.stopping ? t('ui.brief.stopping', '停止中') : t('ui.brief.stop', '停止') }}</button>
      </template>
    </div>
    <div v-if="jobs.busy && jobs.phase !== 'verify' && jobs.progress && !jobs.stopping && !jobs.pauseReason" class="flex flex-wrap items-center gap-1.5" data-brief-queue>
      <span class="mr-auto text-text-soft tabular-nums">
        {{ t('ui.brief.queue_counts', '运行 {running} · 排队 {waiting}', { running: jobs.runningIds.size, waiting: jobs.queuedIds.size }) }}
      </span>
      <button v-if="jobs.selected.length>1" data-add-brief-selected :disabled="!jobs.canAppend.length" class="text-accent-primary disabled:opacity-40"
        :title="hasReadySelection ? reviewHint : undefined" @click="jobs.review('selected')">
        {{ jobs.canAppend.some(isReady) ? t('ui.brief.append_selected', '追加复核 {n}', {n:jobs.canAppend.length})
          : t('desk.append','追加选中 {n}',{n:jobs.canAppend.length}) }}
      </button>
      <button v-if="canReadBrief(mod)" type="button" data-brief-add
        class="inline-flex items-center gap-1 text-accent-primary"
        :disabled="!!itemStatus" :title="ready ? reviewHint : undefined" @click="jobs.review('single', mod)">
        <Plus v-if="!itemStatus" class="size-3.5" />
        {{ itemStatus || (ready ? t('ui.brief.enqueue_review', '加入复核') : t('ui.brief.enqueue', '加入队列')) }}
      </button>
    </div>
    <div v-if="!jobs.busy && jobs.libraryState === 'ready' && jobs.resumeCount" class="flex items-center gap-2" data-brief-saved>
      <button class="text-accent-primary" data-brief-resume @click="jobs.run('resume')">
        {{ t('ui.brief.resume', '继续上次任务（{n}）', { n: jobs.resumeCount }) }}
      </button>
      <button class="ml-auto text-text-dim" @click="jobs.discardQueue">{{ t('ui.brief.discard', '清除断点') }}</button>
    </div>
    <div v-if="jobs.journalError" class="text-accent-warn">{{ t('ui.brief.save_error', '断点暂不可用，已保存的译文仍可使用') }}</div>
    <div v-if="jobs.busy && jobs.progress || jobs.audit" data-brief-stats class="flex flex-wrap gap-x-2 gap-y-1 text-text-dim tabular-nums">
      <span v-if="jobs.busy">{{ t('ui.brief.parallel', '并发 {now}/{limit}', {now: jobs.stats.active, limit: jobs.stats.limit}) }}</span>
      <span v-if="jobs.busy && jobs.stats.eta !== null">{{ t('ui.brief.eta', '约剩 {time}', {time: eta}) }}</span>
      <span>{{ t('ui.brief.rate', '失败率 {rate}%', {rate: jobs.stats.rate}) }}</span>
      <span>{{ jobs.stats.estimated ? '≈' : '' }}{{ jobs.stats.tokens.toLocaleString() }} tokens</span>
      <span v-if="jobs.languageStats.total" data-language-progress
        :class="jobs.languageStats.failed ? 'text-accent-warn' : 'text-accent-primary'">
        {{ t('ui.localization.progress', '汉化关联 {done}/{total}', jobs.languageStats) }}
      </span>
    </div>
    <div v-if="mod && steps" data-brief-steps class="flex flex-wrap gap-1 text-[11px]">
      <span v-for="part in stepLabels" :key="part.key" class="inline-flex items-center gap-1 rounded px-1.5 py-0.5"
        :class="steps[part.key] ? 'bg-accent-success/10 text-accent-success' : 'bg-bg-deep text-text-dim'">
        <Check v-if="steps[part.key]" class="size-3" /><Circle v-else class="size-2.5" />
        {{ part.label }}
      </span>
      <span v-if="jobs.lookup(mod).previous_translation" data-brief-previous class="text-accent-warn">{{ t('ui.brief.previous_description', '旧版译文 · 待更新') }}</span>
      <span v-else-if="jobs.lookup(mod).updated && steps.translation" class="text-accent-warn">{{ t('ui.brief.reused', '原文未变 · 沿用译文') }}</span>
    </div>
    <details v-if="!jobs.busy && jobs.audit" data-brief-audit
      :open="jobs.audit.scope === 'all' || !jobs.audit.matches" class="rounded border border-border-base px-2 py-1 text-text-soft tabular-nums">
      <summary class="cursor-pointer" :class="jobs.audit.verified && jobs.audit.matches ? 'text-text-soft' : 'text-accent-warn'">
        <span v-if="jobs.audit.rechecks" :class="jobs.audit.reviewed < jobs.audit.rechecks ? 'text-accent-warn' : 'text-accent-success'">{{ t('ui.brief.review_count', '复核 {done}/{total}', {done:jobs.audit.reviewed, total:jobs.audit.rechecks}) }} · </span>
        {{ auditLabel }} · {{ t('ui.brief.audit_total', '总数 {before} → {after}', { before: jobs.audit.start.total, after: jobs.audit.end.total }) }}
      </summary>
      <div class="mt-1">
        {{ t('ui.brief.audit_counts', '已审 {from} → {to} · 未审 {pending} → {left}', {
          from: jobs.audit.start.ready, to: jobs.audit.end.ready, pending: jobs.audit.start.pending, left: jobs.audit.end.pending,
        }) }}
      </div>
      <div v-if="jobs.audit.previous && (jobs.audit.previous.titles || jobs.audit.previous.briefs || jobs.audit.previous.reused)"
        data-previous-summary class="mt-1" :class="jobs.audit.remaining.titles || jobs.audit.remaining.briefs ? 'text-accent-warn' : 'text-accent-success'">
        {{ t('ui.brief.previous_result', '待更新旧译 · 标题 {titles} → {titlesLeft} · 简介 {briefs} → {briefsLeft} · 沿用 {reused}', {
          ...jobs.audit.previous, titlesLeft: jobs.audit.remaining.titles, briefsLeft: jobs.audit.remaining.briefs,
        }) }}
      </div>
      <div v-if="jobs.audit.failed || jobs.audit.empty || jobs.audit.unstarted" class="text-accent-warn">
        {{ t('ui.brief.audit_pending', '失败 {failed} · 无简介 {empty} · 未处理 {waiting}', {
          failed: jobs.audit.failed, empty: jobs.audit.empty, waiting: jobs.audit.unstarted,
        }) }}
      </div>
      <div v-if="!jobs.audit.matches" class="text-accent-warn">
        {{ t('ui.brief.audit_diff', '新增 {added} · 移除 {removed} · 更新 {changed} · 状态不符 {mismatch}', jobs.audit) }}
      </div>
    </details>
    <div v-if="!jobs.busy && jobs.pauseReason" class="text-accent-warn" role="status">
      {{ t('ui.brief.paused', '任务已暂停') }} · {{ reason(jobs.pauseReason) }}
    </div>
    <div v-else-if="message" class="text-accent-warn" role="status">{{ message }}</div>
    <div v-if="!jobs.busy && problems.length" class="space-y-1.5">
      <div class="flex flex-wrap items-center gap-2">
        <button v-for="s in ['last','all']" :key="s" :class="scope===s?'text-accent-primary':'text-text-dim'" @click="scope=s;expanded=true">
          {{ s==='last'?t('desk.last','本轮'):t('desk.all','全库') }} {{ s==='last'?recent.length:problems.length }}
        </button>
        <select v-model="category" class="max-w-32 rounded bg-bg-inset px-2 py-1" @change="expanded=true">
          <option value="">{{ t('desk.causes','所有原因') }}</option>
          <option v-for="[k,n] in reasonCounts" :key="k" :value="k">{{ k }} · {{ n }}</option>
        </select>
      </div>
      <div class="flex items-center justify-between gap-1">
        <button type="button" data-brief-failure-toggle class="inline-flex items-center gap-1" :aria-expanded="expanded" @click="expanded = !expanded">
          <ChevronDown class="size-3.5" :class="{ 'rotate-180': expanded }" />
          {{ t('ui.brief.failed_items', '未完成 {n} 项', { n: visible.length }) }}
        </button>
        <button type="button" data-brief-retry :disabled="!visible.length" @click="jobs.run('retry',visible.filter(i=>!picked.length||picked.includes(i.path_hash)).map(i=>i.path_hash))">{{ picked.length?t('desk.retry','重试所选 {n}',{n:picked.length}):t('desk.retryGroup','重试此组') }}</button>
      </div>
      <div v-if="expanded" class="max-h-44 space-y-1 overflow-y-auto rounded bg-bg-deep/70 p-1">
        <div v-for="item in visible" :key="item.path_hash" class="flex items-center gap-2 p-1"
          :data-brief-failure="jobs.lookup(item).failure_reason || 'unknown'">
          <input type="checkbox" v-model="picked" :value="item.path_hash" :aria-label="mods.displayModName(item)"/>
          <span class="min-w-0 flex-1 truncate text-text-soft" :title="mods.displayModName(item)">{{ mods.displayModName(item) }}</span>
          <span class="max-w-[55%] text-right text-accent-warn">{{ jobs.lookup(item).state==='empty'?cause(item):failureMessage(jobs.lookup(item)) }}</span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Check, ChevronDown, Circle, Plus, Sparkles } from 'lucide-vue-next'
import { useModStore } from './stores/modStore'
import { t } from '../../shared/i18n.js'
import { useBriefStore } from './stores/briefStore'
import { useTitleStore } from './stores/titleStore'
import { canReadBrief } from './lib/briefInventory.js'

const props = defineProps({ mod: Object })
const jobs = useBriefStore()
const titles = useTitleStore()
const mods = useModStore()
const expanded = ref(false)
const picked = ref([]), scope=ref(jobs.lastRunIds?.size?'last':'all'), category=ref('')
const isReady = item => jobs.lookup(item).state === 'ready'
const ready = computed(() => isReady(props.mod))
const hasReadySelection = computed(() => jobs.selected.some(isReady))
const languageHint = computed(() => t('ui.localization.review_hint', '同时复核候选汉化包，手动指定的归属保持不变。'))
const reviewHint = computed(() => t('ui.brief.review_hint', '已完成项将重新调用 AI 检查冲突与关联，原文未变时保留译文。可能产生模型费用。') + ' ' + languageHint.value)
const problems=computed(()=>jobs.overview.problems)
const recent=computed(()=>problems.value.filter(i=>jobs.lastRunIds.has(i.path_hash)))
const scoped=computed(()=>scope.value==='last'?recent.value:problems.value)
function cause(i) {
  const b=jobs.lookup(i), kind=b.failure_reason
  if (b.state==='empty') return t('desk.empty','无简介')
  if (['network','timeout','disconnected','service'].includes(kind)) return t('desk.network','网络')
  if (['rate_limit','quota'].includes(kind)) return t('desk.rate','限流与额度')
  if (['auth','config','forbidden','model'].includes(kind)) return t('desk.auth','授权与配置')
  if (['language','review','length','invalid'].includes(kind)) return t('desk.parse','解析')
  return t('desk.other','其他')
}
const reasonCounts=computed(()=>scoped.value.reduce((m,i)=>m.set(cause(i),(m.get(cause(i))||0)+1),new Map()))
const visible=computed(()=>scoped.value.filter(i=>!category.value||cause(i)===category.value))
watch(()=>jobs.lastRunIds,()=>{scope.value='last';category.value='';picked.value=[]})
watch(scope,()=>{category.value='';picked.value=[]})
watch(visible,rows=>{const ids=new Set(rows.map(r=>r.path_hash)); picked.value=picked.value.filter(k=>ids.has(k))})
const eta = computed(() => Math.floor(jobs.stats.eta / 60) + 'm ' + (jobs.stats.eta % 60) + 's')
const steps = computed(() => jobs.lookup(props.mod).steps)
const stepLabels = computed(() => [
  {key:'translation',label:t('ui.brief.step_translation', '中文简介')},
  {key:'conflicts',label:t('ui.brief.step_conflicts', '冲突检查')},
  {key:'related',label:t('ui.brief.step_related', '关联检查')},
])
const auditLabel = computed(() => {
  if (!jobs.audit?.verified) return t('ui.brief.view_counts', '仅界面统计')
  return jobs.audit.matches ? t('ui.brief.audit_match', '本轮核对一致') : t('ui.brief.audit_mismatch', '本轮核对有差异')
})
const progressLabel = computed(() => {
  if (jobs.phase === 'titles') return t('ui.titles.translate', '翻译标题')
  if (jobs.phase === 'local') return t('ui.localization.loading', '核对汉化')
  if (jobs.phase === 'language') return t('ui.localization.reviewing', '复核汉化关联')
  if (jobs.phase === 'verify') return t('ui.brief.verifying', '核对数量')
  if (jobs.cooling) return t('ui.brief.cooldown', '限流，稍后自动继续')
  if (jobs.phase === 'risk') return t('ui.brief.risk_phase', '已启用风险项')
  if (jobs.phase === 'active') return t('ui.brief.active_phase', '已启用项')
  if (jobs.phase === 'relations') return t('ui.brief.review_phase', '检查冲突与关联')
  if (jobs.phase === 'translate') return t('ui.brief.translate_phase', '翻译并检查')
  return t('ui.brief.working', '正在处理')
})
const itemStatus = computed(() => {
  const key = props.mod?.path_hash
  if (jobs.runningIds.has(key)) return t('ui.brief.in_progress', '处理中')
  if (jobs.queuedIds.has(key)) return t('ui.brief.queued', '已排队')
  if (jobs.attemptedIds.has(key)) return t('ui.brief.attempted', '本轮已处理')
  return ''
})
function reason(code) {
  switch (code) {
    case 'timeout': return t('ui.brief.failure.timeout', '模型响应超时')
    case 'rate_limit': return t('ui.brief.failure.rate_limit', '模型服务限流')
    case 'network': return t('ui.brief.failure.network', '网络连接失败')
    case 'service': return t('ui.brief.failure.service', '模型服务暂不可用')
    case 'forbidden': return t('ui.brief.failure.forbidden', '请求被拒绝')
    case 'auth': return t('ui.brief.failure.auth', '模型服务认证失败')
    case 'quota': return t('ui.brief.failure.quota', '模型额度不足')
    case 'model': return t('ui.brief.failure.model', '找不到所选模型')
    case 'config': return t('ui.brief.failure.config', 'AI 未启用或配置无效')
    case 'blocked': return t('ui.brief.failure.blocked', '内容被模型服务拦截')
    case 'length': return t('ui.brief.failure.length', '超出模型长度限制')
    case 'language': return t('ui.brief.failure.language', '未返回中文译文')
    case 'review': return t('ui.brief.failure.review', 'AI 未核对完整清单，请重试')
    case 'invalid': return t('ui.brief.failure.invalid', '返回内容不完整')
    case 'unavailable': return t('ui.brief.failure.unavailable', '模组已不可用')
    case 'disconnected': return t('ui.brief.failure.disconnected', '与管理器的连接已断开')
    case 'request': return t('ui.brief.failure.request', '请求失败')
    default: return t('ui.brief.failure.unknown', '上次未完成，原因未记录')
  }
}
function failureMessage(brief) {
  const details = [reason(brief.failure_reason)]
  if (Number.isInteger(brief.failure_http)) details.push('HTTP ' + brief.failure_http)
  if (Number.isFinite(brief.failure_ms)) details.push((brief.failure_ms / 1000).toFixed(1) + ' s')
  return details.join(' · ')
}
const message = computed(() => {
  if (jobs.runningIds.has(props.mod?.path_hash) || jobs.queuedIds.has(props.mod?.path_hash)) return ''
  const brief = jobs.lookup(props.mod)
  if (brief.recheck_failed) return t('ui.brief.review_failed', '复核失败，已保留上次结果') + ' · ' + failureMessage(brief)
  if (brief.state === 'review') return t('ui.brief.review_pending', '兼容清单待复核，点击「本项」只检查关系，保留译文')
  if (brief.state === 'updated') return brief.previous_translation ? '' : t('ui.brief.updated_hint', '已更新，可重新翻译')
  if (brief.state === 'empty') return t('ui.brief.empty', '未读到简介，可稍后重试')
  if (brief.state !== 'partial') return ''
  return failureMessage(brief)
})
</script>

<style scoped>
button {
  border-radius: 0.35rem;
  padding: 0.18rem 0.48rem;
  color: var(--color-text-soft);
  border: 1px solid color-mix(in srgb, currentColor 20%, transparent);
}
button:hover:enabled { color: var(--color-accent-primary); cursor: pointer; }
button:disabled { opacity: .45; }
</style>
