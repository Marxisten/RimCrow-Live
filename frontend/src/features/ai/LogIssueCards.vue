<template>
  <div v-if="summaryRows" class="min-w-0 space-y-1.5 text-xs" data-diagnostic-mods>
    <div v-for="{row,info} in summaryRows" :key="row.pid||row.name"
      :data-diagnostic-mod-row="row.pid" class="flex min-w-0 items-center gap-1 rounded-lg bg-bg-overlay/5 py-1.5 pl-2 pr-1 hover:bg-bg-overlay/10"
      @contextmenu.prevent.stop="reportId && openMenu($event,row)">
      <button type="button" class="min-w-0 flex-1 text-left" :title="info.title"
        @click="emit('focus',row.pid)">
        <span class="flex min-w-0 items-center gap-1.5">
          <span class="shrink-0 rounded px-1 py-0.5 text-[.66rem] font-semibold"
            :class="info.lead?'bg-red-500/20 text-red-300':info.next?'bg-amber-500/15 text-amber-300':info.inactive?'bg-accent-warn/10 text-accent-warn':'bg-bg-overlay/5 text-text-soft'">{{ info.badge }}</span>
          <b class="min-w-0 text-[.84rem] leading-[1.1rem] [overflow-wrap:anywhere]" :class="[info.tone,info.lead||info.next?'':'line-clamp-2']">{{ row.name }}</b>
          <span v-if="info.score!=null" class="ml-auto shrink-0 font-mono text-[.72rem] text-text-soft">{{info.score}}</span>
        </span>
        <span class="mt-1 block text-[.76rem] leading-[1.1rem] text-text-soft [overflow-wrap:anywhere]">{{ info.note }}</span>
      </button>
      <template v-if="reportId && row.known">
        <button type="button" :aria-label="locateLabel+' '+row.name" :data-summary-locate="row.pid" :title="locateLabel"
          class="shrink-0 rounded p-1 text-text-soft hover:bg-bg-overlay/10 hover:text-accent-primary" @click.stop="locate(row)"><Crosshair class="size-3.5"/></button>
        <button type="button" :aria-label="actionsLabel+' '+row.name" :data-summary-menu="row.pid" :title="actionsLabel"
          class="shrink-0 rounded p-1 text-text-soft hover:bg-bg-overlay/10" @click.stop="openMenu($event,row)"><Ellipsis class="size-3.5"/></button>
      </template>
    </div>
  </div>
  <div v-else-if="cards.length" ref="root" class="my-2 min-w-0 space-y-2 text-xs leading-relaxed">
    <div v-if="cards.length > limit && filters.length > 1" class="flex flex-wrap gap-1.5">
      <button v-for="tab in filters" :key="tab.key" type="button" :data-log-filter="tab.key"
        :aria-pressed="activeFilter === tab.key" class="rounded-md px-2 py-1 text-[0.7rem] font-medium"
        :class="activeFilter === tab.key ? 'bg-accent-primary/15 text-accent-primary' : 'bg-bg-inset/60 text-text-soft hover:text-text-main'"
        @click.stop="filter = tab.key; expanded = false">{{ tab.label }} {{ tab.count }}</button>
    </div>
    <section v-for="{ issue, rows, error } in visibleCards" :key="issue.target_line + ':' + issue.ref + ':' + issue.title"
      :data-log-issue="issue.target_line" :data-level="issue.level"
      class="min-w-0 rounded-lg border border-l-[3px] border-border-base/10 bg-bg-inset/70 p-2.5"
      :class="error ? 'border-l-red-400' : 'border-l-yellow-400'">
      <div class="mb-1 flex flex-wrap items-center gap-1.5 text-[0.68rem]">
        <span class="inline-flex items-center gap-1 font-bold" :class="error ? 'text-red-400' : 'text-yellow-300'">
          <component :is="error ? CircleAlert : TriangleAlert" class="size-3.5" />
          {{ error ? t('ui.log_issue.error', '错误') : t('ui.log_issue.warning', '警告') }}
        </span>
        <span class="rounded bg-bg-overlay/5 px-1.5 text-text-soft">{{ causes[issue.cause] || causes.unknown }}</span>
        <span v-if="issue.repeat_count > 1" class="font-mono text-text-dim" data-log-repeats>×{{ issue.repeat_count.toLocaleString() }}</span>
        <LogExcerpt v-if="issue.target_line" class="ml-auto" :line="issue.target_line" :reference="issue.ref" :filename="filename" :report-id="reportId"/>
        <span v-else-if="issue.location" class="ml-auto font-mono text-text-soft">{{ issue.location }}</span>
      </div>
      <div class="font-semibold text-text-main [overflow-wrap:anywhere]">{{ issue.title }}</div>
      <details v-if="issue.reason?.length > 115" class="mt-1 text-text-soft [overflow-wrap:anywhere]">
        <summary class="cursor-pointer">{{ issue.reason.slice(0, 75) }}…</summary>
        {{ issue.reason.slice(75) }}
      </details>
      <p v-else-if="issue.reason" class="mt-1 whitespace-pre-wrap text-text-soft [overflow-wrap:anywhere]">{{ issue.reason }}</p>
      <div v-if="rows.length" class="mt-2 space-y-1">
        <div v-for="row in rows" :key="row.pid || row.name" :data-log-mod="row.pid"
          class="flex min-w-0 items-center gap-1 rounded-md bg-bg-overlay/5 py-1 pl-1.5 pr-1"
          :class="row.known && 'hover:bg-bg-overlay/10'"
          @contextmenu.prevent.stop="openMenu($event, row)">
          <span class="shrink-0 text-[0.65rem] text-text-dim">{{ roles[row.role] || roles.related }}</span>
          <span class="min-w-0 flex-1 truncate font-medium" :class="error ? 'text-red-400' : 'text-yellow-300'"
            :title="[row.name, row.pid].filter(Boolean).join(' · ')">{{ row.name }}</span>
          <template v-if="row.known">
            <ModRelationStatus :enabled="row.status === 'active'" />
            <button type="button" :data-log-locate="row.pid" :aria-label="locateLabel + ' ' + row.name"
              :title="locateLabel" class="rounded p-1 text-text-soft hover:text-accent-primary" @click.stop="locate(row)">
              <Crosshair class="size-3.5" />
            </button>
            <button type="button" :data-log-menu="row.pid" :aria-label="actionsLabel + ' ' + row.name"
              :title="actionsLabel" class="rounded p-1 text-text-dim hover:text-text-main" @click.stop="openMenu($event, row)">
              <Ellipsis class="size-3.5" />
            </button>
          </template>
          <span v-else class="shrink-0 px-1 text-[0.65rem] text-text-dim">{{ t('ui.log_issue.unknown', '未知') }}</span>
        </div>
      </div>
      <span v-else class="mt-1 block text-[0.68rem] text-text-dim">{{ t('ui.log_issue.no_mod', '相关 Mod 待确认') }}</span>
      <LogIssueOrder v-if="issue.cause === 'order'" :issue="issue" @applied="ids=>emit('changed','order',ids)" />
    </section>
    <div v-if="filtered.length > 1" class="flex flex-wrap items-center justify-between gap-1 text-[0.7rem] text-accent-primary">
      <button type="button" class="rounded px-1 py-1 hover:underline" @click.stop="goFirst">
        {{ t('ui.log_issue.first', '回到首条原因') }}
      </button>
      <button v-if="filtered.length > limit" type="button" data-log-expand :aria-expanded="expanded"
        class="rounded px-1 py-1 hover:underline" @click.stop="toggleCards">
        {{ expanded ? t('ui.log_issue.collapse', '收起') : t('ui.log_issue.expand', '再看 {count} 项', { count: filtered.length - limit }) }}
      </button>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref } from 'vue'
