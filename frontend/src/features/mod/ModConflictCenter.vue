<template>
  <CommonModalShell persistent :show="desk.suppressed !== 'showModConflicts' || app.uiState.showModConflicts" size="full" :title="t('ui.mod_conflicts.title', 'Mod 冲突中心')"
    :description="summary" @close="emit('close')">
    <template #icon><ScanSearch class="size-5" /></template>
    <template #title-extra>
      <span v-if="gameVersion" class="text-xs font-medium text-text-dim">RimWorld {{ gameVersion }}</span>
    </template>
    <template #header-actions>
      <div class="flex gap-1 rounded-lg border border-border-base/10 bg-bg-inset/70 p-1 text-xs font-bold">
        <button v-for="tab in tabs" :key="tab.id" type="button" :data-conflict-tab="tab.id"
          :aria-pressed="tab.id === view" class="flex items-center gap-2 rounded-md px-3 py-1.5 transition-colors"
          :class="tab.id === view ? 'bg-accent-primary/15 text-accent-primary' : 'text-text-dim hover:bg-bg-overlay/5 hover:text-text-main'"
          @click="changeView(tab.id)">
          <component :is="tab.icon" class="size-4" />{{ tab.title }}
        </button>
      </div>
    </template>

    <div class="flex h-full min-h-0 flex-col gap-3 px-5 pt-3 pb-4 text-xs" data-mod-conflict-center>
      <div v-if="isLog" class="flex flex-wrap items-center gap-3 text-text-dim">
        <select v-if="logData?.files?.length" :value="logData.filename" :disabled="loading"
          :aria-label="t('ui.mod_conflicts.log_file', '游戏日志文件')" data-conflict-file
          class="max-w-[40%] rounded-lg border border-border-base/15 bg-bg-inset px-2 py-2 font-mono text-text-main"
          @change="readLog($event.target.value)">
          <option v-for="file in logData.files" :key="file" :value="file">{{ file }}</option>
        </select>
        <button type="button" class="inline-flex items-center gap-1.5 rounded-lg border border-border-base/15 px-3 py-2 text-text-soft hover:bg-bg-overlay/5 disabled:opacity-50"
          data-conflict-refresh :disabled="loading" @click="readLog(logData?.filename || '')">
          <RefreshCw class="size-3.5" :class="{ 'animate-spin': loading }" />
          {{ t('ui.mod_conflicts.refresh', '刷新日志') }}
        </button>
        <template v-if="logData?.filename && !loading">
          <span v-if="logData.mtime">{{ new Date(logData.mtime * 1000).toLocaleString() }}</span>
          <span v-if="logData.version">RimWorld {{ logData.version }}</span>
          <span>{{ t('ui.mod_conflicts.scanned', '已检查 {count} 行', { count: logData.scanned }) }}</span>
          <span v-if="logData.truncated" class="text-accent-warn">{{ t('ui.mod_conflicts.truncated', '仅显示部分日志结果') }}</span>
        </template>
      </div>

      <div class="flex flex-wrap items-center gap-1.5" data-conflict-categories>
        <button v-for="item in categories" :key="item.id" type="button" :data-conflict-category="item.id || 'all'"
          :aria-pressed="category === item.id" @click="category = item.id"
          class="flex items-center gap-2 rounded-lg border px-3 py-2 transition-colors"
          :class="category === item.id ? 'border-accent-primary/50 bg-accent-primary/10 text-text-main' : 'border-border-base/10 bg-bg-overlay/5 text-text-soft hover:bg-bg-overlay/10'">
          <component :is="item.icon" class="size-4" :class="item.color" />
          {{ item.title }}<strong class="text-sm tabular-nums" :class="item.color">{{ counts[item.id] || 0 }}</strong>
        </button>
      </div>

      <div class="flex items-center gap-2">
        <label class="flex min-w-0 flex-1 items-center gap-2 rounded-lg border border-border-base/15 bg-bg-inset/65 px-3 py-2 focus-within:border-accent-primary/60">
          <Search class="size-4 shrink-0 text-text-dim" />
          <input v-model="query" type="search" class="w-full min-w-0 text-sm outline-none placeholder:text-text-dim"
            :placeholder="t('ui.mod_conflicts.search', '搜索 Mod 名称、包名、工坊 ID 或原文')" data-conflict-search />
        </label>
        <select v-model="source" :aria-label="t('ui.mod_conflicts.source', '来源')" data-conflict-source
          class="rounded-lg border border-border-base/15 bg-bg-inset px-3 py-2 text-text-soft">
          <option value="">{{ t('ui.mod_conflicts.all_sources', '全部来源') }}</option>
          <option v-for="(title, key) in sources" :key="key" :value="key">{{ title }}</option>
        </select>
        <button v-if="query || source || category" type="button" class="px-2 text-accent-primary hover:underline" @click="resetFilters">
          {{ t('ui.mod_conflicts.clear', '清空筛选') }}
        </button>
      </div>

      <div v-if="!selected" class="flex flex-1 flex-col items-center justify-center gap-3 text-center text-sm text-text-dim" role="status">
        <component :is="isLog && loading ? RefreshCw : SearchX" class="size-8" :class="{ 'animate-spin': isLog && loading }" />
        {{ emptyText }}
      </div>
      <div v-else class="grid min-h-0 flex-1 grid-rows-2 overflow-hidden rounded-xl border border-border-base/10 bg-bg-inset/30 md:grid-cols-[minmax(0,44%)_minmax(0,1fr)] md:grid-rows-1">
        <section class="flex min-h-0 flex-col border-b border-border-base/10 md:border-r md:border-b-0">
          <div class="flex shrink-0 items-center justify-between gap-2 border-b border-border-base/10 bg-bg-overlay/5 px-4 py-2 text-text-dim">
            <span class="tabular-nums" role="status">{{ t('ui.mod_conflicts.results', '共 {count} 项', { count: filtered.length }) }}</span>
            <div v-if="pages > 1" class="flex items-center gap-2 tabular-nums">
              <button type="button" :disabled="page === 1" :aria-label="t('ui.mod_conflicts.prev', '上一页')"
                class="rounded p-1 hover:bg-bg-overlay/10 disabled:opacity-40" @click="page--"><ChevronLeft class="size-4" /></button>
              {{ page }} / {{ pages }}
              <button type="button" :disabled="page === pages" :aria-label="t('ui.mod_conflicts.next', '下一页')"
                class="rounded p-1 hover:bg-bg-overlay/10 disabled:opacity-40" @click="page++"><ChevronRight class="size-4" /></button>
            </div>
          </div>
          <div ref="listPanel" class="custom-scrollbar min-h-0 flex-1 overflow-y-auto">
            <button v-for="row in visible" :key="row.id" type="button" :aria-pressed="row.id === selected.id"
              :data-conflict-row="row.category" class="block w-full border-b border-l-2 border-b-border-base/5 px-4 py-3 text-left transition-colors"
              :class="row.id === selected.id ? 'border-l-accent-primary bg-accent-primary/10' : 'border-l-transparent hover:bg-bg-overlay/5'"
              @click="selection = row.id">
              <span class="flex items-center gap-2 text-text-dim">
                <strong class="shrink-0" :class="labels[row.category].color">{{ labels[row.category].title }}</strong>
                <span class="min-w-0 truncate">{{ row.sources.map(key => sources[key]).join(' · ') }}</span>
                <span v-if="stateOf(row)?.muted" class="ml-auto shrink-0 text-accent-warn">{{ t('desk.warning','已降为警告') }}</span>
                <span v-if="row.log" class="ml-auto shrink-0 font-mono">#{{ row.log.line }} · ×{{ row.log.count }}</span>
                <span v-else-if="row.category === 'dependency'" class="ml-auto shrink-0">{{ statusText[row.mods[1].status] }}</span>
              </span>
              <span v-if="row.log" class="mt-1.5 block truncate font-mono text-text-main">{{ row.log.message }}</span>
              <span v-else class="mt-1.5 grid grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] items-center gap-2 text-sm font-semibold text-text-main">
                <span class="truncate" :title="row.mods[0].name">{{ row.mods[0].name }}</span>
                <component :is="row.category === 'dependency' ? ArrowRight : ArrowLeftRight" class="size-3.5 text-text-dim" />
                <span class="truncate" :title="row.mods[1].name">{{ row.mods[1].name }}</span>
              </span>
            </button>
          </div>
        </section>

        <section ref="detailPanel" class="custom-scrollbar min-h-0 space-y-4 overflow-y-auto bg-bg-surface/45 p-5" data-conflict-detail>
          <div>
            <h3 class="flex items-center gap-2 text-base font-bold" :class="labels[selected.category].color">
              <component :is="labels[selected.category].icon" class="size-5" />{{ labels[selected.category].title }}
            </h3>
            <p class="mt-1.5 text-sm leading-relaxed text-text-soft">{{ explanation }}</p>
          </div>
          <section v-if="relations.length" class="space-y-2 rounded-xl bg-bg-inset p-3">
            <h4 class="font-bold">{{ t('desk.pairs','逐对处理 · 不影响其他组合') }}</h4>
            <div v-for="row in relations" :key="row.id" class="flex items-center gap-2 border-t border-border-base/10 py-2">
              <button class="min-w-0 flex-1 text-left" @click="focusPair(row)">
                {{ row.mods[0].name }} ↔ {{ row.mods[1].name }}
                <small class="block text-text-dim">{{ row.sources.map(key=>sources[key]).join(' · ') }}</small>
              </button>
              <button data-toggle-pair :disabled="writing || busy" class="action shrink-0" :class="stateOf(row).muted?'text-accent-warn':'text-accent-danger'" @click="togglePair(row)">
                {{ stateOf(row).muted ? t('desk.restore','恢复冲突提醒') : t('desk.lower','降为警告') }}
              </button>
            </div>
          </section>
          <div v-if="selected.log" class="space-y-2">
            <button type="button" data-conflict-open-log class="inline-flex max-w-full items-center gap-2 font-mono text-accent-primary hover:underline"
              @click="emit('open-log', { filename: selected.log.filename, line: selected.log.line })">
              <span class="truncate">{{ selected.log.filename }}:{{ selected.log.line }}</span>
              <SquareArrowOutUpRight class="size-3.5 shrink-0" />{{ t('ui.mod_conflicts.open_log', '查看原日志') }}
            </button>
            <pre class="select-text rounded-lg border border-border-base/10 bg-bg-inset/80 p-3 leading-relaxed break-all whitespace-pre-wrap text-text-main">{{ selected.log.message }}</pre>
            <p v-if="selected.log.detail" class="select-text font-mono leading-relaxed break-all whitespace-pre-wrap text-text-soft">{{ selected.log.detail }}</p>
          </div>
          <div v-if="selected.mods.length" class="space-y-2">
            <h4 class="font-bold text-text-dim">{{ t('ui.mod_conflicts.current', '当前列表状态') }}</h4>
            <div v-for="item in selected.mods" :key="item.token || item.pid || item.name" :data-conflict-status="item.status"
              class="flex flex-wrap items-center gap-3 rounded-lg border border-border-base/10 bg-bg-deep/60 p-3">
              <div class="min-w-0 flex-1 basis-40">
                <div class="flex flex-wrap items-center gap-2">
                  <strong class="select-text text-sm break-all text-text-main">{{ item.name }}</strong>
                  <span class="rounded border border-current/25 px-1.5 py-0.5 text-[0.68rem]"
                    :class="item.status === 'active' ? 'text-accent-success' : 'text-text-dim'">{{ statusText[item.status] }}</span>
                </div>
                <div class="mt-1 flex gap-2 text-text-dim">
                  <span v-if="item.token" class="shrink-0">{{ item.steam ? 'Steam' : t('ui.mod_conflicts.local', '本地') }}</span>
                  <span class="select-text font-mono break-all">{{ item.pid }}</span>
                </div>
              </div>
              <div class="flex flex-wrap items-center gap-1">
                <button v-if="item.workshopId" type="button" class="action" :title="'Steam #' + item.workshopId"
                  @click="app.openSteamWorkshopById(item.workshopId)"><SquareArrowOutUpRight class="size-3.5" />Steam</button>
                <button v-if="item.token" type="button" class="action" data-conflict-locate
                  @click="locate(item)"><Crosshair class="size-3.5" />{{ t('ui.mod_conflicts.locate', '定位') }}</button>
                <button v-if="actionable && item.status === 'active' && !item.protected" type="button"
                  :disabled="busy || mods.activeLocked" class="action deactivate" data-conflict-disable
                  @click="deactivate(item)"><CircleSlash2 class="size-3.5" />{{ t('ui.mod_conflicts.disable', '停用') }}</button>
              </div>
            </div>
            <p v-if="actionable && mods.activeLocked" class="flex items-center gap-1.5 text-accent-warn">
              <LockKeyhole class="size-3.5" />{{ t('ui.mod_conflicts.locked', '游戏启动或运行期间，启用列表已锁定。') }}
            </p>
          </div>
          <div v-if="selected.evidence" class="space-y-2">
            <h4 class="font-bold text-text-dim">{{ t('ui.mod_conflicts.evidence', '来源与依据') }}</h4>
            <div v-for="(entry, i) in selected.evidence" :key="i" class="rounded-lg border border-border-base/10 bg-bg-inset/65 p-3">
              <div class="flex flex-wrap items-center gap-1.5 font-semibold break-all text-text-soft">
                <span class="text-accent-primary">{{ sources[entry.source] }}</span>
                <span>{{ entry.owner.name }}</span>
                <span v-if="entry.sourceName" class="font-normal text-text-dim">· {{ sourceName(entry) }}</span>
                <span v-if="entry.mention">→ {{ entry.mention }}</span>
              </div>
              <p class="mt-2 select-text leading-relaxed break-words whitespace-pre-wrap text-text-soft [overflow-wrap:anywhere]"
                :class="entry.source === 'brief' ? 'text-sm' : 'font-mono'">
                {{ entry.text || t('ui.mod_conflicts.no_excerpt', '缓存中未找到对应原文，请打开 Mod 简介核对。') }}
              </p>
            </div>
          </div>
        </section>
      </div>
    </div>
  </CommonModalShell>
