import {computed,ref,shallowRef,watch} from 'vue'
import {defineStore} from 'pinia'
import {useProfileStore} from '../profiles/profileStore'
import {useModStore} from '../mod/stores/modStore'
import {useConfirmStore} from '../../shared/components/modal/confirmStore'
import {t} from '../../shared/i18n'
import {toast} from '../../shared/lib/common'
import {normalizePackageId as pid} from '../mod/lib/modIdentity'
import {compareOrders} from './orderDiff'

const equal = (a,b)=>Array.isArray(a) && Array.isArray(b) && a.length===b.length && a.every((id,i)=>id===b[i])

export const useOrderWorkspaceStore = defineStore('orderWorkspace',()=>{
  const profiles = useProfileStore()
  const mods = useModStore()
  const confirm = useConfirmStore()
  const owner = computed(()=>mods.inventoryProfileId && profiles.currentProfileId===mods.inventoryProfileId
    && profiles.activeContext?.profile_id===mods.inventoryProfileId ? mods.inventoryProfileId : '')
  const api = ()=>window.pywebview?.api
  const platform = shallowRef(null)
  const game = shallowRef(null)
  const draft = shallowRef(null)
  const pending = ref(false)
  const error = ref(false)
  const revision = ref(null)
  const writing = ref(false)
  const visible = ref(false)
  const synced = computed(()=>equal(platform.value,game.value))
  const stale = computed(()=>!!draft.value && !equal(platform.value,draft.value.base))
  const saved = computed(()=>!!draft.value && equal(draft.value.ids,mods.activeIds))
  const changes = computed(()=>compareOrders(platform.value||[],game.value||[]))
  const unavailable = computed(()=>{
    const blocked = new Set(mods.trashedPackageIds)
    return (draft.value?.ids||[]).filter(token=>{
      if (blocked.has(pid(token)) && !mods.hasRealModById(token)) return true
      const m = mods.takeModById(token)
      return m?.disabled || (token.endsWith('_steam') && m?.store!=='workshop' && !m?.coexist_workshop_variant)
    })
  })
  let queue = Promise.resolve()
  let generation = 0
  function enqueue(job) {
    const key = owner.value, run = generation
    const current = ()=>key && run===generation && key===owner.value
    if (!key || !api()?.load_order_workspace) return Promise.resolve(false)
    queue = queue.then(async()=>{
      if (!current()) return false
      try {
        return await job(key,current)
      } catch {
        if (current()) error.value=true
        return false
      }
    })
    return queue
  }

  const refresh = () => enqueue(async(key,current)=>{
    const response=await api().load_order_workspace(key)
    if (!current()) return false
    if (response?.status!=='success' || response.data?.profile!==key) throw new Error()
    const snapshot=response.data
    platform.value=snapshot.platform
    game.value=snapshot.game
    if (revision.value!==snapshot.revision) {
      draft.value=snapshot.draft
      pending.value=!!draft.value && !equal(draft.value.ids,platform.value) && !equal(draft.value.ids,mods.activeIds)
    }
    revision.value=snapshot.revision
    error.value=revision.value===null
    return !error.value
  })

  async function write(key,current,payload) {
    if (revision.value===null) return false
    writing.value=true
    try {
      const r=await api().load_order_draft(key,payload,revision.value)
      if (!current()) return false
      if (r?.status!=='success') throw new Error()
      draft.value=r.data.draft
      revision.value=r.data.revision
      pending.value=false
      error.value=false
      return true
    } finally {
      if (current()) writing.value=false
    }
  }
  const flush = () => enqueue(async(key,current)=>{
    // A recovered draft is never replaced by startup scans or a different editing session.
    if (pending.value) return !mods.isDirty
    if (!mods.isDirty) return !draft.value || write(key,current,null)
    if (saved.value) return true
    return write(key,current,{ids:[...mods.activeIds],base:[...mods.savedActiveIds]})
  })
  watch(owner,()=>{
    generation++
    revision.value=platform.value=game.value=draft.value=null
    error.value=pending.value=writing.value=visible.value=false
    if (owner.value) {
      void refresh()
      void flush()
    }
  },{immediate:true,flush:'sync'})
  watch(()=>[mods.activeIds.slice(),mods.savedActiveIds.slice()],(_now,prior)=>{
    if (!owner.value) return
    if (!equal(prior?.[1],mods.savedActiveIds)) void refresh()
    void flush()
  })
  watch(()=>mods.activeLocked,()=>{void refresh()})
  async function open() {
    visible.value=true
    await refresh()
    if (error.value===false && !pending.value && mods.isDirty) await flush()
  }
  async function discard() {
    const before = revision.value, key = owner.value
    if (!pending.value || !await confirm.confirmAction(t('order26.drop','丢弃草稿'),
      t('order26.drop_hint','仅移除上次的草稿，保留正式清单和当前编辑内容。'))) return
    if (!pending.value || before!==revision.value || key!==owner.value) return
    if (await enqueue((id,current)=>revision.value===before && write(id,current,null))) await flush()
  }
  async function restore() {
    if (!pending.value || !mods.allowActiveEdit() || unavailable.value.length) return false
    const before=revision.value, key=owner.value
    if ((stale.value || mods.isDirty) && !await confirm.confirmAction(t('order26.restore','恢复到编辑区'),
      t('order26.confirm','正式清单或当前编辑内容有变化。将以草稿替换编辑区，可撤销。正式清单和游戏配置保持不变。'))) return false
    if (!await refresh() || !pending.value || before!==revision.value || key!==owner.value || !mods.allowActiveEdit() || unavailable.value.length) return false
    const ids=[...draft.value.ids]
    await mods.runListHistoryTransaction({type:'restore-draft',label:t('order26.restored','恢复清单草稿')},()=>{
      mods.setListIds('active',ids)
      mods.updateInactiveIds()
    })
    pending.value=false
    visible.value=false
    toast.success(t('order26.review','草稿已恢复，请核对后保存。'))
    return true
  }
  return {owner,platform,game,draft,pending,synced,error,writing,stale,saved,unavailable,changes,
    visible,refresh,flush,open,discard,restore}
})