import { CircleAlert, CircleSlash2, Crosshair, Ellipsis, SquareArrowOutUpRight, TriangleAlert } from 'lucide-vue-next'
import { useAppStore } from '../../app/stores/appStore'
import { useModStore } from '../mod/stores/modStore'
import { useProfileStore } from '../profiles/profileStore'
import { useConfirmStore } from '../../shared/components/modal/confirmStore'
import { useContextMenuStore } from '../../shared/components/context-menu/contextMenuStore'
import { toast } from '../../shared/lib/common'
import { t } from '../../shared/i18n.js'
import { normalizePackageId, extractWorkshopId } from '../mod/lib/modIdentity.js'
import { canDeactivate } from '../mod/lib/modConflicts.js'
import ModRelationStatus from '../mod/ModRelationStatus.vue'
import LogIssueOrder from './LogIssueOrder.vue'

import LogExcerpt from '../app-log/LogExcerpt.vue'
const props = defineProps({ issues: { type: Array, default: () => [] }, filename: String, reportId: String, summary:Array })
const emit = defineEmits(['changed','located','focus'])
const app = useAppStore()
const mods = useModStore()
const profiles = useProfileStore()
const confirm = useConfirmStore()
const menu = useContextMenuStore()
const locateLabel = computed(() => t('ui.log_issue.locate', '定位 Mod'))
const actionsLabel = computed(() => t('ui.log_issue.actions', '更多操作'))
const roles = computed(() => ({
  related: t('ui.log_issue.related', '关联'), conflict: t('ui.log_issue.conflict_mod', '冲突'),
  suspect: t('ui.log_issue.suspect', '疑似'), dependency: t('ui.log_issue.dependency', '依赖'),
  patch: t('ui.log_issue.patch', '补丁'),
  observer: t('graph.observer','日志记录方'), affected: t('graph.affected','受影响内容'),
}))
const causes = computed(() => ({
  order: t('ui.log_issue.order', '加载顺序'), conflict: t('ui.log_issue.conflict', '模组冲突'),
  other: t('ui.log_issue.other', '其他原因'), unknown: t('ui.log_issue.pending', '原因待查'),
}))
const active = computed(() => new Map(mods.activeIds.map(token => [normalizePackageId(token), token])))
const profile = computed(() => profiles.activeContext?.profile_id || profiles.currentProfileId)
const busy = computed(() => app.isLoading || app.isScanRunning || confirm.isVisible)
let mounted = true
onBeforeUnmount(() => { mounted = false })

