<template>
  <div v-if="desk.origin && !desk.dialog" class="fixed bottom-9 left-1/2 z-40 flex -translate-x-1/2 items-center gap-3 rounded-lg border border-accent-primary/40 bg-bg-surface px-4 py-2 text-sm text-accent-primary shadow-xl">
    <button data-return-location @click="desk.back(mods,app)">↩ {{ t('desk.return','返回刚才的位置') }}</button>
    <button :aria-label="t('common.action.close','关闭')" class="text-text-dim" @click="desk.clear()">×</button>
  </div>
  <CommonModalShell :show="!!desk.dialog" size="compact" :title="moving?t('desk.move','移到指定 Mod 之前或之后…'):t('desk.copies','同包多份 · 比较副本')" @close="close">
    <div v-if="moving" class="space-y-3 p-5 text-sm">
      <div class="flex items-center gap-3">
        <input v-model.trim="q" class="min-w-0 flex-1 rounded-lg bg-bg-inset px-3 py-2" :placeholder="t('desk.search','实际序号、名称或包名')" />
        <button v-for="side in [false,true]" :key="String(side)" class="rounded px-3 py-2" :class="side===after?'bg-accent-primary/20 text-accent-primary':'text-text-dim'" @click="after=side">
          {{ side?t('desk.after','之后'):t('desk.before','之前') }}
        </button>
      </div>
      <div class="h-[33vh] overflow-auto rounded-xl bg-bg-inset">
        <button v-for="row in choices" :key="row.id" :data-destination="row.id" class="block w-full truncate p-2 text-left hover:bg-bg-overlay/10" :class="anchor===row.id?'text-accent-primary bg-accent-primary/10':''" @click="anchor=row.id">
          #{{ row.n }}　{{ row.name }} <small class="text-text-dim">{{ row.id }}</small>
        </button>
      </div>
      <p>{{ t('desk.preview','按实际加载顺序移动，保留筛选。联锁成员一并移动。') }}</p>
      <div v-if="plan" class="max-h-28 overflow-auto text-xs text-text-soft">
        <div v-for="(id,i) in plan.block" :key="id">{{ mods.displayModName(id) }}　#{{ mods.activeIds.indexOf(id)+1 }} → #{{ plan.index+i+1 }}</div>
      </div>
      <button data-move-confirm class="rounded-lg bg-accent-primary px-4 py-2 font-bold text-bg-deep disabled:opacity-40" :disabled="locked || !plan?.changed" @click="move">{{ t('desk.confirm','确认移动') }}</button>
    </div>
    <div v-else-if="desk.dialog" class="max-h-[68vh] space-y-3 overflow-auto p-5 text-sm">
      <p>{{ local?.name }} · {{ pid }}</p>
      <p class="text-xs text-text-dim">{{ t('desk.used','已保存此包名的环境') }}　{{ used.map(i=>i.name+' ('+i.token+')').join('、') || '—' }}</p>
      <div v-for="row in copies" :key="row.key" class="rounded-lg border border-border-base/10 bg-bg-inset p-3">
        <div class="flex items-center gap-3">
          <strong>{{ row.steam ? 'Steam' : t('desk.local','本地') }} · {{ row.version || '—' }}</strong>
          <small class="mr-auto text-text-dim">{{ row.modified ? new Date(row.modified).toLocaleString() : '—' }}</small>
          <span v-if="row.used" class="text-accent-success">{{ t('ui.mod_details.relation.enabled','已启用') }}</span>
          <button v-else :disabled="locked || row.blocked" class="text-accent-primary disabled:text-text-dim" @click="choose(row)">
            {{ row.blocked ? t('desk.locked','请先停用本地版') : active ? t('desk.swap','原位换用') : t('ui.local_versions.enable','启用') }}
          </button>
        </div>
        <p class="mt-1 break-all text-xs text-text-dim">{{ row.path }} {{ row.key }}</p>
      </div>
    </div>
  </CommonModalShell>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { useModStore } from './stores/modStore'
