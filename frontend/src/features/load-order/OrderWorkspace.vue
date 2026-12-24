<template>
  <div class="col-span-3 flex items-center gap-1 min-w-0 text-xs text-text-dim">
  <button data-trial-open class="shrink-0 text-accent-primary" @click="app.uiState.trialPane='test'">{{ t('lab.trial','排错') }}</button>
  <button data-diagnosis-open class="shrink-0 text-accent-primary" @click="app.uiState.diagnosisPane={}">{{ t('diag.title','诊断建议') }}</button>
  <button v-if="check.affectedCount" data-gap-review :disabled="mods.activeLocked || check.checking" type="button"
    :title="t('quiet.hint','按仍在启用的 Mod 计数，点击集中处理缺少的必要依赖')"
    class="shrink-0 rounded-md bg-accent-warn/10 text-accent-warn font-bold px-1.5 py-0.5 disabled:opacity-50"
    @click="check.ensure({manual:true})">{{ t('quiet.badge','缺依赖 {n}',{n:check.affectedCount}) }}</button>
  <button type="button" data-order-workspace class="flex flex-1 items-center gap-1 px-1 min-w-0 text-xs text-text-dim hover:text-text-main"
    :title="t('order26.open','查看清单差异与草稿')" @click="ws.open">
    <Layers3 class="size-3.5 shrink-0"/>
    <span class="shrink-0">{{ t('order26.platform','平台') }} {{ ws.platform?.length ?? '—' }}</span>
    <span class="shrink-0">{{ t('order26.game','游戏') }} {{ ws.game?.length ?? '—' }}</span>
    <span class="ml-auto truncate" :class="ws.error || ws.pending ? 'text-accent-warn' : ws.synced && !mods.isDirty ? 'text-accent-success':'text-accent-primary'">{{ status }}</span>
    <ChevronRight class="size-3.5 shrink-0" />
  </button>
  <button v-if="canUndoRemoval" class="shrink-0 text-accent-primary p-0.5" type="button" data-undo-disable
    :title="t('quiet.undo','撤销上次停用')" :aria-label="t('quiet.undo','撤销上次停用')" @click="mods.undoListHistory()"><Undo2 class="size-4"/></button>
  </div>
  <CommonModalShell :show="ws.visible" :z-index="9980" size="custom" accent="primary"
    panel-class="w-[52rem]! h-auto! top-0! max-w-[94vw]! max-h-[86vh]!" content-class="flex flex-col flex-initial!"
    :title="t('order26.title','清单对比与草稿')" :description="t('order26.explain','保存只更新平台清单。从本平台启动游戏时，才将清单同步到游戏。')" @close="ws.visible=false">
    <div class="px-5 pt-4 pb-3 space-y-3">
      <div class="flex flex-wrap gap-2">
        <button v-for="tab in tabs" :key="tab.id" :class="tab.id===view?'bg-accent-primary/15 text-accent-primary':'bg-bg-overlay/5 text-text-dim'"
          class="text-xs px-3 py-2 rounded-lg font-bold" @click="view=tab.id">{{ tab.name }} · {{ tab.list?.length ?? '—' }}</button>
        <button class="text-xs text-text-dim ml-auto" @click="ws.open">{{ t('order26.refresh','重新核对') }}</button>
      </div>
      <div v-if="ws.error" class="text-accent-danger text-xs">{{ t('order26.failed','草稿读写失败或已被其他窗口修改，请重新核对。') }}</div>
      <div v-if="ws.draft" class="rounded-xl bg-bg-inset/70 px-3 py-2 text-xs text-text-dim space-y-2">
        <div class="flex flex-wrap items-center gap-2">
          <span class="mr-auto">{{ ws.pending ? t('order26.available','有未恢复的草稿') : t('order26.done','已暂存草稿') }} · {{ new Date(ws.draft.updated).toLocaleString() }}</span>
          <template v-if="ws.pending">
            <button class="text-accent-warn" @click="ws.discard">{{ t('order26.drop','丢弃草稿') }}</button>
            <button class="rounded-lg px-3 py-1.5 bg-accent-primary/15 text-accent-primary disabled:opacity-40 font-bold" data-order-restore
              :disabled="ws.writing || mods.activeLocked || ws.error || ws.unavailable.length>0" @click="ws.restore">{{ t('order26.restore','恢复到编辑区') }}</button>
          </template>
        </div>
        <p v-if="ws.stale" class="text-accent-warn">{{ t('order26.stale','正式清单在草稿生成后已变化，请先查看差异。') }}</p>
        <p v-if="ws.pending && mods.isDirty" class="text-accent-warn">{{ t('order26.hold','请先处理上次草稿，当前编辑尚未自动暂存。') }}</p>
        <p v-if="ws.pending && ws.unavailable.length" class="text-accent-warn">{{ t('order26.blocked','草稿含已禁用、屏蔽或指定来源不可用的项目，请先核对。') }} {{ ws.unavailable.slice(0,4).join('、') }}</p>
      </div>
      <div class="flex flex-wrap items-center gap-3 text-xs text-text-dim">
        <span>{{ current.caption }}</span>
        <input v-model="query" :placeholder="t('order26.search','搜索名称或包名')" class="ml-auto rounded-lg bg-bg-inset/60 px-3 py-2" />
      </div>
    </div>
    <div class="min-h-0 overflow-y-auto custom-scrollbar px-5 pb-5">
      <div v-if="!current.list || !current.base" class="py-6 text-center text-accent-warn">{{ t('order26.unavailable','文件未生成或无法读取，暂不能对比。') }}</div>
      <div v-else-if="!filtered.length" class="py-6 text-center text-text-dim">{{ query ? t('order26.none','未找到匹配项') : t('order26.equal','两份清单的来源与顺序一致') }}</div>
      <div v-for="row in filtered" :key="row.token" class="flex items-center gap-3 border-b border-border-base/10 py-2 text-xs">
        <span class="text-accent-primary shrink-0">{{ kinds[row.kind] }}</span>
        <div class="flex-1 min-w-0"><div class="text-text-main font-bold truncate">{{ row.name }}</div>
          <div class="font-mono text-text-dim truncate">{{ row.kind==='source' ? row.old.token+' → ' : '' }}{{ row.token }}</div>
        </div>
        <div class="font-mono text-text-soft">{{ row.old?.pos || '—' }} → {{ row.pos || '—' }}</div>
      </div>
    </div>
  </CommonModalShell>
