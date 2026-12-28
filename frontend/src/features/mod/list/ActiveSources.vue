<template>
  <button type="button" data-source-open :disabled="mods.activeLocked"
    class="inline-flex items-center gap-1 whitespace-nowrap rounded-md border border-accent-success/30 bg-bg-inset/50 px-2 py-0.5 text-xs font-semibold tracking-normal text-accent-success transition-colors hover:bg-accent-success/15 disabled:opacity-50"
    :title="t('sourceSwitch.hint', '在本地和线上副本之间切换，保留启用位置')"
    @click.stop="mods.openSourceSwitch(mods.selectedActiveTokens.length > 1 ? 'selected' : 'all')">
    <ArrowLeftRight class="size-3.5" />{{ t('sourceSwitch.title', '切换来源') }}
    <span v-if="mods.activeSourcePlan.swap.length" class="tabular-nums">{{ mods.activeSourcePlan.swap.length }}</span>
  </button>
  <Teleport to="body">
    <div v-if="feedback && !opened" role="status"
      class="pointer-events-none fixed bottom-12 left-1/2 z-40 -translate-x-1/2 rounded-lg border border-accent-success/40 bg-bg-surface px-4 py-2 text-sm font-medium text-accent-success shadow-lg">
      {{ feedback }}
    </div>
  </Teleport>
  <CommonModalShell :show="opened" size="compact" :title="t('sourceSwitch.title', '切换来源')"
    :description="t('sourceSwitch.hint', '在本地和线上副本之间切换，保留启用位置')"
    content-class="flex flex-col" @close="close">
    <template #icon><ArrowLeftRight class="size-5" /></template>
    <div v-if="opened" data-source-dialog class="space-y-3 overflow-y-auto px-5 py-4 text-sm text-text-main">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="inline-flex rounded-lg border border-border-base/10 bg-bg-inset p-1">
          <button v-for="item in scopes" :key="item.id" type="button" :data-source-scope="item.id"
            :aria-pressed="scope === item.id" :disabled="!item.count || busy"
            class="rounded-md px-3 py-1 text-sm font-semibold tabular-nums disabled:opacity-45"
            :class="scope === item.id ? 'bg-accent-primary text-on-accent-primary' : 'text-text-dim hover:text-text-main'"
            @click="mods.sourceSwitchScope = item.id">{{ item.label }} {{ item.count }}</button>
        </div>
        <span class="text-xs font-semibold tabular-nums text-text-soft">
          {{ t('sourceSwitch.paired', '可切换 {n} 项', {n:plan.swap.length}) }}
        </span>
      </div>
      <div v-if="closedSource" class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-accent-primary/20 bg-accent-primary/5 px-3 py-2.5">
        <div class="min-w-44 flex-1">
          <p class="font-semibold text-accent-primary">{{ closedSource.label }}</p>
          <p class="mt-1 text-xs leading-5 text-text-soft" data-source-hidden>
            <span v-if="hiddenCount !== null">{{ t('sourceSwitch.hidden', '开启后预计另有 {n} 项可切换。', {n:hiddenCount}) }}</span>
            {{ t('sourceSwitch.enableHint', '会保存此环境的来源设置，保留当前选择。') }}
          </p>
        </div>
        <button type="button" data-source-enable :disabled="locked" @click="enable"
          class="rounded-lg border border-accent-primary/40 px-3 py-1.5 text-xs font-semibold text-accent-primary hover:bg-accent-primary/15 disabled:opacity-50">
          {{ closedSource.action }}
        </button>
      </div>
      <div v-if="plan.swap.length" class="overflow-hidden rounded-xl border border-border-base/15 bg-bg-inset/50">
        <div class="flex items-center justify-between gap-2 border-b border-border-base/10 px-3 py-2">
          <label class="flex items-center gap-2 font-semibold tabular-nums">
            <input type="checkbox" data-source-check-all :checked="!!checked.length && checked.length === filtered.length"
              :indeterminate="!!checked.length && checked.length !== filtered.length" :disabled="locked || !filtered.length"
              class="size-4 accent-accent-primary" @change="checkMatches($event.target.checked)" />
            {{ query ? t('sourceSwitch.matches', '匹配 {total} 项，已勾选 {n} 项', {total:filtered.length,n:checked.length})
              : t('sourceSwitch.checked', '已勾选 {n} 项', {n:checked.length}) }}
          </label>
          <div v-if="plan.swap.length > 8" class="flex min-w-0 max-w-[53%] items-center gap-1.5 rounded-lg bg-bg-inset px-2 py-1 text-xs text-text-dim">
            <Search class="size-3.5 shrink-0" />
            <input v-model.trim="query" type="search" class="min-w-0 flex-1 bg-transparent text-text-main outline-none"
              :placeholder="t('sourceSwitch.search', '查找名称或包名')" />
          </div>
          <span v-else class="text-xs text-text-dim">{{ t('sourceSwitch.current', '当前来源') }}</span>
        </div>
        <div class="max-h-[min(34vh,320px)] divide-y divide-border-base/5 overflow-y-auto" :key="scope">
          <label v-for="row in filtered.slice(0,limit)" :key="row.id" :data-source-row="row.id"
            class="flex cursor-pointer items-center gap-2 px-3 py-2 hover:bg-bg-overlay/5">
            <input v-model="chosen" :value="row.id" type="checkbox" class="size-4 shrink-0 accent-accent-primary" :disabled="locked" />
            <span class="w-9 shrink-0 text-xs tabular-nums text-text-dim">#{{ row.index }}</span>
            <span class="min-w-0 flex-1 truncate font-medium" :title="row.original + ' · ' + row.id">{{ row.name }}</span>
            <span v-if="row.outdated" class="text-xs text-accent-warn">{{ t('sourceSwitch.different', '副本有差异') }}</span>
            <span class="inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium"
              :class="row.online ? 'bg-accent-primary/10 text-accent-primary' : 'bg-accent-success/10 text-accent-success'">
              <component :is="row.online ? Cloud : Folder" class="size-3.5" />
              {{ row.online ? t('ui.mod_list.source.online', '线上') : t('ui.mod_list.source.local', '本地') }}
            </span>
          </label>
          <button v-if="filtered.length > limit" type="button" @click="limit += 60"
            class="w-full py-2 text-xs text-accent-primary">{{ t('sourceSwitch.more', '显示更多') }}</button>
          <div v-if="!filtered.length" class="py-5 text-center text-text-dim">{{ t('sourceSwitch.noMatch', '没有匹配项') }}</div>
        </div>
      </div>
      <p v-else-if="!closedSource || hiddenCount === 0" class="rounded-lg bg-bg-inset/50 p-3 text-text-soft">
        {{ t('sourceSwitch.empty', '没有可互换的副本。仅有线上版时，可右键选择「本地化共存模组」。') }}
      </p>
      <div class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-text-dim">
        <span v-if="plan.onlineOnly" :title="t('sourceSwitch.create', '需要新副本时，在列表中选中线上项，右键选择「本地化共存模组」。')">
          {{ t('sourceSwitch.onlyOnline', '仅线上 {n}', {n:plan.onlineOnly}) }}
        </span>
        <span v-if="plan.localOnly">{{ t('sourceSwitch.onlyLocal', '仅本地 {n}', {n:plan.localOnly}) }}</span>
        <span v-if="plan.skipped">{{ t('sourceSwitch.skipped', '本体、扩展包或不可用 {n}', {n:plan.skipped}) }}</span>
      </div>
    </div>
    <template #footer>
      <div class="space-y-2">
        <p class="text-xs leading-5" :class="mods.activeLocked ? 'text-accent-warn' : 'text-text-dim'">
          {{ mods.activeLocked ? t('ui.mod_list.running_lock', '运行中 · 已锁定')
            : t('sourceSwitch.notice', '只更换已勾选项的来源，不复制文件。可整批撤销，完成后请保存清单。') }}
        </p>
        <div class="grid grid-cols-3 gap-2">
          <button v-for="action in actions" :key="action.id" type="button" :data-source-action="action.id"
            class="flex flex-wrap items-center justify-center gap-1 rounded-lg border px-2 py-2 text-sm font-semibold transition-colors disabled:cursor-not-allowed disabled:opacity-40"
            :class="action.style" :disabled="locked || !action.ids.length" @click="apply(action)">
            <component :is="action.icon" class="size-4" />{{ action.label }}
            <span class="tabular-nums">{{ action.ids.length }}</span>
          </button>
        </div>
      </div>
    </template>
  </CommonModalShell>