</template>

<script setup>
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import {
  ArrowLeftRight, ArrowRight, ChevronLeft, ChevronRight, CircleSlash2, Crosshair, FileText, Layers,
  ListChecks, LockKeyhole, PackageMinus, RefreshCw, ScanSearch, Search, SearchX, ShieldCheck,
  SquareArrowOutUpRight, TriangleAlert, Unplug, Wrench, FileQuestion, Bug, BookOpen, Link2Off, Keyboard,
} from 'lucide-vue-next'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { useConfirmStore } from '../../shared/components/modal/confirmStore'
import { t } from '../../shared/i18n.js'
import { toast } from '../../shared/lib/common'
import { useAppStore } from '../../app/stores/appStore'
import { useProfileStore } from '../profiles/profileStore'
import { useBriefStore } from './stores/briefStore'
import { useModStore } from './stores/modStore'
import { buildModConflicts, buildLogConflicts, filterConflicts, canDeactivate } from './lib/modConflicts.js'
import { ISSUE_TYPE, isConflictIssueType } from '../../shared/lib/constants'
import { useQuickDesk } from './stores/quickDesk.js'
const desk = useQuickDesk()

const props = defineProps({ initialFile: { type: String, default: '' } })
const emit = defineEmits(['close', 'open-log'])
const app = useAppStore()
const profile = useProfileStore()
const mods = useModStore()
const briefs = useBriefStore()
const confirm = useConfirmStore()
const gameVersion = computed(() => profile.activeContext?.game_version || '')
const inventory = computed(() => buildModConflicts({
  instances: mods.getAvailableModInstances(), disabledMods: mods.disabledMods, activeIds: mods.activeIds,
  version: gameVersion.value, lookup: briefs.lookup, index: briefs.index,
}))

