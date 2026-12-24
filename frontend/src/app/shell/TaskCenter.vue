<template>
  <CommonModalShell :show="true" :z-index="10000" size="custom" accent="primary"
    panel-class="w-[55rem]! max-w-[94vw]! max-h-[83vh]! h-[40rem]! top-0!" content-class="flex flex-col min-h-0"
    :title="t('tasks.history.title', '任务中心')"
    :description="t('tasks.history.scope', '仅当前环境。保留最近 100 条失败记录和 100 条其他结果。移除记录不会改变文件或订阅。')"
    @close="$emit('close')">
    <template #icon><ListChecks class="size-5" /></template>
    <div class="flex shrink-0 flex-wrap items-center gap-2 px-5 py-3">
      <button v-for="tab in tabs" :key="tab.id" type="button"
        :class="mode === tab.id ? 'bg-accent-primary/15 text-accent-primary' : 'text-text-dim hover:bg-bg-overlay/10'"
        class="rounded-lg px-3 py-1.5 text-xs font-bold" @click="mode=tab.id">
        {{ tab.name }} {{ tab.count }}
      </button>
      <input v-model.trim="query" class="input-glass ml-auto min-w-36 max-w-64 flex-1 px-3 py-1.5 text-xs"
        type="search" :placeholder="t('tasks.history.search','搜索任务、Mod 或工坊 ID')" />
    </div>
    <p v-if="notice || store.historyError" class="px-5 pb-3 text-sm text-accent-warn" role="status">
      {{ notice || store.historyError }}
    </p>
    <div class="min-h-0 flex-1 space-y-2 overflow-y-auto px-5 pb-5 custom-scrollbar">
      <div v-if="!filtered.length" class="py-12 text-center text-sm text-text-dim">{{ t('tasks.history.empty','暂无符合条件的任务') }}</div>
      <article v-for="row in filtered" :key="row.key || row.id" :data-task-state="row.status"
        class="rounded-xl border border-border-base/10 bg-bg-inset/50 p-3 text-xs">
        <div class="flex flex-wrap items-center gap-2">
          <span :class="tones[row.status]" class="rounded-md px-2 py-1 font-bold">{{ labels[row.status] }}</span>
          <h3 class="min-w-0 font-bold text-text-main">{{ name(row) }}</h3>
          <span v-if="row.total" class="text-text-dim">{{ t('tasks.history.counts','完成 {done} / {total}',{done:row.completed,total:row.total}) }}</span>
          <time class="ml-auto text-text-dim">{{ new Date(row.timestamp || row.updatedAt).toLocaleString() }}</time>
          <button v-if="row.key" type="button" :disabled="!!working" @click="dismiss(row)"
            :title="t('tasks.history.dismiss','移除这条记录')" :aria-label="t('tasks.history.dismiss','移除这条记录')"
            class="rounded p-1 text-text-disabled hover:text-text-main"><X class="size-4"/></button>
        </div>
        <div v-if="!row.key" class="pt-2 text-text-dim break-all">{{ row.progress }}%　{{ taskMessage(row) }}</div>
        <div v-if="row.status==='failed'" class="mt-2 flex flex-wrap items-center gap-2">
          <span class="text-text-dim">{{ reasons[row.reason] || reasons.other }}</span>
          <button v-if="row.failed.length && retryTypes.has(row.type)" type="button" data-task-retry
            class="ml-auto rounded-lg bg-accent-primary/15 px-3 py-1.5 font-bold text-accent-primary hover:bg-accent-primary/25 disabled:opacity-50"
            :disabled="!!working || alreadySent.has(row.key)" @click="retry(row)">
            {{ working===row.key ? t('tasks.history.check','正在核对库存…') :
                alreadySent.has(row.key) ? t('tasks.history.sent','已提交重试') :
                row.type==='steam-subscribe' ? t('tasks.history.subscribe','仅补订仍缺失项') : t('tasks.history.retry','仅重试仍缺失项') }}
          </button>
        </div>
        <details v-if="row.failed?.length" :open="!!query" class="mt-1">
          <summary class="cursor-pointer py-1 font-semibold text-accent-danger">{{ t('tasks.history.failed_count','失败明细 · {count} 项',{count:row.failed.length}) }}</summary>
          <div v-for="wid in row.failed" :key="wid" class="flex flex-wrap items-center gap-2 border-t border-border-base/5 py-1.5">
            <button type="button" class="select-text font-mono text-accent-primary hover:underline" :title="t('tasks.history.open','打开工坊页面')"
              @click="app.openSteamWorkshopById(wid)">{{ wid }}</button>
            <span class="min-w-0 flex-1 truncate">{{ names.get(wid) }}</span>
            <span class="text-text-dim">{{ reasons[row.reasons[wid]] || reasons[row.reason] }}</span>
          </div>
        </details>
      </article>
    </div>
    <template #footer>
      <div class="flex items-center gap-4 text-xs text-text-dim">
        <span class="mr-auto">{{ t('tasks.history.hint','重试沿用原渠道，跳过已有、已禁用、垃圾缓存和进行中的项目。已订阅项不会重复订阅。') }}</span>
        <button type="button" @click="store.loadHistory(profile)" :disabled="!!working" class="shrink-0 rounded-lg border border-border-base/10 px-3 py-2">{{ t('tasks.history.refresh','刷新记录') }}</button>
      </div>
    </template>
  </CommonModalShell>
