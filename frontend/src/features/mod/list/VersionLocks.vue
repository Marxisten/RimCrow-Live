<template>
  <button type="button" data-version-open @click.stop="mods.versionScope=[]"
    class="inline-flex h-6 items-center gap-1 whitespace-nowrap rounded-md border border-border-base/15 bg-bg-inset/50 px-2 text-xs font-medium tracking-normal text-text-soft hover:text-accent-success">
    <Lock class="size-3.5"/>{{ t('versionLocks.title','版本锁定') }}
    <span v-if="counts.locked" class="tabular-nums text-accent-success">{{ counts.locked }}</span>
    <span v-if="counts.update" class="text-accent-warn">↑{{ counts.update }}</span>
  </button>
  <CommonModalShell v-if="open" :show="open" size="wide" panel-class="!max-w-[1160px] !max-h-[840px]" accent="success"
    :title="t('versionLocks.title','版本锁定')" :close-on-esc="!busy" :close-on-backdrop="false" :show-close="!busy" @close="close"
    :description="t('versionLocks.hint','锁定后从本地加载。工坊继续接收更新，只在你确认时替换本地文件。')">
    <div data-version-desk class="flex h-full flex-col gap-3 px-5 py-4 text-sm font-normal tracking-normal">
      <div v-if="!review && !history" class="flex flex-wrap items-center justify-between gap-2">
        <nav class="flex flex-wrap gap-1 rounded-lg bg-bg-inset/60 p-1">
          <button v-for="tab in tabs" :key="tab.id" type="button" :data-version-tab="tab.id" :aria-pressed="filter===tab.id"
            class="rounded-md px-2.5 py-1.5 text-xs font-medium hover:bg-bg-overlay/10"
            :class="filter===tab.id?'bg-accent-success/20 text-accent-success':'text-text-soft'" :disabled="busy" @click="filter=tab.id">
            {{ tab.label }} <span class="ml-1 tabular-nums">{{ tab.n }}</span>
          </button>
        </nav>
        <label class="flex min-w-44 flex-1 items-center gap-2 rounded-lg border border-border-base/10 bg-bg-inset px-2.5 py-2 text-text-dim sm:max-w-72">
          <Search class="size-4 shrink-0"/><input v-model.trim="query" type="search" class="min-w-0 flex-1 bg-transparent text-sm text-text-main outline-none"
            :disabled="busy" :placeholder="t('versionLocks.search','搜索名称、包名、工坊编号或 #序号')"/>
        </label>
      </div>
      <div v-else class="flex items-center gap-3">
        <button class="vl-btn" type="button" :disabled="busy" @click="back"><ArrowLeft class="size-4"/>{{ t('versionLocks.back','返回列表') }}</button>
        <strong class="min-w-0 truncate">{{ history ? history.row.name : labels[action] }}</strong>
        <span class="text-xs text-text-soft">{{ history ? t('versionLocks.history','历史版本') : advice }}</span>
      </div>
      <div v-if="busy" class="rounded-lg border border-accent-primary/20 bg-accent-primary/5 p-3 text-accent-primary" role="status">
        <div class="mb-2 flex items-center gap-2">
          <LoaderCircle class="size-4 animate-spin"/>
          <span>{{ cancelling ? t('versionLocks.stopping','正在取消，请稍候') : applying ? t('versionLocks.saving','正在备份、校验并应用') : t('versionLocks.inspect','正在比对文件和依赖') }}</span>
          <span class="min-w-0 flex-1 truncate text-text-soft">{{ byId.get(progress.package)?.name || progress.package }}</span>
          <span class="tabular-nums">{{ progress.current || 0 }} / {{ progress.total || 0 }}</span>
        </div>
        <div class="h-1.5 overflow-hidden rounded-full bg-bg-inset"><div class="h-full bg-accent-primary transition-all" :style="{width:(100*(progress.current||0)/(progress.total||1))+'%'}"/></div>
      </div>
      <div v-if="message || reason" role="status" class="flex items-center gap-2 rounded-lg border border-border-base/10 bg-bg-inset/60 p-2.5 text-xs"
        :class="failed||(!message && reason)?'text-accent-warn':'text-accent-success'">
        <Info class="size-4 shrink-0"/><span>{{ message||reason }}</span>
      </div>

      <div v-if="history" class="min-h-0 flex-1 space-y-2 overflow-y-auto">
        <div v-for="item in history.items" :key="item.id" class="flex items-center gap-4 rounded-lg border border-border-base/10 bg-bg-inset/50 p-3">
          <History class="size-5 text-text-dim"/><b>{{ item.version || date(item.modified) }}</b>
          <code class="text-xs text-text-dim">{{ item.id.slice(0,12) }}</code>
          <span v-if="history.row.pin?.stable===item.id" class="text-accent-success">{{ t('versionLocks.good','已验证') }}</span>
          <span class="flex-1"/>
          <span v-if="item.current" class="text-accent-success">{{ t('versionLocks.current','当前版本') }}</span>
          <button v-else class="vl-btn" :disabled="!!reason||busy" @click="preview('history',[history.row.id],item.id)">{{ labels.history }}</button>
        </div>
        <p v-if="!history.items.length" class="p-8 text-center text-text-dim">{{ t('versionLocks.noHistory','还没有历史快照。锁定或更新时会保留完整文件。') }}</p>
      </div>
      <div v-else class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-xl border border-border-base/15">
        <div class="vl-grid border-b border-border-base/10 bg-bg-inset/70 text-xs text-text-soft">
          <input type="checkbox" data-version-all class="size-4 accent-accent-success" :disabled="busy||!bulkIds.length"
            :checked="allChosen" :indeterminate="!!selected.length && !allChosen"
            :aria-label="t('versionLocks.allShown','选择筛选结果')" @change="chooseAll($event.target.checked)"/>
          <span>#</span>
          <span>{{ t('versionLocks.selected','已选 {n} / {total} 项',{n:selected.length,total:visible.length}) }}</span>
          <span>{{ review ? t('versionLocks.before','原本地版本') : t('versionLocks.local','本地版本') }}</span>
          <span>{{ review ? t('versionLocks.after','目标版本') : t('versionLocks.online','工坊版本') }}</span>
          <span>{{ t('versionLocks.state','状态') }}</span><span/>
        </div>
        <div class="min-h-0 flex-1 divide-y divide-border-base/10 overflow-y-auto" :key="pageKey">
          <div v-for="row in visible.slice(0,limit)" :key="row.id" :data-version-row="row.id"
            class="hover:bg-bg-overlay/5" :class="chosen.has(row.id) && 'bg-accent-success/5'">
            <div class="vl-grid">
              <input :id="'vl-'+row.position" type="checkbox" class="size-4 accent-accent-success"
                :disabled="busy || (review && !row.report.eligible)" :checked="chosen.has(row.id)" @change="choose(row.id,$event.target.checked)"/>
              <span class="text-xs tabular-nums text-text-dim">{{ row.position }}</span>
              <label :for="'vl-'+row.position" class="min-w-0 cursor-pointer" :title="row.name+' · '+row.id">
                <span class="block truncate font-semibold text-text-main">{{ row.name }}</span>
                <span class="block truncate font-mono text-xs text-text-dim">{{ row.id }}</span>
              </label>
              <span class="min-w-0 truncate text-xs" :title="review ? revision(row.report.version,row.report.previous) : source(row.local,row.pin)" :class="!review&&!row.online?'text-accent-success':'text-text-soft'">
                {{ review ? revision(row.report.version,row.report.previous) : source(row.local,row.pin) }}
              </span>
              <span class="min-w-0 truncate text-xs" :title="review ? revision(row.report.next,row.report.digest) : source(row.remote)" :class="!review&&row.online?'text-accent-primary':'text-text-soft'">
                {{ review ? revision(row.report.next,row.report.digest) : source(row.remote) }}
              </span>
              <span class="flex items-center gap-1 text-xs" :class="tone(row)">
                <component :is="row.pin ? Lock : row.online ? Cloud : Folder" class="size-3.5 shrink-0"/>{{ stateLabel(row) }}
              </span>
              <button v-if="!review && (row.local||row.pin)" class="rounded p-1 text-text-dim hover:text-accent-primary" type="button"
                :title="t('versionLocks.history','历史版本')" :disabled="busy" @click="showHistory(row)"><History class="size-4"/></button>
            </div>
            <div v-if="row.report && (row.report.message || row.report.added?.length || row.report.removed?.length || row.report.missing?.length)"
              class="ml-[5.5rem] space-y-1 pb-2 pr-3 text-xs break-all">
              <p v-if="row.report.message" class="text-accent-warn">{{ row.report.message }}</p>
              <p v-if="row.report.added?.length" class="text-accent-primary">{{ t('versionLocks.added','新增依赖') }} · {{ depNames(row.report.added) }}</p>
              <p v-if="row.report.removed?.length" class="text-text-dim">{{ t('versionLocks.removed','取消依赖') }} · {{ depNames(row.report.removed) }}</p>
              <p v-if="row.report.missing?.length" class="text-accent-warn">{{ t('versionLocks.missing','未启用的新增依赖') }} · {{ depNames(row.report.missing) }}</p>
              <p v-for="peer in row.report.overlap" :key="peer.id" class="text-accent-warn">
                {{ t('versionLocks.overlap','与仍启用的 {name} 有同名 DLL，请单独核对',{name:depNames([peer.id])}) }} · {{ peer.files.join('、') }}
              </p>
            </div>
          </div>
          <button v-if="visible.length>limit" class="w-full py-3 text-xs text-accent-primary" @click="limit+=80">{{ t('sourceSwitch.more','显示更多') }}</button>
          <p v-if="!visible.length" class="py-12 text-center text-text-dim">{{ t('sourceSwitch.noMatch','没有匹配项') }}</p>
        </div>
      </div>
    </div>
    <template #footer>
      <div class="flex flex-wrap items-center gap-2 text-sm font-normal tracking-normal">
        <template v-if="busy">
          <span class="flex-1 text-xs text-text-soft">{{ t('versionLocks.keepOpen','完成前请保持窗口打开。可在提交前取消。') }}</span>
          <button class="vl-btn" type="button" :disabled="cancelling || !job" @click="cancel">{{ t('versionLocks.cancel','取消任务') }}</button>
        </template>
        <template v-else-if="history">
          <p class="text-xs text-text-dim">{{ t('versionLocks.files','快照保存在游戏 Mods 目录外。恢复前会再次校验内容。') }}</p>
        </template>
        <template v-else-if="review">
          <p class="min-w-44 flex-1 text-xs text-text-soft">{{ action==='check' ? t('versionLocks.readOnly','校验不会更改版本。') :
            t('versionLocks.commitInfo','只处理勾选项，自动保存平台清单。游戏配置在下次启动时同步。') }}</p>
          <span v-if="extra" class="text-xs tabular-nums text-text-soft" data-version-space>
            {{ t('versionLocks.space','预计额外空间约 {size}',{size:extra}) }}
          </span>
          <button v-if="action==='check'" class="vl-btn vl-primary" :disabled="!!reason||!changes.length" @click="preview('update',changes)">{{ labels.update }} · {{ changes.length }}</button>
          <button v-else class="vl-btn vl-primary" data-version-confirm :disabled="!!reason || !selected.length" @click="apply">
            <Check class="size-4"/>{{ t('versionLocks.confirm','确认应用 {n} 项',{n:selected.length}) }}
          </button>
        </template>
        <template v-else>
          <span class="mr-auto text-xs text-text-soft">{{ t('versionLocks.totals','已锁定 {locked} 项，可回退 {previous} 项',{locked:counts.locked,previous:counts.previous}) }}</span>
          <select class="vl-btn max-w-48 bg-bg-inset" :value="''" :disabled="!!reason||!selected.length" @change="moreAction">
            <option value="" disabled>{{ t('versionLocks.more','验证、修复与解锁') }}</option>
            <option v-for="op in ['stable','restore','repair','unlock','steam']" :key="op" :value="op" :disabled="!targets[op].length">{{ labels[op] }} · {{ targets[op].length }}</option>
          </select>
          <button v-for="op in ['check','rollback','update','lock']" :key="op" :data-version-action="op" type="button" class="vl-btn"
            :class="op==='lock'?'vl-primary':''" :disabled="!!(op==='check'?mods.isDirty:reason)||!targets[op].length" @click="preview(op,targets[op])">
            {{ labels[op] }} · {{ targets[op].length }}
          </button>
        </template>
      </div>
    </template>
  </CommonModalShell>
