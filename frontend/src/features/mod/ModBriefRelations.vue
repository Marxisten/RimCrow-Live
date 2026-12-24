<template>
  <div v-if="rows.length || mod?.brief_has_links || brief.links" class="space-y-1" data-brief-mentions>
    <div class="mb-1 text-[0.7rem] font-bold tracking-wider text-text-dim">{{ t('ui.brief.mentions', '简介提及的 Mod') }}</div>
    <div v-if="mod?.brief_has_links || brief.links" class="space-y-1 text-xs text-text-dim">
      <div class="flex items-center justify-between gap-2">
        <span class="truncate" data-brief-links-status>
          {{ jobs.loadingLinks.has(mod?.path_hash) ? t('ui.brief.fetch_links', '正在读取 Steam 链接…')
            : brief.links_pending ? t('ui.brief.links_pending', '链接待审计') : t('ui.brief.link_count', '已匹配 {count} 个工坊项目', {count: brief.links?.items?.length || 0}) }}
        </span>
        <button type="button" @click.stop="jobs.fetchLinks(mod, true)" data-brief-links-refresh
          :disabled="jobs.loadingLinks.has(mod?.path_hash) || jobs.runningIds.has(mod?.path_hash) || jobs.queuedIds.has(mod?.path_hash)"
          class="shrink-0 text-accent-primary hover:underline disabled:opacity-40">{{ t('ui.brief.refresh_links', '刷新链接') }}</button>
      </div>
      <button v-for="topic in brief.links?.topics || []" type="button" data-brief-topic :key="topic.url"
        @click.stop="app.openUrl(topic.url)" :title="topic.url" class="flex w-full items-center gap-1 text-accent-primary">
        <SquareArrowOutUpRight class="size-3.5 shrink-0" />
        <span class="truncate">{{ topic.title || t('ui.brief.discussion', 'Steam 讨论帖') }}</span>
        <span class="ml-auto shrink-0 text-text-dim">HTTP · {{ topic.excluded ? t('ui.brief.skipped_topic', '仅链接') : topic.count }}</span>
      </button>
      <div v-if="brief.links?.incomplete" class="text-accent-warn">{{ t('ui.brief.links_incomplete', '部分链接暂不可用，已保留可用资料。') }}</div>
      <div v-if="brief.links?.truncated">{{ t('ui.brief.links_limited', '已达到本次链接或文本上限，部分内容未审计。') }}</div>
    </div>
    <div v-for="row in visible" :key="row.key" :data-brief-relation="row.kind"
      class="flex items-center gap-1.5 rounded-sm border-l-2 bg-bg-deep/95 p-1.5 text-xs"
      :class="row.kind === 'conflicts' ? 'border-accent-danger' : 'border-accent-primary'">
      <span class="shrink-0 rounded px-1 py-0.5 text-[0.65rem] font-semibold"
        :class="row.kind === 'conflicts' ? 'text-accent-danger bg-accent-danger/10'
          : row.relation === 'compatible' ? 'text-accent-success bg-accent-success/10'
          : row.relation === 'uncertain' ? 'text-accent-warn bg-accent-warn/10' : 'text-accent-primary bg-accent-primary/10'">
        {{ relationLabel(row) }}
      </span>
      <div class="min-w-0 flex-1 text-text-soft" :title="[row.name, row.evidence].filter(Boolean).join('\n')">
        <div class="truncate">{{ row.status === 'installed' ? mods.displayModName(row.pid) : row.name }}</div>
        <div v-if="row.condition" class="mt-0.5 break-words text-[0.68rem] text-accent-warn">{{ row.condition }}</div>
      </div>
      <span v-if="row.origin" class="text-[0.6rem] text-text-dim">{{ row.origin.toUpperCase() }}</span>
      <ModRelationStatus v-if="row.status === 'installed'" :enabled="mods.isPackageActive(row.pid)" />
      <span v-else :data-relation-state="row.status"
        class="shrink-0 rounded border px-1.5 py-0.5 text-[0.65rem] font-medium"
        :class="row.status === 'missing' ? 'text-accent-danger border-accent-danger/30 bg-accent-danger/10' : 'text-text-dim border-border-base/20'">
        {{ row.status === 'missing' ? t('ui.brief.unknown', '未知')
          : row.status === 'disabled' ? t('ui.mod_conflicts.disabled', '已禁用') : t('ui.brief.check_identity', '待核对') }}
      </span>
      <button v-if="row.kind!=='conflicts' && row.status==='installed' && !mods.isPackageActive(row.pid)" type="button" class="shrink-0 text-accent-success disabled:opacity-40" :disabled="mods.activeLocked || app.isScanRunning" @click.stop="enableRelated(row)">{{ t('ui.local_versions.enable','启用') }}</button>
      <button v-else-if="row.kind!=='conflicts' && row.status==='missing' && row.pageId && row.target && !row.target.search" type="button" class="shrink-0 text-accent-primary disabled:opacity-40" :disabled="!!submitting || mods.activeLocked" @click.stop="subscribeRelated(row)">{{ t('desk.subscribe','订阅') }}</button>
      <button v-if="row.status === 'installed' || row.disabledHash" type="button" data-brief-locate
        class="shrink-0 hover:text-accent-primary" @click.stop="mods.revealModReference(row.pid, { workshopId: row.linkedId, disabledHash: row.disabledHash })"
        :aria-label="t('tooltip.mod_details.locate_mod', '定位Mod位置')" :title="t('tooltip.mod_details.locate_mod', '定位Mod位置')">
        <Crosshair class="size-4" />
      </button>
      <button v-if="row.target" type="button" :data-brief-steam="row.target.search ? 'search' : 'direct'"
        class="flex shrink-0 items-center gap-1 text-[0.65rem] text-accent-primary hover:underline"
        :aria-label="navigationLabel(row)" :title="navigationLabel(row) + '\n' + row.target.url"
        @click.stop="app.openUrl(row.target.url)"
        @mousedown.middle.stop.prevent
        @click.middle.stop.prevent="row.target.search ? app.openUrl(row.target.url) : app.openSteamWorkshopUrl(row.target.url)">
        <template v-if="row.target.search"><Search class="size-3.5" />{{ t('ui.brief.steam_search', 'Steam 搜索') }}</template>
        <template v-else>
          <span v-if="row.status === 'missing' && row.kind !== 'links'">Steam</span>
          <SquareArrowOutUpRight class="size-4" />
        </template>
      </button>
    </div>
    <button v-if="rows.length > 6" class="text-accent-primary text-xs w-full py-1" @click="expanded = !expanded">
      {{ expanded ? t('common.action.collapse', '收起') : t('ui.mod_details.expand_all_count', '展开全部 ({count})', { count: rows.length }) }}
    </button>
  </div>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { Crosshair, Search, SquareArrowOutUpRight } from 'lucide-vue-next'