const view = ref('inventory')
const isLog = computed(() => view.value === 'logs')
const tabs = computed(() => [
  { id: 'inventory', title: t('ui.mod_conflicts.inventory', '列表检查'), icon: ListChecks },
  { id: 'logs', title: t('ui.mod_conflicts.logs', '日志线索'), icon: FileText },
])
const summary = computed(() => isLog.value
  ? t('ui.mod_conflicts.log_hint', '日志记录的是当时的运行情况，可能与当前启用列表不同。出现在调用栈中不能证明该 Mod 导致了错误。')
  : t('ui.mod_conflicts.summary', '本地检查了 {total} 个 Mod 副本，其中 {active} 个已启用。已读取 {briefs} 份缓存简介。', {
    total: inventory.value.availableCount, active: inventory.value.activeCount, briefs: inventory.value.briefCount,
  }))
const sources = computed(() => isLog.value ? {
  explicit: t('ui.mod_conflicts.explicit', '日志直接提及'),
  stack: t('ui.mod_conflicts.stack', '调用栈关联'),
  unresolved: t('ui.mod_conflicts.unknown', '未匹配 Mod'),
} : {
  native: t('ui.mod_conflicts.native', 'Mod 声明'),
  rule: t('ui.mod_conflicts.rule', '外部规则'),
  brief: t('ui.mod_conflicts.brief', 'AI 简介'),
})
const statusText = computed(() => ({
  active: t('ui.mod_conflicts.active', '已启用'),
  inactive: t('ui.mod_conflicts.inactive', '未启用'),
  disabled: t('ui.mod_conflicts.disabled', '已禁用'),
  missing: t('ui.mod_conflicts.missing', '未安装'),
  unresolved: t('ui.mod_conflicts.unresolved', '未匹配'),
}))
function sourceName(entry) {
  if (entry.source !== 'brief') return entry.sourceName
  return entry.sourceName === 'steam' ? 'Steam' : t('ui.mod_conflicts.local', '本地')
}
const labels = computed(() => {
  const label = (title, icon, color = 'text-text-dim') => ({ title, icon, color })
  return isLog.value ? {
    conflict: label(t('ui.mod_conflicts.log_conflict', '冲突提示'), TriangleAlert, 'text-accent-warn'),
    missing: label(t('ui.mod_conflicts.log_missing', '缺失项'), PackageMinus, 'text-accent-warn'),
    patch: label(t('ui.mod_conflicts.log_patch', '补丁失败'), Wrench, 'text-accent-secondary'),
    exception: label(t('ui.mod_conflicts.log_exception', '异常'), Bug, 'text-accent-secondary'),
    reference: label(t('ui.mod_conflicts.log_reference', '引用错误'), Link2Off),
    keybinding: label(t('ui.mod_conflicts.log_keybinding', '快捷键重叠'), Keyboard),
    other: label(t('ui.mod_conflicts.log_other', '其他'), FileText),
  } : {
    declared: label(t('ui.mod_conflicts.declared', '已声明冲突'), TriangleAlert, 'text-accent-danger'),
    dependency: label(t('ui.mod_conflicts.dependency', '依赖未满足'), Unplug, 'text-accent-secondary'),
    potential: label(t('ui.mod_conflicts.potential', '简介提示'), BookOpen, 'text-accent-warn'),
    avoided: label(t('ui.mod_conflicts.avoided', '已避开'), ShieldCheck, 'text-accent-success'),
    unresolved: label(statusText.value.unresolved, FileQuestion),
  }
})
const categories = computed(() => [
  { id: '', title: t('ui.mod_conflicts.all', '全部'), icon: Layers, color: 'text-accent-primary' },
  ...Object.entries(labels.value).map(([id, label]) => ({ id, ...label })),
])