</template>

<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { ArrowLeft, Check, Cloud, Folder, History, Info, LoaderCircle, Lock, Search } from 'lucide-vue-next'
import CommonModalShell from '../../../shared/components/modal/CommonModalShell.vue'
import { useAppStore } from '../../../app/stores/appStore'
import { useProfileStore } from '../../profiles/profileStore'
import { useModStore } from '../stores/modStore'
import { useTitleStore } from '../stores/titleStore'
import { normalizePackageId } from '../lib/modIdentity'
import { listModTitle } from '../lib/modTitles'
import { lockRows, lockTargets, narrowRows, previewChoices } from '../lib/versionLocks'
import { t } from '../../../shared/i18n.js'

const app=useAppStore(), profile=useProfileStore(), mods=useModStore(), titles=useTitleStore()
const profileId=computed(()=>profile.activeContext?.profile_id||profile.currentProfileId)
const open=computed(()=>Array.isArray(mods.versionScope) || mods.versionScope==='locked')
const chosen=ref(new Set()), query=ref(''),filter=ref('all'), limit=ref(80)
const review=ref(null), history=ref(null), action=ref(''), job=ref(''), progress=ref({})
const busy=ref(false), applying=ref(false), cancelling=ref(false), failed=ref(false), message=ref('')
const labels=computed(()=>({
  lock:t('versionLocks.lock','锁定当前版本'),check:t('versionLocks.check','核对文件'),
  rollback:t('versionLocks.rollback','回退上一版'), update:t('versionLocks.preview','预览更新'),
  stable:t('versionLocks.stable','标记为已验证'), restore:t('versionLocks.restore','恢复已验证版本'),
  repair:t('versionLocks.repair','修复锁定副本'),unlock:t('versionLocks.unlock','解锁并保留本地'),
  steam:t('versionLocks.steam','解锁并切回工坊'),history:t('versionLocks.pick','恢复并锁定此版'),
}))
const advice=computed(()=>{
  switch(action.value){
    case 'stable': return t('versionLocks.stableHint','请在新地图和存档都能正常进入后，再标记这一批。')
    case 'check': return t('versionLocks.checkHint','已比对本地、锁定快照和工坊内容。若工坊已变化，可单独更新。')
    case 'repair': return t('versionLocks.repairHint','用已锁定的快照恢复本地文件。原有改动会另存快照。')
    case 'unlock': return t('versionLocks.unlockHint','停止版本保护，保留当前的本地加载来源和历史快照。')
    case 'steam': return t('versionLocks.steamHint','以后直接加载工坊更新，保留原有本地副本。')
    case 'lock': return t('versionLocks.lockHint','按当前加载来源锁定。已有的不同本地副本将先备份，顺序不变。')
    default: return t('versionLocks.updateHint','替换前会保留旧版，缺少新增依赖的更新会跳过。')
  }
})
const reason=computed(()=>mods.isDirty?t('versionLocks.dirty','启用清单有未保存的修改，请先保存再管理版本。'):
  mods.activeLocked?t('versionLocks.playing','游戏运行期间可以查看和核对，退出后可修改版本。'):
  app.isScanRunning||app.isLoading?t('versionLocks.scanning','请等待扫描或刷新完成。'):'')
