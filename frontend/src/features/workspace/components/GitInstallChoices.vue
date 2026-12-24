<template>
  <button v-if="queue.length && !open" class="fixed right-5 bottom-12 z-[183] rounded-lg bg-bg-panel border border-accent-warning text-accent-warning px-4 py-2 shadow-lg" @click="open=true">
    {{ t('git.pick.pending','Git 等待选择') }} · {{ queue.length }}
  </button>
  <CommonModalShell :show="!!row && open" size="compact" :z-index="185" :title="t('git.pick.title','继续安装 Git 模组')" @close="open=false">
    <div v-if="row" class="p-5 space-y-3 text-sm">
      <div class="flex gap-2 items-center">
        <strong class="truncate flex-1" :title="row.repo_url">{{ row.repo_url }}</strong>
        <button v-if="queue.length>1" class="text-accent-primary" @click="queue.push(queue.shift())" :disabled="busy">{{ t('git.pick.next','下一项') }} · {{ queue.length }}</button>
      </div>
      <p class="text-text-dim break-all">{{ row.version }}　{{ row.filename }}</p>
      <p>{{ row.reason }}</p>
      <p v-if="row.task_id" class="text-accent-success">{{ t('git.pick.kept','压缩包已保留，确认后重新校验并继续安装。') }}</p>
      <div class="space-y-2 max-h-[44vh] overflow-auto">
        <button v-for="item in row.details" :key="item.path" :disabled="busy" class="w-full p-3 rounded-lg text-left break-words border" :class="choice===item.path?'border-accent-primary bg-accent-primary/10':'border-border-base/15 bg-bg-inset'" @click="choice=item.path">
          <strong>{{ item.name || item.path }}</strong>
          <span v-if="item.version">　v{{ item.version }}</span>
          <span v-if="item.size">　{{ (item.size/1048576).toFixed(2) }} MB</span>
          <p v-if="item.package_id" class="text-accent-primary">{{ item.package_id }}　{{ item.games?.join(' / ') }}</p>
          <small v-if="item.name" class="text-text-dim">{{ item.path }}</small>
        </button>
      </div>
      <div class="flex justify-between gap-3 items-center">
        <button class="text-accent-danger" :disabled="busy" @click="submit('')">{{ t('git.pick.stop','取消本次安装') }}</button>
        <button :disabled="busy" @click="open=false">{{ t('git.pick.later','稍后选择') }}</button>
        <button class="px-4 py-2 text-accent-primary bg-accent-primary/10 rounded-lg disabled:opacity-40" :disabled="busy || !choice" @click="submit(choice)">{{ t('git.pick.go','确认并继续') }}</button>
      </div>
    </div>
  </CommonModalShell>
</template>
<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import CommonModalShell from '../../../shared/components/modal/CommonModalShell.vue'
import { t } from '../../../shared/i18n'
import { checkResult } from '../../../shared/lib/common'
import { useWorkspaceStore } from '../workspaceStore'
import { useAppStore } from '../../../app/stores/appStore'
const workspace = useWorkspaceStore()
const app=useAppStore()
const queue = ref([]), choice = ref(''), busy = ref(false), open = ref(false)
const row = computed(()=>queue.value[0])
watch(()=>row.value?.choice_id,()=>{ choice.value='' })
let seq = 0
async function sync() {
  const id=++seq
  const result=await window.pywebview?.api?.github_pending_choices?.()
  if(id===seq && Array.isArray(result?.data)) queue.value=result.data
}
function prompt(event){
  const x=event.detail
  if (!x?.choice_id) return
  ++seq
  queue.value = [...queue.value.filter(p=>p.task_id !== x.task_id || p.repo_url !== x.repo_url),x]
  if (!busy.value && queue.value.length===1) open.value=true
}
async function submit(value){
  if(busy.value || !row.value) return
  busy.value=true
  const r=row.value
  try {
    const result=await window.pywebview.api.github_choose_install(r.repo_url,r.task_id,r.choice_id,value)
    if (!result?.data?.selection && checkResult(result,t('git.pick.resume','处理安装选择')) && value)
      workspace.startGithubTimelinePolling(r.repo_url,{intervalMs:3000,maxPolls:25})
    if(!r.task_id && result?.status==='success') void app.finishMaintenanceChoice(r.repo_url,result.data?.task_id)
    await sync()
    if(!queue.value.length) open.value=false
  } finally {busy.value=false}
}
onMounted(()=>{ window.addEventListener('github-install-selection',prompt); window.addEventListener('pywebviewready',sync); sync() })
onUnmounted(()=>{ window.removeEventListener('github-install-selection',prompt); window.removeEventListener('pywebviewready',sync) })
</script>