// Resolve actions from the current inventory only. Names, links and commands in model text are untrusted.
function resolveRow(entry) {
  const pid = normalizePackageId(entry.package_id)
  const token = active.value.get(pid) || pid
  const asset = pid && mods.allModsMap.has(pid) && mods.takeModById(token)
  const known = !entry.unresolved && !!asset?.path && !asset.disabled && !asset.isMissing && !asset.has_package_conflict
  return {
    pid, token, known, role: entry.role, profile: profile.value,
    name: (known && asset.name) || entry.name || pid || t('ui.log_issue.unknown', '未知'),
    status: known && mods.isPackageActive(pid) ? 'active' : 'inactive',
    assetId: asset?.path_hash || asset?.path, localVersion: asset?.local_version_id,
    workshop: known && extractWorkshopId(asset.workshop_id),
  }
}
const summaryRows=computed(()=>props.summary?.map(info=>({
  info, row:resolveRow({package_id:info.pid,name:info.name}),
})))
const cards = computed(() => (props.issues || []).filter(Boolean).map(issue => ({
  issue, error: issue.level === 'ERROR',
  rows: Array.isArray(issue.mods) ? issue.mods.filter(Boolean).map(resolveRow) : [],
})))

const root = ref(null)
const expanded = ref(false)
const limit = 5
const filter = ref('all')
const filters = computed(() => [
  {key: 'all', label: t('ui.log_issue.all', '全部'), count: cards.value.length},
  ...['order', 'conflict', 'other', 'unknown'].map(key => ({
    key, label: causes.value[key], count: cards.value.filter(({issue}) => issue.cause === key).length,
  })).filter(tab => tab.count > 0 && tab.count < cards.value.length),
])
const activeFilter = computed(() => cards.value.length > limit && filters.value.some(tab => tab.key === filter.value)
  ? filter.value : 'all')
const filtered = computed(() => activeFilter.value === 'all' ? cards.value
  : cards.value.filter(({issue}) => issue.cause === activeFilter.value))
const visibleCards = computed(() => expanded.value ? filtered.value : filtered.value.slice(0, limit))
function goFirst() {
  root.value?.scrollIntoView({ block: 'start' })
}
async function toggleCards() {
  expanded.value = !expanded.value
  await nextTick()
  if (!expanded.value) goFirst()
  else root.value?.querySelectorAll('[data-log-issue]')[limit]?.scrollIntoView({ block: 'start' })
}

function current(row) {
  if (!mounted || !row.known || row.profile !== profile.value) return false
  const live = resolveRow({ package_id: row.pid })
  return live.known && live.token === row.token && live.assetId === row.assetId && live.localVersion === row.localVersion
}
async function locate(row) {
  if (!current(row)) return
  await mods.revealModReference(row.token, { exact: true })
  emit('located',row.token)
}
function canStop(row) {
  return !busy.value && current(row) && canDeactivate(mods, row)
}
async function deactivate(row) {
  if (!canStop(row)) return
  const accepted = await confirm.confirmAction(t('ui.log_issue.disable_title', '停用 Mod'),
    t('ui.log_issue.confirm', '将「{name}」移到停用列表？依赖它的 Mod 可能无法正常加载。', { name: row.name }),
    { confirmText: t('ui.log_issue.disable', '停用') })
  if (!accepted) return
  if (!canStop(row)) {
    toast.warning(t('ui.log_issue.changed', '列表或游戏状态已变化，本次未停用 Mod。'))
    return
  }
  await mods.changeModsActive([row.token], false)
  if (!mods.isPackageActive(row.pid)) emit('changed','disable',[row.token])
}
function openMenu(event, row) {
  if (!current(row)) return
  menu.open(event, [
    { icon: Crosshair, label: locateLabel.value, action: () => locate(row) },
    { icon: SquareArrowOutUpRight, label: t('ui.log_issue.steam', '打开 Steam 创意工坊'), hidden: !row.workshop,
      action: () => row.workshop && current(row) && app.openUrl('https://steamcommunity.com/sharedfiles/filedetails/?id=' + row.workshop) },
    { icon: CircleSlash2, label: t('ui.log_issue.disable', '停用'), hidden: row.status !== 'active',
      level: 'danger', disabled: !canStop(row), action: () => deactivate(row) },
  ])
}
defineExpose({
  menuFor(event, pid) {
    if (!props.issues.some(issue=>issue.mods?.some(m=>!m.unresolved && m.package_id===pid))) return
    openMenu(event,resolveRow({package_id:pid}))
  }
})
</script>