const counts=computed(()=>{
  let locked=0, update=0, previous=0
  for(const item of mods.activeIds){
    const pin=mods.allModsMap.get(normalizePackageId(item))?.version_lock
    if (!pin) continue
    locked++
    if(pin.update || pin.missing) update++
    if(pin.previous) previous++
  }
  return {locked,update,previous}
})
const rows=computed(()=>open.value?lockRows(mods.activeIds,mods.allModsMap,titles.chinese):[])
const byId=computed(()=>new Map(rows.value.map(row=>[row.id,row])))
const tabs=computed(()=>[
  ['all',t('versionLocks.all','全部')],['open',t('versionLocks.open','未锁定')],
  ['locked',t('versionLocks.locked','已锁定')],['update',t('versionLocks.different','有差异')],
  ['previous',t('versionLocks.previous','可回退')]
].map(([id,label])=>({id,label,n:narrowRows(rows.value,id,'').length})))
const visible=computed(()=>review.value ? review.value.map(report=>({...byId.value.get(report.id),id:report.id,report}))
  : narrowRows(rows.value,filter.value,query.value))
const selectable=computed(()=>visible.value.filter(row=>!review.value||row.report.eligible))
const selected=computed(()=>selectable.value.filter(row=>chosen.value.has(row.id)))
const bulkIds=computed(()=>review.value?previewChoices(review.value):selectable.value.map(row=>row.id))
const allChosen=computed(()=>!!bulkIds.value.length && bulkIds.value.every(id=>chosen.value.has(id)))
const extra=computed(()=>{
  const bytes=selected.value.reduce((sum,row)=>sum+(row.report?.extraBytes||0),0)
  if(!bytes)return ''
  return bytes>=2**30 ? (bytes/2**30).toFixed(2)+' GiB' : Math.ceil(bytes/2**20)+' MiB'
})
const changes=computed(()=>visible.value.filter(row=>row.report?.state==='update'&&row.remote).map(row=>row.id))
const targets=computed(()=>Object.fromEntries(Object.keys(labels.value).map(op=>[op,lockTargets(selected.value,op)])))
const pageKey=computed(()=>[filter.value,query.value,!!review.value].join(':'))
const choose=(id,yes)=>yes?chosen.value.add(id):chosen.value.delete(id)
const chooseAll=yes=>{ chosen.value=new Set(yes?bulkIds.value:[]) }
const date=ms=>ms?new Date(Number(ms)<1e11?Number(ms)*1000:Number(ms)).toLocaleDateString():'—'
const source=(item,pin)=>item?(item.version||pin?.version||(pin?pin.digest.slice(0,10):date(item.file_modify_time))):'—'
const revision=(name,digest)=>[name,digest].filter(Boolean).join(' · ')||'—'
const depNames=ids=>ids.map(id=>listModTitle(mods.allModsMap.get(id),titles.chinese)||id).join('、')
const tone=row=>row.report?(row.report.message||row.report.missing?.length||row.report.overlap?.length||['drift','update'].includes(row.report.state)?'text-accent-warn':
  row.report.eligible?'text-accent-success':'text-text-dim'):row.changed?'text-accent-warn':row.pin?'text-accent-success':'text-text-soft'