import { useAppStore } from '../../app/stores/appStore'
import { useModStore } from './stores/modStore'
import { useBriefStore } from './stores/briefStore'
import { briefWorkshopTarget, resolveBriefTags } from './lib/briefInventory.js'
import { t } from '../../shared/i18n.js'
import ModRelationStatus from './ModRelationStatus.vue'
import {useConfirmStore} from '../../shared/components/modal/confirmStore'
import {useWorkspaceStore} from '../workspace/workspaceStore'
import {toast} from '../../shared/lib/common'

const props = defineProps({ mod: Object, brief: { type: Object, required: true } })
const mods = useModStore()
const app = useAppStore()
const jobs = useBriefStore()
const rows = computed(() => resolveBriefTags(props.brief, jobs.index))
const targets = ref(new Map())
const queries = computed(() => rows.value.filter(row => row.workshopQuery))
// Reuse the existing brief. Never persist a cache lookup as an AI or installation result.
watch([() => props.mod?.path_hash, () => JSON.stringify(queries.value.map(r => r.workshopQuery))], (_, __, onCleanup) => {
  targets.value = new Map()
  const batch = queries.value
  const api = window.pywebview?.api
  if (!batch.length || !api?.mod_brief_workshop_targets) return
  let cancelled = false
  const timer = window.setTimeout(async () => {
    try {
      const res = await api.mod_brief_workshop_targets(batch.map(row => row.workshopQuery))
      if (cancelled || res?.status !== 'success' || !Array.isArray(res.data) || res.data.length !== batch.length) return
      targets.value = new Map(batch.map((row, i) => [row.key, res.data[i]]))
    } catch { /* The scoped Workshop search remains available offline. */ }
  }, 60)
  onCleanup(() => { cancelled = true; window.clearTimeout(timer) })
}, { immediate: true })

function navigationLabel(row) {
  const label = row.target.search ? t('ui.brief.steam_search', 'Steam 搜索')
    : t('ui.brief.open_steam', '打开 Steam 工坊页面（中键在 Steam 客户端打开）')
  return label + ' · ' + row.name
}
function relationLabel(row) {
  if (row.kind === 'links') return 'Steam'
  if (row.kind === 'conflicts') return row.condition
    ? t('ui.brief.conditional', '条件冲突') : t('ui.brief.conflicts', '冲突')
  if (row.relation === 'compatible') return t('ui.brief.compatible', '兼容')
  if (row.relation === 'uncertain') return t('ui.brief.uncertain', '未确定')
  return t('ui.brief.related', '关联')
}
const expanded = ref(false)
const submitting=ref('')
async function enableRelated(row){
  if(!row.pid || mods.isPackageActive(row.pid) || row.kind==='conflicts')return
  const variant=mods.allModsMap.get(row.pid)?.coexist_workshop_variant
  const token=variant && row.linkedId && String(variant.workshop_id)===row.linkedId ? row.pid+'_steam' : row.pid
  if(mods.hasRealModById(token))await mods.changeModsActive([token],true)
}
async function subscribeRelated(row){
  const id=String(row.pageId||'')
  if(submitting.value||!/^\d+$/.test(id)||row.kind==='conflicts')return
  const profile=mods.inventoryProfileId, owner=props.mod.path_hash
  submitting.value=id
  try{
    const ok=await useConfirmStore().confirmAction(t('desk.subscribe','订阅'),row.name+' · Steam #'+id,{type:'info'})
    if(!ok)return
    const work=useWorkspaceStore()
    const [r]=await Promise.all([window.pywebview.api.mods_trash_list(),work.ensureLibrariesLoaded({force:true})])
    if(owner!==props.mod?.path_hash||profile!==mods.inventoryProfileId||mods.activeLocked)return
    if(r.status!=='success'||[...r.data,...mods.disabledMods].some(i=>String(i.workshop_id)===id)
      ||work.installedAllIds.has(id)||work.subscribedWorkshopIds.has(id)||mods.hasInstalledWorkshopId(id)){
      toast.info(t('desk.skip','已安装、已订阅、被屏蔽或无法核验，已跳过。'));return
    }
    await app.subscribeWorkshopIds([id])
  } finally { submitting.value='' }
}
const visible = computed(() => (expanded.value ? rows.value : rows.value.slice(0, 6))
  .map(row => ({ ...row, target: briefWorkshopTarget(row, targets.value.get(row.key)) })))
watch(() => props.mod?.path_hash, () => { expanded.value = false })
</script>
