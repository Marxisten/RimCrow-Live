<template>
  <section class="flex h-full min-h-0 flex-col overflow-hidden rounded-t-2xl border-2 border-accent-warn/20 bg-bg-surface/40">
    <header class="flex h-8 shrink-0 items-center justify-between bg-accent-warn/10 px-3 text-accent-warn">
      <Trash2 class="size-4" />
      <label class="inline-flex gap-1 text-xs"><input type="checkbox" :checked="allReady" :disabled="busy || !ready.length" @change="chooseReady($event.target.checked)" />{{ t('batch.trash.ready', '可恢复') }} {{ ready.length }}/{{ filtered.length }}</label>
      <button class="text-xs font-bold text-accent-primary disabled:opacity-40" :disabled="busy || !marked.length" @click="restoreBatch">{{ t('batch.trash.restore', '恢复所选') }} ({{ marked.length }})</button>
    </header>
    <div class="space-y-2 border-b border-border-base/10 p-2">
      <p class="text-xs leading-relaxed text-text-dim">{{ t('ui.trash.help', '文件保留 15 天，到期自动永久删除。屏蔽记录会保留，防止 Steam 下载后自动加回。恢复不会改变订阅。') }}</p>
      <input v-model.trim="query" :placeholder="t('ui.trash.search', '搜索名称、包名或工坊 ID')" class="w-full rounded-lg border border-border-base/10 bg-bg-inset px-2 py-1.5 text-xs text-text-main" />
    </div>
    <div class="min-h-0 flex-1 overflow-y-auto">
      <p v-if="summary" class="text-xs text-accent-warn p-2">{{ summary }}</p>
      <p v-if="!filtered.length" class="p-5 text-center text-xs text-text-dim">{{ t('ui.trash.empty', '没有符合条件的缓存记录') }}</p>
      <article v-for="item in filtered" :key="item.id" class="space-y-1 border-b border-border-base/10 p-3 text-xs hover:bg-bg-overlay/10">
        <div class="flex items-center justify-between gap-2">
          <input v-model="marked" type="checkbox" :aria-label="item.name || item.package_id" :value="item.id" :disabled="busy || item.condition !== 'ready'" />
          <strong class="mr-auto truncate text-sm text-text-main" :title="item.name">{{ item.name || item.package_id }}</strong>
          <button class="flex shrink-0 items-center gap-1 rounded-lg bg-accent-primary/10 px-2 py-1 text-accent-primary hover:bg-accent-primary/20 disabled:opacity-40"
            :disabled="busy || (item.condition !== 'ready' && !item.expired) || item.interrupted" @click="restore(item)">
            <Undo2 class="size-3.5" />
            {{ item.expired ? t('ui.trash.release', '解除屏蔽') : t('ui.trash.restore', '恢复') }}
          </button>
        </div>
        <div class="truncate text-text-dim">{{ item.package_id }} {{ item.workshop_id }}</div>
        <div class="truncate text-text-dim" :title="item.path">{{ item.path }}</div>
        <div class="text-accent-warn">
          <span v-if="item.condition === 'occupied'">{{ t('batch.trash.occupied','原路径已占用，不覆盖') }} · </span>
          <span v-else-if="item.condition === 'invalid'">{{ t('batch.trash.invalid','记录异常，请核对路径或文件权限') }} · </span>
          <template v-if="item.interrupted">{{ t('ui.trash.interrupted', '移动中断，已保留副本，请检查缓存目录。') }}</template>
          <template v-else-if="item.expired">{{ t('ui.trash.expired', '文件已过期删除，仅保留屏蔽记录') }}</template>
          <template v-else>{{ t('ui.trash.deadline', '剩余 {days} 天，{date} 删除', { days: Math.max(0, Math.ceil((item.expires_at - now) / 86400)), date: new Date(item.expires_at * 1000).toLocaleString() }) }}</template>
        </div>
      </article>
    </div>
  </section>
</template>

<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { Trash2, Undo2 } from 'lucide-vue-next'
import { useToast } from 'vue-toastification'
import { useAppStore } from '../../app/stores/appStore'
import { useModStore } from './stores/modStore'
import { t } from '../../shared/i18n.js'

const app = useAppStore()
const mods = useModStore()
const toast = useToast()
const entries = ref([])
const busy = ref(false)
const now = ref(Date.now() / 1000)
const query = ref('')
const filtered = computed(() => entries.value.filter(item =>
  [item.name, item.package_id, item.workshop_id, item.path].some(value =>
    String(value || '').toLowerCase().includes(query.value.toLowerCase()))))

const summary = ref('')
const marked = ref([])
const ready = computed(() => filtered.value.filter(i => i.condition === 'ready').map(i => i.id))
const allReady = computed(() => !!ready.value.length && ready.value.every(id => marked.value.includes(id)))
function chooseReady(add) {
  marked.value = add ? [...new Set([...marked.value, ...ready.value])] : marked.value.filter(id => !ready.value.includes(id))
}
async function restoreBatch() {
  if (busy.value || !marked.value.length) return
  busy.value = true
  const ids = [...marked.value]
  try {
    const r = await window.pywebview.api.mods_trash_restore_selected(ids)
    if (r.status !== 'success') throw Error(r.message)
    marked.value = ids.filter(id => r.data[id] !== 'restored')
    const ok = ids.length - marked.value.length
    summary.value = t('batch.trash.done','已恢复 {ok} 项，未恢复 {failed} 项。', { ok, failed: marked.value.length })
    if (ok) await app.requestModScan({ preserveListState: true, forceCoreRefresh: true })
  } catch {
    toast.error(t('ui.trash.restore_failed', '操作失败，原文件未覆盖。'))
  } finally {
    busy.value = false
    await refresh()
  }
}

let timer
let version = 0
const refresh = async () => {
  const request = ++version
  try {
    const res = await window.pywebview.api.mods_trash_list()
    if (request === version && res.status === 'success') {
      entries.value = res.data
      marked.value = marked.value.filter(id => res.data.some(row => row.id === id && row.condition === 'ready'))
      now.value = Date.now() / 1000
    }
  } catch {
    toast.error(t('ui.trash.load_failed', '读取垃圾缓存失败。'))
  }
}
const restore = async item => {
  if (busy.value) return
  busy.value = true
  try {
    const res = await window.pywebview.api.mods_trash_restore(item.id, item.expired)
    if (res.status !== 'success') {
      toast.warning(res.message || t('ui.trash.restore_failed', '操作失败，原文件未覆盖。'))
      return
    }
    toast.success(item.expired ? t('ui.trash.released', '已解除屏蔽。') : t('ui.trash.restored', '已恢复至原位置。'))
    await app.requestModScan({ preserveListState: true, forceCoreRefresh: true })
  } catch {
    toast.error(t('ui.trash.restore_failed', '操作失败，原文件未覆盖。'))
  } finally {
    busy.value = false
    await refresh()
  }
}
watch(() => mods.dataVersion, refresh)
onMounted(() => {
  refresh()
  timer = setInterval(refresh, 60000)
})
onUnmounted(() => clearInterval(timer))
</script>