function stateLabel(row){
  const r=row.report
  if(!r){
    if(row.pin?.missing) return t('versionLocks.drift','副本异常')
    if(row.changed) return t('versionLocks.different','有差异')
    if(row.pin) return row.pin.stable===row.pin.digest?t('versionLocks.good','已验证'):t('versionLocks.locked','已锁定')
    return row.online?t('versionLocks.steamSource','工坊加载'):t('versionLocks.localSource','本地加载')
  }
  if(r.state==='same')return t('versionLocks.same','内容相同')
  if(r.state==='drift')return t('versionLocks.drift','副本异常')
  if(r.state==='update'&&action.value==='check')return t('versionLocks.different','有差异')
  if(r.state==='offline')return t('versionLocks.offline','本地已核对')
  if(!r.eligible)return t('versionLocks.skipped','已跳过')
  if(r.create)return t('versionLocks.new','新建本地')
  if(r.replace)return t('versionLocks.replacing','备份后替换')
  return t('versionLocks.ready','可以应用')
}

let generation=0
const reset=()=>{review.value=null;history.value=null;action.value='';failed.value=false;message.value='';job.value=''}
const back=()=>{reset();chosen.value=new Set()}
const close=()=>{if(!busy.value)mods.versionScope=null}
watch(()=>mods.versionScope,scope=>{
  if(!Array.isArray(scope) && scope!=='locked') return
  back()
  query.value='';filter.value=scope==='locked'?'locked':'all'
  chosen.value=new Set(Array.isArray(scope)?scope.map(normalizePackageId):[])
},{immediate:true})
watch(pageKey,()=>{limit.value=80})
watch([filter,query],()=>{chosen.value=new Set()},{flush:'sync'})
watch(profileId,()=>{generation++;mods.versionScope=null;busy.value=false})
onBeforeUnmount(()=>{generation++})

