import { computed, reactive, ref, shallowRef, watch } from 'vue'
import { defineStore } from 'pinia'
import { useAppStore } from '../../app/stores/appStore'
import { useTaskStore } from '../../app/stores/taskStore'
import { useConfirmStore } from '../../shared/components/modal/confirmStore'
import { t } from '../../shared/i18n'
import { ISSUE_TYPE } from '../../shared/lib/constants'
import { useProfileStore } from '../profiles/profileStore'
import { useModStore } from '../mod/stores/modStore'
import { normalizePackageId as pid } from '../mod/lib/modIdentity'
import { canDeactivate } from '../mod/lib/modConflicts'
import { useMissingInstallStore } from './missingInstallStore'
import { useSupplementStore } from './supplementStore'

export const useSavePrecheckStore = defineStore('savePrecheck', () => {
  const app = useAppStore()
  const mods = useModStore()
  const profiles = useProfileStore()
  const missing = useMissingInstallStore()
  const installed = useSupplementStore()
  const dialog = useConfirmStore()
  const tasks = useTaskStore()
  const isVisible = ref(false)
  const manual = ref(false)
  // Reuse the active list's cached issue map. No network or dependency tree scan while editing.
  const affectedCount = computed(() => {
    const issues = mods.modIssues
    return mods.activeIds.filter(id=>(issues.get(String(id).toLowerCase()) || []).some(issue=>
      issue.type===ISSUE_TYPE.ERROR_MISSING_DEPENDENCY || issue.type===ISSUE_TYPE.ERROR_INACTIVE_DEPENDENCY
    )).length
  })
  const markedOwners = ref([])
  const action = ref('')
  const analysis = shallowRef(null)
  const busy = ref(false)
  const checking = ref(false)
  const warning = ref('')
  const choices = reactive({})
  const progress = reactive({})
  const checkedMissing = reactive({})
  const profile = () => profiles.activeContext?.profile_id || profiles.currentProfileId
  const signature = () => JSON.stringify([profile(), mods.dataVersion, mods.activeIds])
  let session = null
  let checked = ''
  let revision = 0

  const locked = computed(() => busy.value || checking.value || mods.activeLocked || app.isScanRunning)
  const choice = row => row.choiceOptions?.find(o => o.id === (choices[row.id] || row.defaultChoiceId))
    || row.choiceOptions?.[0]
  const option = row => row.kind === 'choice'
    ? row.options.find(o => o.id === installed.getChoiceSelection(row.id)) : row
  const selected = row => row.kind === 'choice' ? !!option(row) : installed.isRootChecked(row.id)
  const checkedRows = computed(() => installed.state.groups.flatMap(group => group.rows))
  const rows = computed(() => {
    const all = [...checkedRows.value]
    const unknown = new Map()
    for (const row of analysis.value?.rows || []) {
      if (row.groupKey.startsWith('missing_')) all.push({...row, kind:'missing', severity:'danger'})
    }
    for (const item of analysis.value?.unknownItems || []) {
      for (const id of item.unknownDependencyIds || [item.packageId]) {
        if (!id) continue
        if (!unknown.has(id)) unknown.set(id, {id:'unknown:'+id, packageId:id, title:mods.displayModName(id),
          owners:[], severity:'danger', kind:'unknown'})
        const row = unknown.get(id)
        row.owners.push(...(item.ownerIds || []))
        if (item.canCleanup) row.fromActiveList = true
      }
    }
    return [...all, ...unknown.values()]
  })
  const required = computed(() => rows.value.filter(row => row.severity === 'danger'))
  const optional = computed(() => checkedRows.value.filter(row => row.severity !== 'danger'))
  const groups = computed(() => {
    const byId = new Map()
    const active = new Map(mods.activeIds.map((token,i) => [pid(token), {token, index:i+1}]))
    for (const row of required.value) {
      const owners = new Set((row.rootOwners ?? row.owners ?? []).map(pid).filter(id => active.has(id)))
      if (!owners.size) owners.add('')
      for (const id of owners) {
        if (!byId.has(id)) {
          const {token,index} = active.get(id) || {}
          const asset = token && mods.takeModById(token)
          byId.set(id, {pid:id, token, index, rows:[], status:'active',
            name:token ? mods.displayModName(token) : t('preflight.standalone','清单中的其他必要项'),
            store:asset?.store, assetId:asset?.path_hash || asset?.path, localVersion:asset?.local_version_id,
            protected:!token || !!asset?.has_package_conflict})
        }
        byId.get(id).rows.push(row)
      }
    }
    return [...byId.values()].sort((a,b)=>(a.index || Infinity)-(b.index || Infinity))
  })

  function close(ok) {
    const prior = session
    session = null
    revision++
    isVisible.value = busy.value = checking.value = false
    checked = warning.value = ''
    analysis.value = null
    for (const state of [choices,progress,checkedMissing]) for (const key of Object.keys(state)) delete state[key]
    installed.resetDialogState()
    markedOwners.value=[]
    manual.value=false
    prior?.resolve?.(ok)
  }

  const current = target => !!target && target === session && target.profile === profile()
  const failed = () => t('preflight.try_again','处理未完成，请重新检查后再试。')
  async function refresh(reset = false) {
    const target = session
    if (!current(target)) return false
    const run = ++revision
    checking.value = true
    try {
      let data, before
      // Fetching missing metadata can itself change the inventory. Don't accept a stale result.
      do {
        before = signature()
        data = await missing.buildAnalysis([...mods.activeIds])
        if (!current(target) || run !== revision) return false
      } while (before !== signature())
      analysis.value = data
      installed.prepareForSave(reset)
      checked = before
      warning.value = ''
      for (const id of Object.keys(progress)) {
        if (!data.rows.some(row => row.id === id)) delete progress[id]
      }
      return true
    } catch {
      if (current(target) && run === revision) {
        checked = ''
        warning.value = failed()
      }
      return false
    } finally {
      if (run === revision) checking.value = false
    }
  }

  watch(profile, () => { if (session && !current(session)) close(false) }, {flush:'sync'})
  watch(() => isVisible.value ? signature() : '', value => {
    if (value && !busy.value && !checking.value && value !== checked) void refresh()
  })

  async function ensure({actionLabel=t('common.action.save','保存'), manual:inspect=false} = {}) {
    if (!inspect && app.settings.enable_action_prechecks === false) return true
    if (session || installed.isVisible || missing.isVisible || mods.activeLocked) return false
    const target = session = {profile:profile()}
    manual.value=inspect
    action.value = actionLabel
    const ready = await refresh(true)
    if (!current(target)) return false
    if (!inspect && ready && !required.value.length) {
      close(true)
      return true
    }
    isVisible.value = true
    return new Promise(resolve => { target.resolve = resolve })
  }

  const cancel = () => { if (!busy.value && !dialog.isVisible) close(false) }
  const valid = target => current(target) && !mods.activeLocked && !app.isScanRunning && checked === signature()
  const canStop = owner => !!owner.token && canDeactivate(mods,owner)
  const hasRow = row => rows.value.some(r => r.id === row.id)
  const skip = () => { if (!locked.value && valid(session)) close(true) }

  async function change(operation, resume = false) {
    const target = session
    if (locked.value || !valid(target)) return
    busy.value = true
    try {
      const success = await operation(target)
      if (!current(target)) return
      if (!success) {
        if (checked !== signature()) await refresh()
        else if (success === false) warning.value = failed()
        return
      }
      if (await refresh() && resume && valid(target) && !required.value.length) close(true)
    } catch {
      if (current(target)) warning.value = failed()
    } finally {
      if (current(target)) busy.value = false
    }
  }

  const eligible = computed(()=>groups.value.filter(canStop))
  const markedGroups = computed(()=>eligible.value.filter(g=>markedOwners.value.includes(g.token)))
  function selectOwners(on) {
    markedOwners.value=on ? eligible.value.map(g=>g.token) : []
  }
  const disableSelected = () => change(async target=>{
    const ids=markedGroups.value.filter(canStop).map(g=>g.token)
    if (!ids.length || !valid(target)) return
    const success=await mods.changeModsActive(ids,false)
    if (success) selectOwners(false)
    return success
  })
  const disable = owner => change(async target => {
    if (!canStop(owner)) return
    const ok = manual.value || await dialog.confirmAction(t('preflight.disable','停用当前 Mod'),
      t('preflight.confirm_disable','将「{name}」移到停用列表？会保留文件和 Steam 订阅。',{name:owner.name}),
      {confirmText:t('ui.log_issue.disable','停用')})
    if (!ok || !valid(target) || !canStop(owner)) return
    return mods.changeModsActive([owner.token], false)
  })

  const enable = row => change(async () => {
    if (!hasRow(row)) return
    const item = row.kind === 'missing' ? choice(row) : option(row)
    if (!item?.packageId || !mods.hasRealModById(item.packageId)) return false
    const removeIds = row.kind === 'missing' ? [row.packageId] : item.removeIds
    return installed.applySelectionPayload({addIds:[item.packageId],removeIds}, {silent:true})
  })

  const cleanup = row => change(async () => {
    if (!row.fromActiveList || !hasRow(row) || mods.hasRealModById(row.packageId)) return
    return !!await missing.cleanupUnknownActiveItems([row.packageId])
  })

  const confirm = () => change(async () => {
    const payload = installed.collectSelectionPayload()
    if (payload.addIds.length || payload.removeIds.length) {
      return installed.applySelectionPayload(payload,{silent:true})
    }
    if (required.value.length) {
      warning.value = t('preflight.unresolved','仍有必要项未处理，请补齐依赖或停用对应的 Mod。')
      return
    }
    return true
  }, true)

  function protectedReason(row) {
    const id = pid(choice(row)?.packageId || row.packageId)
    if (!id || mods.hasRealModById(id)) return ''
    if (mods.trashedPackageIds.includes(id)) return t('preflight.trashed','垃圾缓存或已屏蔽')
    if (mods.disabledMods.some(m=>pid(m.package_id)===id)) return t('preflight.disabled','已禁用')
    return ''
  }
  function canInstall(row) {
    const item = choice(row)
    return row.kind === 'missing' && ['git','workshop'].includes(item?.source?.kind)
      && !mods.hasRealModById(item.packageId) && !protectedReason(row)
      && !['pending','scanning'].includes(progress[row.id])
  }
  const available = computed(()=>required.value.filter(canInstall))
  const marked = row => !!checkedMissing[row.id] && checkedMissing[row.id] === choice(row)?.id
  const picked = computed(()=>available.value.filter(marked))
  function mark(row,on) {
    if (on && canInstall(row)) checkedMissing[row.id] = choice(row).id
    else delete checkedMissing[row.id]
  }
  function selectMissing(on) {
    if (locked.value) return
    for (const row of available.value) mark(row,on)
  }
  const installSelected = (download=false) => submit(picked.value,download)
  const install = (row,download=false) => submit([row],download)
  async function submit(requested,download) {
    const target = session
    if (locked.value || !valid(target)) return
    const batches = new Map()
    for (const row of requested) {
      if (!hasRow(row) || !canInstall(row)) continue
      const s = choice(row).source
      if (!batches.has(s.kind)) batches.set(s.kind,new Map())
      const group = batches.get(s.kind)
      group.set(String(s.workshopId || s.url),s)
    }
    if (!batches.size) return
    // Mark every view of a shared source before the first await, even across owners.
    const batchRows = available.value.filter(row=>{
      const s=choice(row).source
      return batches.get(s.kind)?.has(String(s.workshopId || s.url))
    })
    for (const row of batchRows) {
      progress[row.id]='pending'
      mark(row,false)
    }
    await Promise.all([...batches].map(async ([kind,group])=>{
      const ids = batchRows.filter(row=>choice(row).source.kind===kind).map(row=>row.id)
      let ok = false
      try {
        const sources = [...group.values()]
        const result = download ? await app.downloadInstallSources(sources) : await app.subscribeInstallSources(sources)
        if (!result || result.success===false) throw new Error()
        if (result.taskId) await tasks.waitForTaskCompletion(result.taskId)
        ok = true
      } catch { /* leave retry on unavailable entries */ }
      if (!current(target)) return
      for (const id of ids) if (progress[id]==='pending') progress[id]=ok?'scanning':'retry'
      if (ok) {
        const timer = window.setTimeout(()=>{
          if (!current(target)) return
          for (const id of ids) if (progress[id]==='scanning') progress[id]='retry'
        },30000)
        timer?.unref?.()
      }
    }))
    if (current(target) && !busy.value) await refresh()
  }

  return {manual, affectedCount, eligible, markedOwners, markedGroups, selectOwners, disableSelected, isVisible, action, busy, checking, locked, warning, choices, progress, groups, required, optional,
    protectedReason, canInstall, available, picked, mark, marked, selectMissing, installSelected,
    ensure, refresh, confirm, cancel, skip, disable, canStop, selected, option, choice, enable, install, cleanup}
})