import { useAppStore } from '../../app/stores/appStore'
import { useQuickDesk, planMove } from './stores/quickDesk'
import { stripPackageTokenSuffix as canon, isSteamPackageToken } from './lib/modIdentity'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { t } from '../../shared/i18n.js'
import { checkResult } from '../../shared/lib/common'

const desk = useQuickDesk(), app = useAppStore(), mods = useModStore()
const q=ref(''), after=ref(false), anchor=ref(''), busy=ref(false), used=ref([])
const moving=computed(()=>desk.dialog?.mode==='move')
const locked=computed(()=>busy.value||mods.activeLocked||app.isLoading||app.isScanRunning||mods.isDraggingMod)
const choices=computed(()=>mods.activeIds.map((id,i)=>({id,n:i+1,name:mods.displayModName(id)}))
  .filter(r=>!desk.dialog.ids.includes(r.id) && (!q.value || (q.value.match(/^#?\d+$/) ? r.n===Number(q.value.replace('#','')) :
    (r.name+' '+r.id+' '+mods.takeModById(r.id)?.name).toLowerCase().includes(q.value.toLowerCase())))))
const plan=computed(()=>moving.value && choices.value.some(r=>r.id===anchor.value)
  ? planMove(mods.activeIds,desk.dialog.ids,anchor.value,after.value,mods.getModInterlockChain):null)
const pid=computed(()=>canon(desk.dialog?.id))
const active=computed(()=>mods.activeIds.find(id=>canon(id)===pid.value))
const local=computed(()=>mods.allModsMap.get(pid.value))
const copies=computed(()=>{
  const mod=local.value
  if (!mod) return []
  const workshop=mod.coexist_workshop_variant
  const localOn=active.value && !isSteamPackageToken(active.value)
  const rows=(mod.local_versions?.length ? mod.local_versions : [{...mod,current:true}]).map(v=>({
    key:v.id || mod.path_hash, path:v.path || mod.path, version:v.version, modified:v.modified || mod.file_modify_time, used:!!localOn && v.current,
    blocked:v.disabled || (localOn && !v.current), archive:!v.current,
  }))
  if (workshop) rows.push({steam:true,key:workshop.path_hash,path:workshop.path,version:workshop.version,modified:workshop.file_modify_time,used:isSteamPackageToken(active.value),blocked:workshop.disabled})
  return rows
})
const close=()=>{ if (!busy.value) desk.dialog=null }
watch(()=>mods.inventoryProfileId,()=>{ desk.clear(); desk.dialog=null })
watch(()=>desk.dialog,async d=>{
  q.value=''; anchor.value=''; after.value=false; used.value=[]
  if (d?.mode==='copies') {
    const r=await window.pywebview.api.saved_mod_profiles(pid.value)
    if (d===desk.dialog) used.value=r?.data||[]
  }
})
async function move(){
  const next=plan.value
  if (locked.value || !next?.changed || !mods.allowActiveEdit() || desk.dialog.ids.some(id=>!mods.activeIds.includes(id))) return
  await mods.runListHistoryTransaction({type:'move-target',label:t('desk.confirm','确认移动'),trackedModIds:next.block},()=>{mods.activeIds=next.result})
  close()
}
async function choose(row){
  if (locked.value || row.used || row.blocked || !mods.allowActiveEdit()) return
  const token=pid.value+(row.steam?'_steam':'')
  const hash=local.value.path_hash
  const d=desk.dialog
  busy.value=true
  try {
    if (row.archive) {
      const label=t('ui.local_versions.switch','切换本地版本')
      const res=await window.pywebview.api.mod_select_local_version(hash,row.key,[...mods.activeIds])
      if (!checkResult(res,label) || !await app.refreshModCoreData(label,{preserveListState:true,refreshRelated:false})) return
      if (local.value?.path_hash!==hash || local.value?.local_version_id!==row.key) return
    }
    if (desk.dialog!==d || mods.activeLocked || !mods.hasRealModById(token)) return
    if (active.value) await mods.switchCoexistenceSource([active.value],row.steam?'steam':'local')
    else await mods.changeModsActive([token],true)
    desk.dialog=null
  } finally { busy.value=false }
}
</script>