const api=()=>window.pywebview.api
const body=response=>{
  if(response?.status!=='success')throw new Error(response?.message||t('versionLocks.error','版本任务失败，请重新检查'))
  return response.data
}
const showError=err=>{failed.value=true;message.value=err?.message||t('versionLocks.error','版本任务失败，请重新检查')}
async function showHistory(row){
  try {
    const selectedProfile=profileId.value
    const items=body(await api().mod_version_history(selectedProfile,row.id))
    if(open.value&&selectedProfile===profileId.value) history.value={row,items}
  } catch(error){showError(error)}
}
async function cancel(){
  cancelling.value=true
  try {body(await api().mod_version_status(job.value,true))}
  catch(error){cancelling.value=false;showError(error)}
}
function moreAction(event){
  const op=event.target.value
  event.target.value=''
  if (op)preview(op,targets.value[op])
}
const preview=(op,ids,target='')=>execute(false,op,ids,target)
const apply=()=>execute(true,action.value,selected.value.map(row=>row.id))
async function execute(commit,op,ids,target=''){
  if (busy.value||!ids.length||mods.isDirty||((commit||op!=='check')&&reason.value))return
  const run=++generation
  busy.value=true;applying.value=commit;cancelling.value=false;message.value='';failed.value=false
  progress.value={total:ids.length,current:0}
  try{
    if(commit)body(await api().mod_version_apply(job.value,ids))
    else{
      job.value=''
      const res=body(await api().mod_version_preview(profileId.value,[...mods.activeIds],ids,op,target))
      if(run!==generation)return
      job.value=res.token
    }
    while(run===generation){
      const info=body(await api().mod_version_status(job.value,false))
      if(run!==generation)return
      progress.value=info
      if(info.stage==='error')throw new Error(info.message)
      if(info.stage==='cancelled'){
        back();message.value=t('versionLocks.cancelled','已取消，当前版本保持不变');return
      }
      if(info.stage==='ready'){
        action.value=op;review.value=info.result;history.value=null
        chosen.value=new Set(previewChoices(info.result))
        return
      }
      if(info.stage==='done'){
        back()
        const ok=await app.refreshModCoreData(t('versionLocks.title','版本锁定'),{refreshRelated:false})
        if(!ok)throw new Error(t('versionLocks.refresh','已完成版本操作，请重新扫描以刷新列表。'))
        message.value=t('versionLocks.done','已处理 {n} 项，平台清单已保存。',{n:info.result})
        return
      }
      await new Promise(resolve=>setTimeout(resolve,300))
    }
  }catch(error){if(commit)back();showError(error)}
  finally{if(run===generation){busy.value=false;applying.value=false;cancelling.value=false}}
}
</script>

<style scoped>
.vl-grid {display:grid;grid-template-columns:1.15rem 2.4rem minmax(9rem,1fr) minmax(6.5rem,15%) minmax(6.5rem,15%) minmax(6.5rem,14%) 1.75rem;gap:.5rem;align-items:center;padding:.62rem .85rem}
.vl-btn {display:inline-flex;align-items:center;justify-content:center;gap:.35rem;border-radius:.6rem;padding:.52rem .75rem;border:1px solid rgb(var(--rgb-border-base)/.17);font-size:.82rem;font-weight:600;line-height:1.2}
.vl-btn:enabled:hover {background:rgb(var(--rgb-bg-overlay)/.1)}
.vl-btn:disabled {opacity:.42;cursor:not-allowed}
.vl-primary {color:rgb(var(--rgb-accent-success));background:rgb(var(--rgb-accent-success)/.13);border-color:rgb(var(--rgb-accent-success)/.45)}
@media(max-width:820px){.vl-grid{grid-template-columns:1rem 1.8rem minmax(6rem,1fr) 5rem 5rem 5.5rem 1.5rem;gap:.25rem;padding:.4rem}.vl-btn{padding:.4rem}}
</style>
