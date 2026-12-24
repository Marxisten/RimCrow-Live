<template>
  <div v-if="issue.cause === 'order'" class="mt-2 flex flex-wrap items-center gap-2">
    <button type="button" data-log-sort :disabled="busy || !!hint" @click="preview"
      class="inline-flex items-center gap-1.5 rounded-md border border-accent-primary/30 bg-accent-primary/10 px-2.5 py-1 text-xs font-medium text-accent-primary hover:bg-accent-primary/20 disabled:cursor-not-allowed disabled:opacity-50">
      <ListOrdered class="size-4" />{{ label }}
    </button>
    <span v-if="hint" class="text-xs text-text-dim" data-log-sort-hint>{{ hint }}</span>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue'
import { ListOrdered } from 'lucide-vue-next'
import { useAppStore } from '../../app/stores/appStore'
import { useModStore } from '../mod/stores/modStore'
import { useProfileStore } from '../profiles/profileStore'
import { useConfirmStore } from '../../shared/components/modal/confirmStore'
import { isSectionHeaderTitle, toast } from '../../shared/lib/common'
import { t } from '../../shared/i18n.js'
import { planLogOrder } from './logIssueOrder.js'

const props = defineProps({ issue: { type: Object, required: true } })
const emit = defineEmits(['applied'])
const app = useAppStore()
const mods = useModStore()
const profiles = useProfileStore()
const confirm = useConfirmStore()
const busy = ref(false)
let disposed = false
onBeforeUnmount(() => { disposed = true })

const label = computed(() => t('ui.log_sort.label', 'AI 局部排序'))
function resolve(token) {
  const mod = mods.takeModById(token)
  if (!mod) return null
  return {
    name: mod.name, source: mod.source, path: mod.path, disabled: mod.disabled,
    isMissing: mod.isMissing || mod.has_package_conflict, locked: mod.locked || mod.is_locked || mod.isLocked,
    section: isSectionHeaderTitle(mod.name) || isSectionHeaderTitle(mod.alias_name),
  }
}

const plan = computed(() => planLogOrder(mods.activeIds, props.issue, resolve))
const hint = computed(() => {
  if (mods.activeLocked) return t('ui.log_sort.locked', '游戏启动或运行期间，启用列表已锁定。')
  if (app.isLoading || app.isScanRunning || mods.isApplyingListHistory || mods.isDraggingMod)
    return t('ui.log_sort.busy', '请等待列表操作结束。')
  switch (plan.value.error) {
    case 'missing': return t('ui.log_sort.missing', '建议涉及未启用或缺失的 Mod，请先核对当前列表。')
    case 'protected': return t('ui.log_sort.protected', '建议涉及受保护的条目或分组标题，无法应用。')
    case 'invalid': return t('ui.log_sort.invalid', '排序建议有歧义或存在循环，请手动核对。')
    case 'empty': return t('ui.log_sort.empty', '缺少明确的先后顺序，请手动核对。')
    case 'done': return t('ui.log_sort.done', '当前顺序已满足建议。')
    default: return ''
  }
})

// Confirm only the exact list, environment and proposal that were previewed.
const signature = () => JSON.stringify([
  profiles.activeContext?.profile_id || profiles.currentProfileId, mods.dataVersion,
  mods.activeLoadVersionToken, mods.activeIds, props.issue, plan.value,
])
async function preview() {
  if (busy.value || hint.value || !mods.allowActiveEdit()) return
  busy.value = true
  try {
    const before = signature()
    const { ids, changes } = plan.value
    const message = [
      ...changes.map(row => `${row.name}   #${row.from} → #${row.to}`),
      '',
      t('ui.log_sort.preview', '只调整当前启用列表中的位置，不会启停 Mod 或自动保存。可一次撤销。'),
    ].join('\n')
    const ok = await confirm.confirmAction(label.value, message, {
      type: 'info', confirmText: t('ui.log_sort.apply', '确认调整'),
    })
    if (!ok || disposed) return
    if (hint.value || signature() !== before || !mods.allowActiveEdit()) {
      toast.warning(t('ui.log_sort.stale', '列表或建议已变化，本次未应用。请重新预览。'))
      return
    }
    await mods.runListHistoryTransaction({
      type: 'ai-log-order', label: label.value, trackedModIds: changes.map(row => row.token),
    }, () => { mods.activeIds = ids })
    emit('applied', changes.map(row=>row.token))
    toast.success(t('ui.log_sort.applied', '已调整启用顺序，尚未保存。'))
  } finally {
    busy.value = false
  }
}
</script>
