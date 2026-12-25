<template>
  <button v-if="(detail || marks.shown) && mod?.path && !mod.disabled && !mod.isMissing"
    type="button" :data-startup-mark="detail ? 'detail' : 'list'" :aria-label="tip"
    :class="[
      detail ? 'w-full gap-2 px-2 py-1.5 text-xs' : 'gap-0.5 px-1 py-0.5 text-[0.66rem]',
      hit ? 'bg-accent-primary/10 text-accent-primary' : 'text-text-dim',
    ]"
    class="inline-flex shrink-0 items-center whitespace-nowrap rounded-md tabular-nums transition-colors hover:bg-accent-primary/20 hover:text-accent-primary"
    v-tooltip="tip" @mousedown.stop @pointerdown.stop @dblclick.stop @click.stop="marks.inspect(hit,app)">
    <Timer v-if="detail || hit" :class="detail ? 'size-3.5' : 'size-3'"/>
    <span v-if="detail">{{ t('startup.title','启动耗时') }}</span>
    <span :class="{ 'font-mono font-semibold': hit }">{{ value }}</span>
    <span v-if="detail && hit && hit.delta_ms != null" class="text-text-soft">{{ difference(hit.delta_ms) }}</span>
    <span v-if="detail && hit" class="ml-auto truncate text-text-dim">{{ stamp(marks.measured.started) }}</span>
    <span v-if="detail && !hit" class="ml-auto truncate">{{ t('startup.viewReport','查看启动分析') }}</span>
    <ChevronRight v-if="detail" class="size-3.5 shrink-0"/>
  </button>
</template>

<script setup>
import { computed } from 'vue'
import { ChevronRight, Timer } from 'lucide-vue-next'
import { useAppStore } from '../../app/stores/appStore'
import { t } from '../../shared/i18n.js'
import { difference, duration, stamp } from './startup.js'
import { stageNames } from './startupLabels.js'
import { useStartupMarks } from './startupMarks.js'

const props = defineProps({mod:Object, detail:Boolean})
const marks = useStartupMarks()
const app = useAppStore()
const hit = computed(() => marks.find(props.mod))
const value = computed(() => hit.value ? duration(hit.value.ms) : t('startup.unrated','未测'))
const tip = computed(() => {
  const row = hit.value
  if (!row) return t('startup.noMark','此副本没有匹配的实测记录。点击查看启动分析和记录开关。')
  const stage = row.step?.[0]
  const names = stageNames()
  const label = Object.hasOwn(names,stage) ? names[stage] : stage
  return [
    t('startup.sampled','最近实测') + ' · ' + stamp(marks.measured.started),
    t('startup.primary','加载线程') + ' ' + value.value,
    row.delta_ms != null && t('startup.delta','较对照') + ' ' + difference(row.delta_ms),
    stage && label + ' ' + duration(row.step[1]),
    row.worker_ms > 0 && t('startup.worker','后台') + ' ' + duration(row.worker_ms),
  ].filter(Boolean).join('  ·  ')
})
</script>
