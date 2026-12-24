<template>
  <CommonModalShell :show="true" size="custom" :z-index="310" accent="warn"
    panel-class="w-[min(60rem,95vw)] h-[min(46rem,90vh)]" content-class="flex flex-col gap-3 px-5 py-4"
    :title="t('collection_plan.title', '预览合集加载顺序')" :description="collectionName"
    @close="close">
    <template #icon><ListOrdered class="size-5" /></template>
    <div class="grid shrink-0 grid-cols-3 gap-2">
      <button v-for="item in modes" :key="item.id" :data-order-mode="item.id" :aria-pressed="mode === item.id"
        :disabled="busy" class="rounded-xl border px-3 py-2 text-left text-xs transition-colors"
        :class="mode === item.id ? 'border-accent-primary/60 bg-accent-primary/10 text-accent-primary' : 'border-border-base/10 text-text-soft hover:bg-bg-overlay/5'"
        @click="mode = item.id">
        <strong class="block text-sm">{{ item.label }}</strong>
        <span class="mt-1 block leading-relaxed text-text-dim">{{ item.hint }}</span>
      </button>
    </div>
    <div v-if="warning || stale || mods.activeLocked" class="text-xs text-accent-warn" role="alert">
      {{ mods.activeLocked ? t('toast.mod.running_lock', '游戏启动或运行期间已锁定启用列表，退出游戏后可修改。') :
        stale ? t('collection_plan.stale', '库存或清单已变化，请刷新预览。') : warning }}
    </div>
    <template v-if="plan">
      <div class="flex shrink-0 flex-wrap items-center gap-2 text-xs">
        <strong class="mr-auto font-mono text-sm text-text-main">{{ t('collection_plan.total', '启用 {from} → {to}', { from: plan.before.length, to: plan.next.length }) }}</strong>
        <button v-for="(title, key) in labels" :key="key" :data-order-tab="key" :aria-pressed="tab === key"
          class="rounded-lg border px-2.5 py-1.5 font-semibold disabled:opacity-40"
          :disabled="!plan[key].length" :class="tab === key ? 'border-accent-primary/50 bg-accent-primary/15 text-accent-primary' : 'border-border-base/10 text-text-soft'"
          @click="tab = key">{{ title }} {{ plan[key].length }}</button>
      </div>
      <div v-if="offSources" class="flex shrink-0 flex-wrap items-center gap-2 text-xs text-accent-warn">
        <span class="flex-1">{{ t('collection_plan.off', '部分来源未开启，默认跳过。开启会保存当前环境的来源设置。') }}</span>
        <button class="rounded-lg border border-accent-warn/40 px-2 py-1 disabled:opacity-40"
          :disabled="locked || stale" data-order-sources @click="load('enable')">{{ t('collection_plan.enable', '开启来源并重新预览') }}</button>
      </div>
      <div v-if="tab === 'skipped'" class="flex flex-wrap gap-2 text-xs text-text-dim">
        <span v-for="(n, reason) in counts" :key="reason">{{ reasons[reason] || reason }} {{ n }}</span>
      </div>
      <div :key="tab + mode" class="min-h-0 flex-1 overflow-y-auto rounded-xl border border-border-base/10 bg-bg-inset/50 custom-scrollbar">
        <div v-for="(row, i) in plan[tab]" :key="i" class="flex items-center gap-3 border-b border-border-base/5 px-4 py-2 text-xs">
          <span v-if="row.reason" class="w-32 shrink-0 text-accent-warn">{{ reasons[row.reason] || row.reason }}</span>
          <span v-else class="w-24 shrink-0 font-mono text-text-dim">{{ row.from || '—' }} → {{ row.to || '—' }}</span>
          <div class="min-w-0 flex-1">
            <div class="truncate font-semibold text-text-main">{{ row.token ? mods.displayModName(row.token) : childTitles.get(String(row.workshop_id)) || '—' }}</div>
            <div class="truncate select-text font-mono text-[0.69rem] text-text-dim">{{ row.token || row.workshop_id }}</div>
          </div>
          <span v-if="row.token" class="text-right" :class="tab === 'switched' ? 'text-accent-warn' : 'text-text-dim'">
            <template v-if="tab === 'switched'">{{ source(row.oldToken) }} → </template>{{ source(row.token) }}
          </span>
        </div>
      </div>
      <div class="flex shrink-0 flex-wrap items-center gap-2 text-xs">
        <span class="mr-auto" :class="plan.removed.length || plan.switched.length ? 'text-accent-warn' : 'text-text-dim'">
          {{ !plan.changed ? t('collection_plan.same', '没有需要调整的项目，原清单保持不变。') :
            t('collection_plan.notice', '仅修改平台工作清单。移出 {removed} 项，换源 {switched} 项，可撤销。', {removed:plan.removed.length,switched:plan.switched.length}) }}
        </span>
        <button v-if="missing.length" data-order-download :disabled="locked || stale || downloading"
          class="rounded-lg border border-accent-success/30 px-2.5 py-1.5 text-accent-success disabled:opacity-40"
          @click="load('download')">{{ downloading ? t('collection_plan.wait', '等待下载完成') : t('collection_plan.download', 'SteamCMD 补齐缺失项 ({n})',{n:missing.length}) }}</button>
      </div>
    </template>
    <div v-else class="flex flex-1 items-center justify-center text-xs text-text-dim">
      <LoaderCircle v-if="busy" class="size-5 animate-spin" />
    </div>
    <template #footer>
      <div class="flex items-center gap-2 text-xs">
        <button class="rounded-lg px-3 py-2 text-text-dim hover:bg-bg-overlay/5" @click="close">{{ t('common.action.cancel','取消') }}</button>
        <button :disabled="locked" class="mr-auto flex items-center gap-1 rounded-lg px-3 py-2 text-text-soft hover:bg-bg-overlay/5 disabled:opacity-40"
          data-order-refresh @click="load()"><RefreshCw class="size-3.5" :class="{'animate-spin':busy}" />{{ t('collection_plan.reload','刷新预览') }}</button>
        <button data-order-apply :disabled="locked || stale || !plan?.changed || downloading"
          class="rounded-lg px-4 py-2 font-bold disabled:opacity-40"
          :class="plan?.removed.length || plan?.switched.length ? 'bg-accent-warn text-on-accent-warn' : 'bg-accent-primary text-on-accent-primary'"
          @click="load('apply')">{{ t('collection_plan.apply','确认应用') }}</button>
      </div>
    </template>
  </CommonModalShell>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { ListOrdered, LoaderCircle, RefreshCw } from 'lucide-vue-next'
