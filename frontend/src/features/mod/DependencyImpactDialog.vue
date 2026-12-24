<template>
  <CommonModalShell :show="impact.visible" :z-index="10028" size="custom" accent="primary"
    panel-class="w-[46rem]! h-auto! top-0! max-w-[94vw]! max-h-[86vh]!" content-class="flex flex-col flex-initial!"
    :title="t('impact.title','停用后会缺少必要依赖')" :description="t('impact.note','仅调整列表，保留文件和订阅。勾选后会继续检查下一层依赖。')" @close="impact.finish(false)">
    <div class="px-5 py-3 text-sm text-text-main">
      <div class="line-clamp-2">{{ t('impact.from','本次移出') }} · {{ names(impact.request?.ids || []) }}</div>
      <div class="mt-3 flex flex-wrap gap-3 items-center text-xs">
        <span class="text-accent-warn mr-auto">{{ t('impact.left','仍有 {n} 项将缺少依赖',{n:impact.remaining.length}) }}</span>
        <button class="text-accent-primary" @click="impact.selectAll">{{ t('impact.all','选中全部受影响项') }}</button>
        <button @click="impact.selected=[]">{{ t('preflight.clear','取消选择') }}</button>
      </div>
    </div>
    <div class="px-5 pb-4 space-y-1 min-h-0 overflow-y-auto custom-scrollbar">
      <label v-for="row in impact.rows" :key="row.token" class="flex items-center gap-3 bg-bg-inset/70 px-3 py-2 rounded-lg text-sm">
        <input type="checkbox" :checked="impact.selected.includes(row.token)" :disabled="row.protected" @change="impact.choose(row.token,$event.target.checked)">
        <div><strong>{{ mods.displayModName(row.token) }}</strong>
          <div class="text-xs text-text-dim">{{ t('impact.lost','将缺少') }} · {{ names(row.lost) }}</div>
        </div>
      </label>
    </div>
    <template #footer>
      <div class="flex gap-3 flex-wrap items-center text-xs">
        <button @click="impact.finish(false)" class="mr-auto">{{ t('impact.keep','保留原列表') }}</button>
        <button data-impact-confirm @click="impact.finish(true)" class="rounded-lg px-3 py-2 bg-accent-danger/15 text-accent-danger font-bold">
          {{ impact.selected.length ? t('impact.include','同时移出勾选的 {n} 项',{n:impact.selected.length}) : t('impact.only','仅移出原选项') }}
        </button>
      </div>
    </template>
  </CommonModalShell>
</template>
<script setup>
import {watch} from 'vue'
import {useImpactStore} from './stores/impactStore'
import {useModStore} from './stores/modStore'
import {useProfileStore} from '../profiles/profileStore'
import {t} from '../../shared/i18n'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
const impact = useImpactStore()
const mods = useModStore()
const profiles = useProfileStore()
const names = ids => ids.map(id=>mods.displayModName(id)).join('、')
watch(()=>[profiles.currentProfileId, mods.activeLocked, mods.dataVersion, mods.activeIds],()=>{
  if (impact.visible) impact.finish(false)
})
</script>