</template>
<script setup>
import {computed,ref,watch,onMounted,onUnmounted} from 'vue'
import {Layers3,ChevronRight,Undo2} from 'lucide-vue-next'
import {useSavePrecheckStore} from '../supplement/savePrecheckStore'
import {t} from '../../shared/i18n'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import {useModStore} from '../mod/stores/modStore'
import {useOrderWorkspaceStore} from './orderWorkspaceStore'
import {useAppStore} from '../../app/stores/appStore'
const app=useAppStore()
import {compareOrders} from './orderDiff'
const mods=useModStore()
const ws=useOrderWorkspaceStore()
const check=useSavePrecheckStore()
const canUndoRemoval=computed(()=>mods.canUndoListHistory && mods.listHistoryUndoStack.at(-1)?.type==='change-active-disable')
const view=ref('game')
const query=ref('')
const status=computed(()=>{
  if (ws.error) return t('order26.error','检查草稿')
  if (ws.pending) return t('order26.available','有未恢复的草稿')
  if (mods.isDirty) return ws.saved ? t('order26.done','已暂存草稿') : t('order26.unsaved','未保存更改')
  if (!ws.platform || !ws.game) return t('order26.check','查看状态')
  return ws.synced ? t('order26.synced','已同步') : t('order26.wait','启动时同步')
})
const tabs=computed(()=>[
  {id:'game', name:t('order26.sync','游戏 → 已保存平台清单'), base:ws.game,list:ws.platform,caption:t('order26.sync','游戏 → 已保存平台清单')},
  {id:'edit', name:t('order26.edit','编辑中'),base:ws.platform,list:mods.activeIds,caption:t('order26.edit_diff','已保存平台清单 → 当前编辑')},
  ...(ws.draft ? [{id:'draft',name:t('order26.draft','草稿'),base:ws.platform,list:ws.draft.ids,caption:t('order26.draft_diff','已保存平台清单 → 草稿')}] : [])
])
const current=computed(()=>tabs.value.find(tab=>tab.id===view.value)||tabs.value[0])
const kinds=computed(()=>({add:t('order26.add','新增'),remove:t('order26.remove','移出'),move:t('order26.move','移动'),source:t('order26.source','换源')}))
const filtered=computed(()=>{
  const {base,list}=current.value
  if(!ws.visible || !base || !list) return []
  const q=query.value.trim().toLowerCase()
  return compareOrders(base,list).map(r=>({...r,name:mods.displayModName(r.token)})).filter(r=>(r.name+' '+r.token).toLowerCase().includes(q))
})
watch(()=>ws.visible,open=>{ if(open) {query.value='';view.value=ws.pending?'draft':'game'} })
watch(view,()=>{query.value=''})
const focus=()=>{if(ws.owner) void ws.refresh()}
onMounted(()=>window.addEventListener('focus',focus))
onUnmounted(()=>window.removeEventListener('focus',focus))
</script>