import { useToast } from 'vue-toastification'
import CommonModalShell from '../../../shared/components/modal/CommonModalShell.vue'
import { useConfirmStore } from '../../../shared/components/modal/confirmStore'
import { useAppStore } from '../../../app/stores/appStore'
import { useTaskStore } from '../../../app/stores/taskStore'
import { useModStore } from '../../mod/stores/modStore'
import { useProfileStore } from '../../profiles/profileStore'
import { useWorkspaceStore } from '../workspaceStore'
import { t } from '../../../shared/i18n.js'
import { applyCollectionPlan, planCollection } from '../lib/collectionPlan.js'

const props = defineProps({ downloadOnly: Boolean })
const emit = defineEmits(['close'])
const app = useAppStore()
const mods = useModStore()
const tasks = useTaskStore()
const profile = useProfileStore()
const ws = useWorkspaceStore()
const confirm = useConfirmStore()
const toast = useToast()
const mode = ref('intersection')
const tab = ref('skipped')
const busy = ref(false)
const downloading = ref(false)
const warning = ref('')
const snapshot = shallowRef(null)
const locked = computed(() => busy.value || mods.activeLocked || app.isScanRunning || ws.collections.isChildrenLoading)
const modes = computed(() => [
  { id:'intersection', label:t('collection_plan.intersection','仅调整已启用项'), hint:t('collection_plan.intersection_hint','仅重排交集，其他项原位不动，保留已选来源。') },
  { id:'merge', label:t('collection_plan.merge','保留并补入'), hint:t('collection_plan.merge_hint','按合集顺序补入可用项，保留其他 Mod 和已有来源。') },
  { id:'replace', label:t('collection_plan.replace','按合集替换'), hint:t('collection_plan.replace_hint','保留已启用的本体和 DLC，其余按合集选择副本并替换。') },
])
const labels = computed(() => ({
  added: t('collection_plan.added','新增'), removed: t('collection_plan.removed','移出'),
  switched: t('collection_plan.switched','换源'), moved: t('collection_plan.moved','移动'),
  kept: t('collection_plan.kept','原位保留'), skipped: t('collection_plan.skipped','跳过'),
}))
const reasons = computed(() => ({
  self: t('ui.collection.off_manager', '管理器来源未开启'),
  workshop: t('ui.collection.off_workshop', '工坊来源未开启'),
  missing: t('ui.collection.missing', '缺失'),
  trash: t('ui.collection.trash', '垃圾缓存'),
  disabled: t('ui.collection.disabled', '已禁用'),
  invalid: t('ui.collection.invalid', '文件无效或非 Mod'),
  duplicate: t('ui.collection.duplicate', '重复'),
  inactive: t('collection_plan.inactive', '未在启用列表'),
  unavailable: t('collection_plan.unavailable', '副本不可用'),
}))
function source(token) {
  const mod = mods.takeModById(token)
  if (!mod || mod.isMissing) return reasons.value.missing
  if (mod.disabled) return reasons.value.disabled
  if (mod.store === 'workshop') return 'Steam'
  if (mod.store === 'self') return t('collection_plan.manager', '管理器')
  if (mod.store === 'local') return t('collection_plan.local', '本地')
  return mod.store || ''
}