</template>
<script setup>
import { computed, reactive, ref } from 'vue'
import { ListChecks, X } from 'lucide-vue-next'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { t } from '../../shared/i18n.js'
import { useTaskStore } from '../stores/taskStore'
import { useAppStore } from '../stores/appStore'
import { useModStore } from '../../features/mod/stores/modStore'
import { useWorkspaceStore } from '../../features/workspace/workspaceStore'
const props=defineProps({profile:{type:String,required:true},taskTitle:{type:Function,required:true},taskMessage:{type:Function,required:true}})
defineEmits(['close'])
const store=useTaskStore(), app=useAppStore(), mods=useModStore()
const workspace=useWorkspaceStore()
const mode=ref('all'), query=ref(''), working=ref(''), notice=ref('')
const alreadySent=reactive(new Set())
const retryTypes=new Set(['steamcmd-download','steam-subscribe','steam-workshop-download'])
const tones={
  success:'bg-accent-success/10 text-accent-success', failed:'bg-accent-danger/10 text-accent-danger',
  cancelled:'bg-bg-overlay/10 text-text-dim',pending:'text-accent-warn',running:'text-accent-primary'
}
const labels=computed(()=>({
  success:t('tasks.history.done','成功'),failed:t('tasks.history.failed','失败'),cancelled:t('tasks.history.cancelled','已取消'),
  pending:t('tasks.history.waiting','等待中'),running:t('tasks.history.live','进行中')
}))
const reasons=computed(()=>({
  unavailable:t('tasks.history.unavailable','工坊项目不存在或无权访问'),protected:t('tasks.history.protected','垃圾缓存已屏蔽'),
  request_failed:t('tasks.history.rejected','请求未完成'),timeout:t('tasks.history.timeout','任务超时'),
  auth:t('tasks.history.auth','认证失败'),storage:t('tasks.history.storage','写入权限或存储空间不足'),
  network:t('tasks.history.network','网络连接中断'),transfer:t('tasks.history.transfer','下载未完成或未确认安装'),
  other:t('tasks.history.other','未取得完整结果，可查看系统日志')
}))
const names=computed(()=>{
  const map=new Map()
  for (const list of [...Object.values(workspace.librariesMods),workspace.collections.activeChildren,workspace.workshopSearch.results]) {
    for(const row of list || []){
      const title=row?.title || row?.name || row?.online_info?.title
      if(title && row.workshop_id)map.set(String(row.workshop_id),title)
    }
  }
  for(const mod of mods.allModsMap.values()){
    for(const item of [mod,mod.coexist_workshop_variant]){
      if(item?.workshop_id && item?.name)map.set(String(item.workshop_id),item.name)
    }
  }
  return map
})
const name=row=>props.taskTitle(row)
const active=computed(()=>store.activeTasks.filter(task=>task.task_profile===props.profile))
const rows=computed(()=>[...active.value,...store.history])
const tabs=computed(()=>[
  {id:'all',name:t('tasks.history.all','全部'),count:rows.value.length},
  {id:'active',name:labels.value.running,count:active.value.length},
  {id:'failed',name:labels.value.failed,count:store.history.filter(row=>row.status==='failed').length}
])
const filtered=computed(()=>rows.value.filter(row=>{
  if(mode.value==='active' && row.key || mode.value==='failed' && row.status!=='failed')return false
  const q=query.value.toLowerCase()
  return !q || name(row).toLowerCase().includes(q) || row.failed?.some(id=>id.includes(q) || names.value.get(id)?.toLowerCase().includes(q))
}))
async function dismiss(row){
  if(working.value)return
  notice.value=''
  await store.loadHistory(props.profile,row.key)
}
async function retry(row){
  if(working.value || alreadySent.has(row.key))return
  working.value=row.key
  notice.value=''
  try{
    const result=await window.pywebview.api.steam_retry_missing(props.profile,row.key)
    if(result?.status!=='success')throw new Error()
    const count=result.data.retried.length
    if(count)alreadySent.add(row.key)
    notice.value=t('tasks.history.result','已提交 {count} 项，跳过 {skipped} 项。原记录保留，新任务单独显示。',{count,skipped:Object.keys(result.data.skipped).length})
    if(count)mode.value='all'
  }catch{
    notice.value=t('tasks.history.retry_error','暂时无法重试，请检查环境、库存和下载服务状态。')
  }finally{
    working.value=''
  }
}
</script>
