<template>
  <section v-if="info" class="mx-1 space-y-1.5 border-t border-border-base/10 py-2 text-xs"
    :data-localization-status="info.status">
    <div class="flex flex-wrap items-center gap-1.5">
      <Languages class="size-3.5 text-accent-primary" />
      <span class="mr-auto font-semibold text-text-soft">
        {{ info.pack ? t('ui.localization.owners', '汉化对应的 Mod') : t('ui.localization.heading', '游戏内汉化') }}
      </span>
      <span v-if="!info.pack" class="font-semibold" :class="statusColor">{{ statusLabel }}</span>
      <span v-if="!info.pack && info.total && !info.incomplete" class="text-text-dim tabular-nums"
        v-tooltip="scopeHint">{{ t('ui.localization.count', '已覆盖 {done}/{total}', {done:info.translated, total:info.total}) }}</span>
    </div>
    <details v-if="!info.pack && info.missing && !info.incomplete" :key="mod.path_hash" class="text-text-dim"
      data-language-examples @toggle="opened = $event.target.open">
      <summary class="cursor-pointer hover:text-text-main">
        {{ t('ui.localization.gaps', '缺译 {n} 项，查看示例', {n:info.missing}) }}
      </summary>
      <input v-if="keys.length > 5" type="search" v-model.trim="query" data-language-search
        :placeholder="t('ui.localization.search', '搜索缺译词条')"
        :aria-label="t('ui.localization.search', '搜索缺译词条')"
        class="mt-1 w-full rounded border border-border-base/10 bg-bg-inset px-2 py-1 text-text-main" />
      <ul class="mt-1 max-h-32 overflow-y-auto rounded bg-bg-inset/70 px-2 py-1 font-mono text-[0.7rem] break-all">
        <li v-for="key in filtered.slice(0,100)" :key="key">{{ key }}</li>
        <li v-if="!filtered.length">{{ t('ui.localization.no_results', '没有匹配的词条') }}</li>
        <li v-if="filtered.length > 100">{{ t('ui.localization.refine', '仅显示前 100 项，请输入关键字缩小范围。') }}</li>
      </ul>
      <p class="mt-1">{{ scopeHint }}</p>
    </details>
    <p v-if="info.incomplete" class="text-text-dim">
      {{ t('ui.localization.unreadable', '部分文件无法解析，暂不计入汉化统计。') }}
    </p>
    <p v-else-if="info.status === 'unknown'" class="text-text-dim">
      {{ t('ui.localization.no_text', '未找到可比对的游戏词条。') }}
    </p>
    <p v-if="info.pack && !info.has_zh && !info.incomplete" class="text-text-dim">
      {{ t('ui.localization.no_zh', '当前版本未读到简体中文词条。') }}
    </p>
    <div v-for="row in visible" :key="row.link.id" :data-language-link="row.key"
      class="flex items-center gap-1.5 rounded-md border-l-2 bg-bg-inset/70 px-2 py-1.5"
      :class="row.matched ? 'border-accent-primary' : 'border-border-base/20'">
      <div class="min-w-0 flex-1">
        <div class="truncate text-text-main" :title="row.mod.name">{{ row.mod.name }}</div>
        <div class="flex flex-wrap items-center gap-1.5 text-[0.65rem] text-text-dim">
          <span>{{ row.source }}</span>
          <span v-if="info.gains?.[row.key]">{{ t('ui.localization.gain', '可补 {n} 项', {n:info.gains[row.key]}) }}</span>
          <span v-else-if="row.link.hits">{{ t('ui.localization.hits', '匹配 {n} 项', {n:row.link.hits}) }}</span>
          <span v-if="row.mod.is_coexistence">{{ row.mod.store === 'workshop'
            ? t('ui.localization.workshop', '工坊') : t('ui.localization.local', '本地') }}</span>
        </div>
      </div>
      <ModRelationStatus :enabled="row.active" />
      <button v-if="canEnable(row)" type="button" data-language-enable
        class="shrink-0 text-accent-success hover:underline disabled:opacity-40"
        :disabled="mods.activeLocked || app.isScanRunning || app.isLoading || enabling || language.loading"
        @click.stop="enable(row)">{{ t('ui.local_versions.enable', '启用') }}</button>
      <button type="button" data-language-locate class="shrink-0 hover:text-accent-primary"
        :title="locate" :aria-label="locate" @click.stop="mods.revealModReference(row.token, {exact:true})">
        <Crosshair class="size-4" />
      </button>
    </div>
    <button v-if="more" type="button" class="w-full text-center text-accent-primary hover:underline" @click="expanded = !expanded">
      {{ expanded ? t('ui.localization.less', '收起') : t('ui.localization.more', '显示全部关联与复核记录（{n}）', {n:rows.length}) }}
    </button>
    <p v-if="rows.some(row => row.link.source !== 'manual')" class="text-[0.68rem] text-text-dim">
      {{ t('ui.localization.recheck', '使用上方「本项」或「选中」重新复核汉化关联。') }}
    </p>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Languages, Crosshair } from 'lucide-vue-next'