const profileId = () => profile.activeContext?.profile_id || profile.currentProfileId
const { activeChildren, activeDetails } = ws.collections
const environment = profileId()
const collectionName = activeDetails?.title || ''
const childTitles = new Map(activeChildren.map(item => [String(item.workshop_id), item.title]))
const children = () => activeChildren.map(({ workshop_id, package_id, item_type, consumer_app_id }) =>
  ({ workshop_id, package_id, item_type, consumer_app_id }))
let closed = false
const current = () => !closed && profileId() === environment &&
  ws.collections.activeChildren === activeChildren && ws.collections.activeDetails === activeDetails
const signature = computed(() => JSON.stringify([mods.dataVersion, mods.activeIds, children()]))
const stale = computed(() => snapshot.value && snapshot.value.signature !== signature.value)
const plan = computed(() => {
  const snap = snapshot.value
  return snap && planCollection(snap.active, snap.report, mode.value, id => snap.available.has(id))
})
const counts = computed(() => {
  const result = {}
  for (const row of plan.value?.skipped || []) result[row.reason] = (result[row.reason] || 0) + 1
  return result
})
const offSources = computed(() => counts.value.self || counts.value.workshop)
const missing = computed(() => [...new Set((plan.value?.skipped || [])
  .filter(item => item.reason === 'missing' && /^\d+$/.test(item.workshop_id)).map(row => row.workshop_id))])
watch(plan, value => {
  if (value) tab.value = ['removed','switched','added','moved','skipped','kept'].find(k => value[k].length) || 'skipped'
})

function close() {
  closed = true
  emit('close')
}
function escape(e) {
  if (e.key === 'Escape' && !confirm.isVisible) {
    e.stopImmediatePropagation()
    e.preventDefault()
    close()
  }
}
// After SteamCMD completes, the scanner may report files in a later event.
watch(() => [mods.dataVersion, app.isScanRunning], () => {
  if (!locked.value && current() && stale.value) void load()
})
watch(current, valid => { if (!valid) close() })
onMounted(() => {
  window.addEventListener('keydown', escape, true)
  void load(props.downloadOnly ? 'quickDownload' : 'preview')
})
onBeforeUnmount(() => {
  closed = true
  window.removeEventListener('keydown', escape, true)
})

async function download() {
  if (downloading.value || !missing.value.length) return
  downloading.value = true
  try {
    const result = await app.downloadWorkshopItems(missing.value)
    if (!result) return
    if (result.taskId) await tasks.waitForTaskCompletion(result.taskId)
  } catch {
    if (current()) toast.warning(t('collection_plan.incomplete','部分项目未完成，请检查任务记录。'))
  } finally {
    downloading.value = false
    if (current() && !locked.value) void load()
  }
}

async function load(action = 'preview') {
  const quick = action === 'quickDownload'
  if (busy.value || !current() || (!quick && (locked.value || !mods.allowActiveEdit()))) return
  const last = snapshot.value
  const selectedMode = mode.value
  busy.value = true
  warning.value = ''
  try {
    if (action === 'enable') {
      const options = {}
      if (counts.value.self) options.use_self_mods = true
      if (counts.value.workshop) options.use_workshop_mods = true
      if (!Object.keys(options).length) return
      await profile.updateProfile(environment, options, { preserveListState:true })
      if (!current() || mods.activeLocked) return
    }
    const signatureAtStart = signature.value
    const result = await window.pywebview.api.collection_resolve_load_order(children())
    if (!current() || (!quick && mods.activeLocked)) return
    if (result?.status !== 'success' || result.data.profile_id !== environment) throw new Error()
    if (signature.value !== signatureAtStart || app.isScanRunning || selectedMode !== mode.value) {
      warning.value = t('collection_plan.stale', '库存或清单已变化，请刷新预览。')
      return
    }
    const report = result.data
    const active = [...mods.activeIds]
    const available = new Set([...report.package_ids, ...active].filter(id => mods.hasRealModById(id)))
    const stamp = JSON.stringify([signatureAtStart, report, [...available]])
    snapshot.value = { signature:signatureAtStart, stamp, active, report, available }
    if ((action === 'apply' || action === 'download') && last?.stamp !== stamp) {
      warning.value = t('collection_plan.changed', '核对结果有变化，已更新预览，请重新确认。')
      return
    }
    if (action === 'download' || action === 'quickDownload') {
      if (!missing.value.length) {
        toast.info(t('collection_plan.no_missing','没有可补齐的缺失项，已跳过禁用、垃圾缓存和无效项目。'))
      } else {
        void download()
      }
      if (action === 'quickDownload') close()
      return
    }
    if (action !== 'apply' || !plan.value.changed) return
    const applied = await applyCollectionPlan(mods, plan.value, t('collection_plan.history','应用合集加载顺序'))
    if (!applied || !current()) return
    toast.success(t('collection_plan.applied','已更新工作清单，返回主界面可撤销或保存清单。'))
    close()
  } catch {
    if (current()) warning.value = t('ui.workspace.collection.apply_order.failed', '核对本地 Mod 失败，请刷新后重试。')
  } finally {
    busy.value = false
  }
}
</script>