const logData = shallowRef(null)
const loading = ref(false)
const logError = ref(false)
const logRows = computed(() => buildLogConflicts(logData.value, inventory.value.byPid))
const query = ref(''), source = ref(''), category = ref(''), selection = ref('')
const matched = computed(() => filterConflicts(isLog.value ? (loading.value ? [] : logRows.value) : inventory.value.rows,
  { query: query.value, source: source.value }))
const counts = computed(() => {
  const result = { '': matched.value.length }
  for (const row of matched.value) result[row.category] = (result[row.category] || 0) + 1
  return result
})
const filtered = computed(() => category.value ? matched.value.filter(row => row.category === category.value) : matched.value)
const pageSize = 50
const page = ref(1)
const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)))
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
const selected = computed(() => visible.value.find(row => row.id === selection.value) || visible.value[0])
const listPanel = ref(null), detailPanel = ref(null)
watch([query, source, category, view], () => { page.value = 1; selection.value = '' })
watch(pages, value => { page.value = Math.min(value, page.value) })
watch([page, query, source, category, view], () => { if (listPanel.value) listPanel.value.scrollTop = 0 })
watch(() => selected.value?.id, () => { if (detailPanel.value) detailPanel.value.scrollTop = 0 })
const emptyText = computed(() => {
  if (isLog.value) {
    if (loading.value) return t('ui.mod_conflicts.reading', '正在读取游戏日志…')
    if (logError.value) return t('ui.mod_conflicts.error', '无法读取日志，文件可能已轮换。请刷新日志重试。')
    if (!logData.value?.filename) return t('ui.mod_conflicts.no_file', '当前环境中未找到游戏日志。')
  }
  if (query.value || source.value || category.value) return t('ui.mod_conflicts.no_match', '没有符合筛选条件的结果。')
  return isLog.value ? t('ui.mod_conflicts.no_logs', '所检查的日志中未找到相关线索。')
    : t('ui.mod_conflicts.empty', '当前可用的声明、规则和简介中未发现冲突或缺失依赖。')
})
const explanation = computed(() => {
  const row = selected.value
  if (row.log) return t('ui.mod_conflicts.log_match', '{method}，同类记录共 {count} 次。请结合报错前后的日志核对。', {
    method: sources.value[row.log.match], count: row.log.count,
  })
  switch (row.category) {
    case 'declared': return t('ui.mod_conflicts.declared_hint', '这两个 Mod 同时启用，声明或规则指出二者不兼容。请核对版本与兼容补丁，再决定保留哪一个。')
    case 'dependency': return t('ui.mod_conflicts.dep_hint', '上方 Mod 需要下方的前置 Mod。请检查是否已安装并启用前置或可用的替代项。')
    case 'potential': return t('ui.mod_conflicts.brief_hint', '缓存的 AI 简介提示这两个 Mod 可能冲突。请核对原文中的适用条件和版本。')
    case 'avoided': return t('ui.mod_conflicts.avoided_hint', '这两个副本当前没有同时启用，无需处理。')
    default: return t('ui.mod_conflicts.unresolved_hint', '无法将目标唯一匹配到当前安装的 Mod。请核对名称、包名或工坊链接。')
  }
})

