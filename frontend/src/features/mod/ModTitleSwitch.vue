<template>
  <div class="flex shrink-0 items-center gap-1 text-xs font-medium" data-title-switch>
    <div class="flex items-center rounded-lg bg-bg-inset/80 border border-border-base/10 p-0.5"
      role="group" :aria-label="hint" v-tooltip="hint">
      <Languages class="ml-1 mr-1.5 size-4 text-text-dim" />
      <button v-for="tab in tabs" :key="tab.id" type="button" :data-title-mode="tab.id"
        :aria-pressed="store.chinese === tab.chinese" @click="store.setChinese(tab.chinese)"
        class="rounded-md px-2 py-1 whitespace-nowrap transition-colors"
        :class="store.chinese === tab.chinese ? 'bg-accent-primary text-on-accent-primary shadow-sm' : 'text-text-dim hover:text-text-main'">
        {{ tab.label }}
      </button>
    </div>
    <button v-if="store.progress" type="button" class="whitespace-nowrap text-accent-warn" :disabled="store.stopping"
      @click="store.stopping = true">{{ store.progress }} {{ t('ui.titles.stop', '停止') }}</button>
    <button v-else-if="store.chinese && store.missing.length" type="button" data-title-fill
      :disabled="store.busy" @click="store.translate()" class="text-accent-primary whitespace-nowrap hover:underline"
      v-tooltip="t('ui.titles.fill_hint', '补译启用和停用列表中缺少中文名或原名已变化的标题')">
      {{ t('ui.titles.fill', '补译 {count}', { count: store.missing.length }) }}
    </button>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { Languages } from 'lucide-vue-next'
import { useTitleStore } from './stores/titleStore'
import { t } from '../../shared/i18n.js'

const store = useTitleStore()
const hint = computed(() => t('ui.titles.hint', '同时切换启用和停用列表的标题。详情始终保留原名。'))
const tabs = computed(() => [
  { id: 'original', chinese: false, label: t('ui.titles.original', '原名') },
  { id: 'zh', chinese: true, label: t('ui.titles.chinese', '中文') },
])
</script>
