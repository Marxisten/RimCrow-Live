<template>
  <button class="rounded-lg bg-accent-primary/10 px-3 py-2 text-xs font-bold text-accent-primary" data-restore-selected @click="open=true;picked=[]">{{ title }}</button>
  <CommonModalShell :show="open" :z-index="10020" size="compact" :title="title" :description="t('selected.help','按备份锚定位置，保留未选项的相对顺序和来源。只改编辑区，可一次撤销。')" @close="open=false">
    <div class="space-y-3 p-4 text-xs">
      <div class="flex flex-wrap items-center gap-2">
        <select v-model="kind" class="rounded bg-bg-inset p-2">
          <option value="">{{ t('desk.all','全库') }}</option>
          <option v-for="(str,id) in labels" :key="id" :value="id">{{ str }} · {{ rows.filter(r=>r.kind===id).length }}</option>
        </select>
        <input v-model.trim="query" class="flex-1 rounded bg-bg-inset p-2" :placeholder="t('lab.filter','筛选名称或包名')"/>
        <button @click="picked=[...new Set([...picked,...shown.filter(r=>!r.blocked).map(r=>r.token)])]">{{ t('lab.full','选中筛选结果') }}</button>
        <button @click="picked=[]">{{ t('lab.clear','清空') }}</button>
      </div>
      <div class="max-h-[38vh] overflow-auto rounded bg-bg-inset">
        <label v-for="r in shown" :key="r.token" class="flex items-center gap-2 border-b border-border-base/10 p-2" :class="{'opacity-50':r.blocked}">
          <input v-model="picked" :value="r.token" type="checkbox" :disabled="r.blocked"/>
          <strong>{{ labels[r.kind] }}</strong> <span class="flex-1 truncate" :title="r.token">{{ r.name }}</span>
          <span v-if="r.kind==='source'" class="max-w-56 truncate">{{ r.old.token }} → {{ r.token }}</span>
          {{ r.old?.pos || '—' }} → {{ r.pos || '—' }}
        </label>
      </div>
      <div class="max-h-24 overflow-y-auto text-text-dim">
        <div v-for="r in preview" :key="r.token">{{ mods.displayModName(r.token) }}　#{{ r.old?.pos || '—' }} → #{{ r.pos || '—' }}</div>
      </div>
      <button :disabled="!preview.length || mods.activeLocked || app.isScanRunning || app.isLoading" class="rounded-lg bg-accent-primary px-3 py-2 font-bold text-bg-deep disabled:opacity-40" @click="apply">
        {{ title }} {{ picked.length }} · {{ mods.activeIds.length }} → {{ next.length }}
      </button>
    </div>
  </CommonModalShell>
</template>
<script setup>
import {ref,computed,watch} from 'vue'
import {useAppStore} from '../../app/stores/appStore'
import {useModStore} from '../mod/stores/modStore'
import {useOrderStore} from './orderStore'
import {compareOrders} from './orderDiff'
import {restorePlan} from './restorePlan'
import {isBuiltinManagedPackageId} from '../mod/lib/packageScope'
import {isSteamPackageToken,normalizePackageId as pid} from '../mod/lib/modIdentity'
import {t} from '../../shared/i18n'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
const mods=useModStore(),orders=useOrderStore(),app=useAppStore()
const picked=ref([]),open=ref(false),query=ref(''),kind=ref('')
const title=t('selected.title','只恢复勾选项')
const labels={add:t('lab.add','新增'),remove:t('lab.remove','移除'),source:t('lab.source','换源'),move:t('lab.move','移动'),missing:t('selected.missing','缺失或不可用')}
const rows=computed(()=>compareOrders(mods.activeIds,orders.backupIds).map(r=>{
  const m=mods.takeModById(r.token)
  const unavailable=r.kind!=='remove'&&(!mods.hasRealModById(r.token)||m?.has_package_conflict||
    (isSteamPackageToken(r.token)&&m?.store!=='workshop')||(r.token.endsWith('_local')&&m?.store==='workshop'))
  return {...r,name:mods.displayModName(r.token)||r.token,kind:unavailable?'missing':r.kind,
    blocked:unavailable||(r.kind==='remove'&&isBuiltinManagedPackageId(r.token))}
}))
const shown=computed(()=>rows.value.filter(r=>(!kind.value||r.kind===kind.value)&&(r.name+' '+r.token).toLowerCase().includes(query.value.toLowerCase())))
const next=computed(()=>restorePlan(mods.activeIds,orders.backupIds,picked.value))
const preview=computed(()=>compareOrders(mods.activeIds,next.value))
watch(()=>[mods.inventoryProfileId,mods.dataVersion,mods.activeIds,orders.backupIds],()=>{picked.value=[];open.value=false},{deep:true})
async function apply(){
  if(!preview.value.length||!mods.allowActiveEdit()||app.isScanRunning||picked.value.some(id=>!rows.value.some(r=>r.token===id&&!r.blocked)))return
  const ids=next.value
  const keys=new Set(ids.map(pid))
  await mods.runListHistoryTransaction({type:'partial-restore',label:title,trackedModIds:picked.value},()=>{
    mods.tempIds=mods.tempIds.filter(id=>!keys.has(pid(id)))
    mods.setListIds('active',ids)
    mods.updateInactiveIds()
  })
  open.value=false
}
</script>