function resetFilters() {
  query.value = source.value = category.value = selection.value = ''
  page.value = 1
}
let request = 0
async function readLog(filename) {
  const current = ++request
  loading.value = true
  logError.value = false
  try {
    const result = await window.pywebview.api.mod_conflict_logs(filename)
    if (current !== request) return
    if (result?.status !== 'success' || !Array.isArray(result.data?.rows)) throw new Error('log unavailable')
    logData.value = result.data
  } catch {
    if (current !== request) return
    logData.value = null
    logError.value = true
  } finally {
    if (current === request) {
      page.value = 1
      selection.value = ''
      loading.value = false
    }
  }
}
function changeView(id) {
  if (view.value === id) return
  view.value = id
  resetFilters()
  if (isLog.value && !logData.value && !loading.value) void readLog('')
}
watch(() => props.initialFile, filename => {
  if (!filename) return
  resetFilters()
  view.value = 'logs'
  void readLog(filename)
}, { immediate: true })

function stateOf(row) {
  if (row?.category !== 'declared') return
  const [a,b] = row.mods.map(m=>m.token)
  const issue = mods.modIssues?.get(a)?.find(i=>isConflictIssueType(i.type) && i.targetId===b)
  if (issue) return {a,b,muted:issue.type===ISSUE_TYPE.WARN_IGNORED_CONFLICT}
}
const relations = computed(()=>{
  const pair = stateOf(selected.value)
  if (!pair) return []
  return inventory.value.rows.filter(row=>stateOf(row) && row.mods.some(m=>m.token===pair.a || m.token===pair.b))
})
const writing = ref(false)
async function togglePair(row) {
  const pair = stateOf(row)
  if (!pair || writing.value) return
  writing.value = true
  try { await mods.setConflictWarning(pair.a,pair.b,!pair.muted) }
  finally { writing.value = false }
}
async function focusPair(row) {
  if (!filtered.value.includes(row)) { resetFilters(); await nextTick() }
  page.value = 1+Math.floor(filtered.value.indexOf(row)/pageSize)
  selection.value = row.id
}
async function locate(item) {
  await mods.revealModReference(item.token, { exact: true, disabledHash: item.status === 'disabled' ? item.assetId : '' })
}
const busy = computed(() => app.isLoading || app.isScanRunning || confirm.isVisible)
const actionable = computed(() => ['declared', 'dependency', 'potential'].includes(selected.value?.category))
async function deactivate(item) {
  if (busy.value || !actionable.value || !canDeactivate(mods, item)) return
  const issueId = selected.value.id
  const accepted = await confirm.confirmAction(t('ui.mod_conflicts.disable_title', '停用 Mod'),
    t('ui.mod_conflicts.confirm', '将「{name}」移到停用列表？依赖它的其他 Mod 可能无法正常加载。', { name: item.name }),
    { confirmText: t('ui.mod_conflicts.disable', '停用') })
  if (!accepted) return
  if (busy.value || !actionable.value || selected.value.id !== issueId || !canDeactivate(mods, item)) {
    toast.warning(t('ui.mod_conflicts.changed', '列表或游戏状态已变化，本次未停用 Mod。'))
    return
  }
  await mods.changeModsActive([item.token], false)
}
</script>

<style scoped>
button:not(:disabled), select:not(:disabled) { cursor: pointer; }
.action {
  display: inline-flex;
  align-items: center;
  gap: .3rem;
  padding: .4rem .55rem;
  border-radius: .45rem;
  color: var(--color-accent-primary);
}
.action.deactivate { color: var(--color-accent-danger); }
.action:disabled { opacity: .45; cursor: not-allowed; }
.action:not(:disabled):hover { background: color-mix(in srgb, currentColor 12%, transparent); }
</style>
