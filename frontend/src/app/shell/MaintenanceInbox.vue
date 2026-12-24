<template>
  <button v-if="box.rows.length || box.scanning" class="shrink-0 text-xs px-2 py-1 border border-border-base/20 rounded-lg" :class="failures?'text-accent-danger':'text-accent-primary'" @click="box.open=true">
    {{ t('maint.title','维护') }} {{ pending }}<span v-if="failures"> · {{ failures }}!</span>
  </button>
  <CommonModalShell :show="box.open" :title="t('maint.summary','启动维护摘要')" size="wide" @close="box.open=false">
    <div class="px-6 py-4 space-y-3 text-sm">
      <div class="flex gap-3 items-center">
        <button class="rounded-lg bg-accent-primary/15 text-accent-primary px-3 py-2 disabled:opacity-40" :disabled="mods.activeLocked || !activeUpdates.length" @click="app.runMaintenance(activeUpdates)">
          {{ t('maint.activeOnly','只更新已启用项') }} · {{ activeUpdates.length }}
        </button>
        <span v-if="mods.activeLocked" class="text-accent-warning">{{ t('maint.lock','游戏运行中，退出后再处理') }}</span>
        <span v-else-if="box.scanning" class="text-text-dim">{{ t('maint.scanning','正在后台检查…') }}</span>
        <button class="ml-auto" @click="failOnly=!failOnly" :class="{'text-accent-danger':failOnly}">{{ t('maint.fail','仅看失败') }} · {{ failures }}</button>
        <button @click="box.open=false">{{ t('maint.later','稍后处理') }}</button>
      </div>
      <div class="max-h-[60vh] overflow-auto space-y-4">
        <section v-for="g in groups" :key="g.title">
          <div class="flex items-center gap-3 sticky top-0 bg-bg-panel py-2 font-bold">
            {{ g.title }} · {{ g.rows.length }}
            <button v-if="g.batch.length" class="ml-auto text-accent-primary disabled:opacity-40" :disabled="mods.activeLocked" @click="app.runMaintenance(g.batch)">{{ t('maint.update','更新本组') }} · {{ g.batch.length }}</button>
          </div>
          <div v-for="r in g.rows" :key="r.id" class="rounded-lg bg-bg-inset mb-1 flex gap-3 items-center px-3 py-2">
            <div class="flex-1 min-w-0">
              <strong>{{ r.title }}</strong>
              <p class="text-xs text-text-dim truncate" :title="r.detail">{{ r.detail }}</p>
              <p v-if="r.reason" class="text-xs text-accent-danger">{{ r.reason }}</p>
            </div>
            <span v-if="r.status!=='ready'" :class="r.status==='failed'?'text-accent-danger':'text-accent-success'">{{ labels[r.status] }}</span>
            <template v-if="!['running','waiting'].includes(r.status)">
              <button v-if="r.kind==='inventory'" @click="view(r)">{{ t('maint.view','查看') }}</button>
              <button v-if="r.status!=='done' && canRun(r)" class="text-accent-primary disabled:opacity-40" :disabled="mods.activeLocked" @click="app.runMaintenance([r])">{{ action(r) }}</button>
              <button v-if="r.status!=='done' && maintenanceVersion(r)" class="text-text-dim" @click="app.ignoreMaintenance(r,true)">{{ t('maint.skip','忽略该版本') }}</button>
              <button class="text-text-dim" @click="app.ignoreMaintenance(r)">{{ r.status==='done'?t('maint.ok','完成'):t('maint.dismiss','本次略过') }}</button>
            </template>
          </div>
        </section>
        <p v-if="!groups.length" class="text-text-dim py-4">{{ t('maint.empty','没有符合条件的项目') }}</p>
      </div>
    </div>
  </CommonModalShell>
</template>
<script setup>
import {computed, ref} from 'vue'
import {useAppStore} from '../stores/appStore'
import {useModStore} from '../../features/mod/stores/modStore'
import {useWorkspaceStore} from '../../features/workspace/workspaceStore'
import {affectsActive, maintenanceVersion} from '../stores/app/maintenancePlan'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { t } from '../../shared/i18n'
const app=useAppStore(), mods=useModStore(), workspace=useWorkspaceStore(), box=app.maintenance
const failOnly=ref(false)
const pending=computed(()=>box.rows.filter(r=>r.status!=='done').length)
const failures=computed(()=>box.rows.filter(r=>r.status==='failed').length)
const labels=computed(()=>({done:t('maint.done','已完成'),running:t('maint.run','处理中'),failed:t('maint.error','未完成'),waiting:t('maint.wait','等待选择')}))
const canRun=r=>r.kind!=='check' && (r.kind!=='inventory' || (r.item.workshopId && ['missing','update'].includes(r.item.status)) || r.item.status==='deleted' && r.item.pathHash)
const action=r=>r.item.status==='deleted'?t('maint.remove','清除失效记录'):r.item.status==='missing'?t('maint.fill','补齐'):r.kind==='tools'?t('maint.tool','处理工具'):t('maint.get','更新')
const rows=computed(()=>{
  const active=mods.activeIds.map(id=>mods.takeModById(id)).filter(Boolean)
  return box.rows.map(r=>({row:r,group:!['inventory','managed-mods'].includes(r.kind)?2:affectsActive(r,active)?0:1}))
})
const batch=r=>['ready','failed'].includes(r.status) && (r.kind==='managed-mods' || r.kind==='external-data' || r.kind==='inventory' && r.item.status==='update' && r.item.workshopId)
const activeUpdates=computed(()=>rows.value.filter(x=>x.group===0 && batch(x.row)).map(x=>x.row))
const groups=computed(()=>[t('maint.active','影响已启用'),t('maint.other','其他更新与库存变化'),t('maint.assets','工具和资料库')].map((title,i)=>{
  const list=rows.value.filter(x=>x.group===i && (!failOnly.value||x.row.status==='failed')).map(x=>x.row)
  return {title,rows:list,batch:list.filter(batch)}
}).filter(g=>g.rows.length))
function view(row){ box.open=false; workspace.openWorkspaceForStartupChanges([row.item]) }
</script>
