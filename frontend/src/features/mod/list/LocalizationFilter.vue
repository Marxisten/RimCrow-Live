<template>
  <button v-if="language.error" type="button" data-localization-retry
    class="rounded-full border border-accent-warn/40 px-2 py-0.5 text-xs text-accent-warn"
    @click="language.retry">{{ t('ui.localization.retry', '重试汉化检查') }}</button>
  <span v-else-if="language.loading && !language.coverage.entries.size"
    class="inline-flex items-center gap-1 text-xs text-text-dim" role="status">
    <LoaderCircle class="size-3.5 animate-spin" />{{ t('ui.localization.loading', '核对汉化') }}
  </span>
  <span v-else class="inline-flex items-stretch overflow-hidden rounded-full border border-accent-primary/40 bg-accent-primary/10 text-xs font-bold tabular-nums">
    <button v-for="item in filters" :key="item.type" type="button"
      :data-language-filter="item.type" :aria-label="item.label + ' ' + item.count"
      :aria-pressed="filter === item.type" :disabled="!item.count && filter !== item.type"
      v-tooltip="item.hint" @click="emit('choose', item.type)"
      class="inline-flex items-center gap-1 whitespace-nowrap px-1.5 py-0.5 text-accent-primary transition-colors first:border-r first:border-accent-primary/30 hover:bg-accent-primary/20 disabled:text-text-dim"
      :class="{ 'bg-accent-primary !text-on-accent-primary hover:!bg-accent-primary': filter === item.type }">
      <LoaderCircle v-if="language.loading && item.type === 'missing'" class="size-3 animate-spin" />
      {{ item.label }} {{ item.count }}
    </button>
  </span>
</template>

<script setup>
import { computed } from 'vue'
import { LoaderCircle } from 'lucide-vue-next'
import { t } from '../../../shared/i18n.js'
import { useLocalizationStore } from '../stores/localizationStore'

defineProps({ filter: String })
const emit = defineEmits(['choose'])
const language = useLocalizationStore()
const filters = computed(() => [
  { type: 'missing', count: language.coverage.missing.size, label: t('ui.localization.missing', '未汉化'),
    hint: t('ui.localization.filter_hint', '筛选未检测到简体中文的启用项。停用的汉化包不计入覆盖。另有 {n} 项证据不足，暂不计入。', { n: language.coverage.unknown.size }) },
  { type: 'partial', count: language.coverage.partial.size, label: t('ui.localization.partial', '部分汉化'),
    hint: t('ui.localization.partial_hint', '筛选已有中文但仍缺少可比对词条的 Mod。选中后可查看缺译示例和汉化包。') },
])
</script>