import { useModStore } from './stores/modStore'
import { useLocalizationStore } from './stores/localizationStore'
import { joined } from './lib/localization'
import { useAppStore } from '../../app/stores/appStore'
import { t } from '../../shared/i18n.js'
import ModRelationStatus from './ModRelationStatus.vue'

const props = defineProps({ mod: { type: Object, required:true } })
const language = useLocalizationStore()
const mods = useModStore(), app = useAppStore()
const expanded = ref(false), enabling = ref(false)
const info = computed(() => language.coverage.entries.get(props.mod.path_hash))
const opened = ref(false), query = ref(''), keys = ref([])
const filtered = computed(() => {
  const source = keys.value.length ? keys.value : info.value?.examples || []
  return query.value ? source.filter(s => s.toLowerCase().includes(query.value.toLowerCase())) : source
})
watch([opened, info], async ([open, entry], _, onCleanup) => {
  keys.value = []
  if (!open || !entry?.missing || entry.incomplete || entry.missing <= entry.examples.length) return
  let stale = false
  onCleanup(() => { stale = true })
  const result = await language.missingKeys(props.mod.path_hash, entry)
  if (!stale) keys.value = result
})
const scopeHint = computed(() => t('ui.localization.scope', '仅比对简体中文与当前版本可读取的 Keyed 和常用 Def 字段。动态文本、程序内字符串和译文质量无法据此判断。'))
const locate = computed(() => t('tooltip.mod_details.locate_mod', '定位Mod位置'))
const statusColor = computed(() => ({
  covered:'text-accent-success', detected:'text-accent-success', missing:'text-accent-primary',
  partial:'text-accent-primary',
})[info.value?.status] || 'text-text-dim')
const statusLabel = computed(() => ({
  covered:t('ui.localization.covered', '可核对项已覆盖'),
  detected:t('ui.localization.detected', '检测到中文'),
  missing:t('ui.localization.missing', '未汉化'),
  partial:t('ui.localization.partial', '部分汉化'),
  unknown:t('ui.localization.unknown', '待确认'),
})[info.value?.status])
const sourceLabel = link => {
  if (link.source === 'manual') return t('ui.localization.manual', '手动指定')
  if (link.decision === 'no') return t('ui.localization.rejected', 'AI 已排除')
  if (link.decision === 'yes') return t('ui.localization.approved', 'AI 已确认')
  if (link.decision === 'unsure') return t('ui.localization.unsure', 'AI 待确认')
  return link.source === 'script' ? t('ui.localization.script', '脚本匹配') : t('ui.localization.pending', '待复核')
}
const rows = computed(() => (info.value?.links || []).flatMap(link => {
  const key = info.value.pack ? link.owner : link.pack
  const mod = language.copies.get(key)
  if (!mod) return []
  return [{key, link, mod, matched:joined(link), active:language.activeHashes.has(key),
    token:mod.active_package_token || mod.package_id, source:sourceLabel(link)}]
}).sort((a,b) => Number(b.matched) - Number(a.matched) || Number(b.active) - Number(a.active) || b.link.hits - a.link.hits))
const primary = computed(() => rows.value.filter(row => row.link.decision !== 'no').slice(0,3))
const more = computed(() => primary.value.length < rows.value.length)
const visible = computed(() => expanded.value ? rows.value : primary.value)
watch(() => props.mod.path_hash, () => { expanded.value = false; opened.value = false; query.value = '' })

function canEnable(row) {
  return !info.value?.pack && language.activeHashes.has(props.mod.path_hash) && row.matched
    && !row.active && !mods.isPackageActive(row.mod.package_id) && language.coverage.entries.get(row.key)?.has_zh
}
async function enable(row) {
  if (enabling.value || mods.activeLocked || app.isScanRunning || app.isLoading || language.loading || !canEnable(row)) return
  if (mods.takeModById(row.token)?.path_hash !== row.key || !mods.hasRealModById(row.token)) return
  enabling.value = true
  try { await mods.changeModsActive([row.token], true) }
  finally { enabling.value = false }
}
</script>
