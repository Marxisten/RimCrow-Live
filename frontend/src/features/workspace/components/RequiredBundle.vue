<template>
  <button type="button" class="shrink-0 rounded-lg bg-accent-primary/15 px-2 py-1.5 text-xs font-bold text-accent-primary disabled:opacity-40" :disabled="loading" @click="open">
    {{ t('bundle.required','本项和缺少的必要依赖') }}
  </button>
  <CommonModalShell :show="visible" size="compact" :z-index="9850" :title="t('bundle.required','本项和缺少的必要依赖')" @close="visible=false">
    <div class="space-y-3 p-5 text-sm">
      <p class="text-xs text-text-dim">{{ t('bundle.help','按工坊必要项目去重。复用已装项目，已订阅项等待 Steam 到货。仅提交勾选项，不自动启用。') }}</p>
      <p v-if="error" class="text-accent-warn">{{ error }}</p>
      <div class="max-h-[42vh] overflow-y-auto rounded-lg bg-bg-inset">
        <label v-for="r in rows" :key="r.key" class="flex items-center gap-3 border-b border-border-base/10 p-2">
          <input v-model="selected" type="checkbox" :disabled="r.state!=='missing'||busy" :value="r.id"/>
          <span class="min-w-0 flex-1 truncate">{{ r.name }}</span>
          <small>{{ r.id }}</small><span class="text-xs text-accent-primary">{{ labels[r.state] }}</span>
        </label>
      </div>
      <div class="flex gap-3">
        <button :disabled="busy" @click="open">{{ t('bundle.refresh','刷新进度') }}</button>
        <button class="ml-auto text-accent-success disabled:opacity-40" :disabled="locked" @click="submit('download')">{{ t('bundle.download','管理器下载') }} {{ ready.length }}</button>
        <button class="text-accent-primary disabled:opacity-40" :disabled="locked" @click="submit('subscribe')">Steam · {{ t('bundle.subscribe','订阅所选') }} {{ ready.length }}</button>
      </div>
    </div>
  </CommonModalShell>
</template>
<script setup>
import {computed,ref,watch} from 'vue'
import CommonModalShell from '../../../shared/components/modal/CommonModalShell.vue'
import {useWorkspaceStore} from '../workspaceStore'
import {useModStore} from '../../mod/stores/modStore'
import {useTaskStore} from '../../../app/stores/taskStore'
import {t} from '../../../shared/i18n'
import {bundlePlan} from '../bundlePlan'
const props=defineProps({target:Object,itemId:[String,Number],loading:Boolean,submitAction:Function})
const workspace=useWorkspaceStore(),mods=useModStore(),tasks=useTaskStore()
const labels={blocked:t('bundle.block','已屏蔽或禁用'),installed:t('bundle.reuse','复用已安装'),waiting:t('bundle.wait','已订阅，等待到货'),missing:t('bundle.need','待补齐'),unknown:t('bundle.unknown','来源待确认')}
const visible=ref(false),selected=ref([]),busy=ref(false),error=ref(''),blocked=ref([])
const rows=computed(()=>visible.value?bundlePlan(props.itemId,props.target,workspace,mods,blocked.value):[])
const ready=computed(()=>rows.value.filter(r=>r.state==='missing'&&selected.value.includes(r.id)).map(r=>r.id))
const locked=computed(()=>busy.value||!ready.value.length||error.value||mods.activeLocked||tasks.hasActiveTaskOfType(['steamcmd-download','steam-subscribe','steam-workshop-download']))
watch(()=>[props.itemId,mods.inventoryProfileId],()=>{visible.value=false})
async function open(){
  if(busy.value)return
  visible.value=true;busy.value=true;error.value='';selected.value=[]
  try{
    const [r]=await Promise.all([window.pywebview.api.mods_trash_list(),workspace.ensureLibrariesLoaded({force:true})])
    if(r?.status!=='success')throw Error()
    blocked.value=r.data
    selected.value=rows.value.filter(r=>r.state==='missing').map(r=>r.id)
  }catch{error.value=t('bundle.fail','无法核对库存，请刷新后重试。')}
  finally{busy.value=false}
}
async function submit(action){
  if(locked.value)return
  const ids=[...ready.value]
  busy.value=true
  try{
    const r=await window.pywebview.api.mods_trash_list()
    if(r?.status!=='success')throw Error()
    blocked.value=r.data
    const current=ready.value.filter(id=>ids.includes(id))
    if(current.length && visible.value)await props.submitAction(action,current)
    selected.value=[]
    await workspace.ensureLibrariesLoaded({force:true})
  }catch{error.value=t('bundle.fail','无法核对库存，请刷新后重试。')}
  finally{busy.value=false}
}
</script>