</template>

<script setup>
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {ArrowLeftRight, Cloud, Folder, Search} from 'lucide-vue-next'
import {useAppStore} from '../../../app/stores/appStore'
import {useProfileStore} from '../../profiles/profileStore'
import {useModStore} from '../stores/modStore'
import {useTitleStore} from '../stores/titleStore'
import {listModTitle} from '../lib/modTitles.js'
import {isSteamPackageToken, normalizePackageId} from '../lib/modIdentity'
import CommonModalShell from '../../../shared/components/modal/CommonModalShell.vue'
import {t} from '../../../shared/i18n.js'

const mods = useModStore(), profile = useProfileStore(), app = useAppStore()
const titles = useTitleStore()
const scope = computed(() => mods.sourceSwitchScope)
const opened = computed(() => !!scope.value)
const profileId = computed(() => profile.activeContext?.profile_id || profile.currentProfileId)
const busy = ref(false), chosen = ref([]), query = ref(''), limit = ref(60)
const feedback = ref('')
watch(() => mods.listHistoryUndoStack.at(-1), (entry, _, onCleanup) => {
  feedback.value = ''
  if (mods.canRedoListHistory || !entry?.type?.startsWith('coexist-source-')) return
  feedback.value = entry.label
  const timer = setTimeout(() => { feedback.value = '' }, 2300)
  onCleanup(() => clearTimeout(timer))
})
const locked = computed(() => busy.value || mods.activeLocked || app.isLoading)
const scopes = computed(() => [
  {id:'all',label:t('sourceSwitch.all', '全部启用'),count:mods.activeIds.length},
  {id:'selected',label:t('sourceSwitch.selected', '已选中'),count:mods.selectedActiveTokens.length},
])
const plan = computed(() => scope.value === 'selected' ? mods.selectedActiveSourcePlan : mods.activeSourcePlan)
const close = () => { mods.sourceSwitchScope = '' }
watch(profileId, close)
onBeforeUnmount(close)
watch(scope, () => {
  query.value = ''
  limit.value = 60
  chosen.value = opened.value ? [...plan.value.swap] : []
})
// Keep manual exclusions across scans. A new pair should never silently join a batch.
watch(() => opened.value && plan.value.swap, available => {
  if (!available) return
  const kept = new Set(chosen.value)
  chosen.value = available.filter(id => kept.has(id))
})
watch(query, () => { limit.value = 60 })
const filtered = computed(() => {
  const positions = new Map(mods.activeIds.map((id, index) => [id, index+1]))
  const q = query.value.toLowerCase()
  return plan.value.swap.map(id => {
    const mod = mods.takeModById(id)
    return {
      id, index:positions.get(id), name:listModTitle(mod,titles.chinese) || id,
      original:mod.name || id, translated:mod.title_zh || mod.previous_title_zh || '', online:isSteamPackageToken(id),
      outdated:mod.coexist_sync_state === 'outdated',
    }
  }).filter(row => !q || [row.name,row.id,row.original,row.translated].some(text => text.toLowerCase().includes(q)))
})
const matches = computed(() => new Set(filtered.value.map(row => row.id)))
const checked = computed(() => chosen.value.filter(id => matches.value.has(id)))
const checkMatches = yes => {
  chosen.value = chosen.value.filter(id => !matches.value.has(id))
  if (yes) chosen.value.push(...matches.value)
}
const actions = computed(() => [
  {id:'local',icon:Folder,label:t('sourceSwitch.local', '切为本地'),ids:checked.value.filter(isSteamPackageToken),
    style:'border-accent-success/35 bg-accent-success/10 text-accent-success enabled:hover:bg-accent-success/20'},
  {id:'steam',icon:Cloud,label:t('sourceSwitch.steam', '切为线上'),ids:checked.value.filter(id => !isSteamPackageToken(id)),
    style:'border-accent-primary/35 bg-accent-primary/10 text-accent-primary enabled:hover:bg-accent-primary/20'},
  {id:'swap',icon:ArrowLeftRight,label:t('sourceSwitch.swap', '逐项互换'),ids:checked.value,
    style:'border-border-base/20 bg-bg-overlay/5 text-text-main enabled:hover:bg-bg-overlay/10'},
])
const apply = async action => {
  if (locked.value || !action.ids.length) return
  busy.value = true
  try {
    if (await mods.switchActiveSources(action.id, action.ids)) {
      close()
    }
  } finally { busy.value = false }
}

const closedSource = computed(() => {
  const ctx = profile.activeContext || {}
  if (!ctx.use_self_mods && app.settings.self_mods_path) {
    return {key:'use_self_mods',label:t('sourceSwitch.offLocal', '当前环境未开启本地存储'),
      action:t('ui.mod_list.source.enable_self', '启用本地存储')}
  }
  const online = ctx.runtime_capabilities?.workshop_detection_enabled ?? (ctx.prefer_steam_launch || ctx.use_workshop_mods)
  if (!online && app.settings.workshop_mods_path) {
    return {key:'use_workshop_mods',label:t('sourceSwitch.offSteam', '当前环境未开启工坊来源'),
      action:t('ui.mod_list.source.enable_online', '启用工坊来源')}
  }
  return null
})
const preview = ref(null)
const hiddenCount = computed(() => {
  if (!preview.value) return null
  const already = new Set(plan.value.swap.map(normalizePackageId))
  const ids = scope.value === 'selected' ? mods.selectedActiveTokens : mods.activeIds
  return ids.map(normalizePackageId).filter(pid => !already.has(pid) && preview.value.has(pid)).length
})
watch([opened,profileId,() => closedSource.value?.key], async ([show,id,key], _, onCleanup) => {
  preview.value = null
  if (!show || !key || !id) return
  let stale = false
  onCleanup(() => { stale = true })
  try {
    const result = await window.pywebview.api.mods_preview_source_pairs()
    if (!stale && result?.status === 'success' && result.data?.profile_id === id) {
      preview.value = new Set(result.data.package_ids)
    }
  } catch { /* The actual refresh remains authoritative when preview is unavailable. */ }
})
const enable = async () => {
  const option = closedSource.value
  const id = profileId.value, previous = scope.value
  if (!id || !option || locked.value) return
  const keep = new Set(chosen.value)
  const excluded = new Set(plan.value.swap.filter(token => !keep.has(token)).map(normalizePackageId))
  busy.value = true
  try {
    await profile.updateProfile(id, {[option.key]:true}, {preserveListState:true})
    if (profileId.value === id && previous === scope.value) {
      chosen.value = plan.value.swap.filter(token => !excluded.has(normalizePackageId(token)))
    }
  } finally { busy.value = false }
}
</script>
