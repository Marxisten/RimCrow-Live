import { computed, ref, watch, toRaw } from 'vue'
import { useProfileStore } from '../../profiles/profileStore'
import { briefRunStats, planBriefStages } from '../lib/briefWorkflow.js'
import { defineStore } from 'pinia'
import { toast } from '../../../shared/lib/common'
import { useConfirmStore } from '../../../shared/components/modal/confirmStore'
import { t } from '../../../shared/i18n.js'
import { useAppStore } from '../../../app/stores/appStore'
import { missingModTitles } from '../lib/modTitles.js'
import { useTitleStore } from './titleStore'
import { useLocalizationStore } from './localizationStore'
import { useModStore } from './modStore'
import { briefSnapshot, buildBriefIndex, canReadBrief, compareBriefSnapshots, needsRelationsOnly, planBriefRun, previousTranslations } from '../lib/briefInventory.js'

// Keep deliberate rechecks distinct from ordinary pending IDs across stop/restart.
// Physical asset IDs are hashes, so the prefix cannot collide with an actual asset.
const reviewPrefix = 'review:'
const languageKey = (id, force) => (force ? 'zh-review:' : 'zh:') + id

export const useBriefStore = defineStore('modBriefs', () => {
  const mods = useModStore()
  const titles = useTitleStore()
  const language = useLocalizationStore()
  const languageStats = ref({ total: 0, done: 0, failed: 0 })
  const app = useAppStore()
  const confirm = useConfirmStore()
  const busy = ref(false)
  const audit = ref(null)
  const stopping = ref(false)
  const pauseReason = ref('')
  const progress = ref('')
  const runningIds = ref(new Set())
  const queuedIds = ref(new Set())
  const attemptedIds = ref(new Set())
  const lastRunIds = ref(new Set())
  const canAppend = computed(() => selected.value.filter(item =>
    !queuedIds.value.has(item.path_hash) && !attemptedIds.value.has(item.path_hash)))
  const phase = ref('')
  let enqueue = null
  const cooling = ref(false)
  let wake = null
  const index = computed(() => buildBriefIndex(mods.allModsMap.values(), mods.disabledMods))
  const selected = computed(() => mods.selectedMods.filter(canReadBrief))
  const inventory = computed(() => mods.getAvailableModInstances().filter(canReadBrief))

  // Steam variants are copies in takeModById. Always update the original record by physical ID.
  function asset(mod) {
    const base = mods.allModsMap.get(mod?.canonical_package_id || mod?.package_id)
    if (base?.path_hash === mod?.path_hash) return base
    if (base?.coexist_workshop_variant?.path_hash === mod?.path_hash) return base?.coexist_workshop_variant
    return null
  }
  function lookup(mod) {
    return asset(mod)?.ai_brief || mod?.ai_brief || {}
  }
  // Count against the physical inventory, without tracking every detail of 4,000
  // assets inside a selection-dependent component. Only status changes affect counts.
  const statusVersion = ref(0)
  const libraryState = ref('ready')
  let libraryGeneration = 0
  async function hydrateLibrary(pending = true) {
    const generation = ++libraryGeneration
    const profile = profileId.value
    const inventoryMap = mods.allModsMap
    const current = () => generation === libraryGeneration && profile === profileId.value &&
      inventoryMap === mods.allModsMap
    if (!pending || !profile) {
      libraryState.value = 'ready'
      return
    }
    libraryState.value = 'loading'
    try {
      // Yield first paint. Do not trigger a second inventory render for every
      // physical copy or accidentally replace the active source / unsaved order.
      await new Promise(resolve => window.setTimeout(resolve, 60))
      if (!current()) return
      const res = await window.pywebview.api.get_mod_list_library(profile)
      if (!current()) return
      if (res?.status !== 'success' || !res.data) throw new Error('library unavailable')
      let count = 0
      for (const base of inventoryMap.values()) {
        for (const asset of [base, base.coexist_workshop_variant]) {
          if (!asset?.path_hash) continue
          const fields = res.data[asset.path_hash]
          if (!fields || asset.ai_brief || runningIds.value.has(asset.path_hash)) continue
          Object.assign(asset, fields)
        }
        if (++count % 240 === 0) {
          await new Promise(resolve => window.setTimeout(resolve, 0))
          if (!current()) return
        }
      }
      statusVersion.value++
      libraryState.value = 'ready'
    } catch (error) {
      if (!current()) return
      libraryState.value = 'failed'
      console.warn('读取本地简介缓存失败', error)
    }
  }
  function publishBrief(row, next) {
    const previous = row.ai_brief
    row.ai_brief = next
    if (previous?.state !== next?.state || previous?.recheck_failed !== next?.recheck_failed ||
        previous?.failure_reason !== next?.failure_reason) statusVersion.value++
  }
  const overview = computed(() => {
    void statusVersion.value
    void mods.dataVersion
    void mods.allModsMap.size
    const problems = []
    let available = 0
    for (const base of toRaw(mods.allModsMap).values()) {
      for (const row of [base, base.coexist_workshop_variant]) {
        if (!canReadBrief(row)) continue
        available++
        const brief = row.ai_brief
        if (brief?.state === 'partial' || brief?.state === 'empty' || brief?.recheck_failed) {
          const token = row === base ? base.package_id : base.package_id + '_steam'
          problems.push(mods.takeModById(token))
        }
      }
    }
    return { problems, available }
  })
  const loadingLinks = ref(new Set())
  const checkedLinks = new WeakMap()
  async function fetchLinks(mod, refresh = false) {
    const target = asset(mod)
    const key = mod?.path_hash
    if (!target || !key || !window.pywebview?.api?.mod_brief_links || loadingLinks.value.has(key)
        || runningIds.value.has(key) || queuedIds.value.has(key)) return
    const before = target.ai_brief
    const profile = profileId.value
    const cached = checkedLinks.get(target)
    if (!refresh && cached?.profile === profile && cached?.brief === before && cached?.until > Date.now()) return
    loadingLinks.value.add(key)
    try {
      const res = await window.pywebview.api.mod_brief_links(key, profile, refresh)
      if (res?.status !== 'success') throw new Error('Steam')
      if (profileId.value !== profile || target !== asset(mod) || target.ai_brief !== before || runningIds.value.has(key)) return
      const delta = res.data || {}
      if (Object.keys(delta).some(field => before?.[field] !== delta[field] &&
          JSON.stringify(before?.[field]) !== JSON.stringify(delta[field]))) {
        publishBrief(target, { ...before, ...delta })
      }
      const retrySoon = target.ai_brief?.links_pending || target.ai_brief?.links?.incomplete
      checkedLinks.set(target, { profile, brief: target.ai_brief, until: Date.now() + (retrySoon ? 30000 : 300000) })
    } catch {
      if (profileId.value === profile && target === asset(mod) && target.ai_brief === before && !runningIds.value.has(key)) {
        publishBrief(target, { ...before, links: { ...before?.links, incomplete: true }, links_pending:true })
        checkedLinks.set(target, { profile, brief: target.ai_brief, until: Date.now() + 15000 })
      }
    } finally {
      loadingLinks.value.delete(key)
    }
  }
  const failures = computed(() => inventory.value.filter(item => lookup(item).state === 'partial' || lookup(item).recheck_failed))
  let cancelPreflight = null
  const stop = () => {
    stopping.value = true
    cancelPreflight?.()
    wake?.()
  }
  const stats = ref({tokens: 0, estimated: false, eta: null, rate: 0, active: 0, limit: 0})
  // Same range as SettingsAiTab and the same default as the AI config.
  const concurrency = computed(() => {
    const configured = Math.trunc(Number(app.settings.ai?.max_concurrency))
    return Number.isFinite(configured) ? Math.min(100, Math.max(1, configured)) : 3
  })
  const profiles = useProfileStore()
  const profileId = computed(() => profiles.activeContext?.profile_id || profiles.currentProfileId)
  const saved = ref([])
  const savedReviews = computed(() => new Set(saved.value.filter(key => key.startsWith(reviewPrefix))
    .map(key => key.slice(reviewPrefix.length))))
  const journalError = ref(false)
  const pendingLanguages = computed(() => saved.value.flatMap(key => {
    if (!key.startsWith('zh-review:') && !key.startsWith('zh:')) return []
    const id = key.split(':')[1], force = key.startsWith('zh-review:')
    const link = language.reviewable.get(id)
    return link && (force || !link.decision) ? [{id, force}] : []
  }))
  const resumable = computed(() => {
    if (!saved.value.length) return []
    const byKey = new Map(inventory.value.map(item => [item.path_hash, item]))
    const keys = new Set(saved.value.map(key => key.startsWith(reviewPrefix) ? key.slice(reviewPrefix.length) : key))
    return [...keys].map(key => byKey.get(key)).filter(item => item &&
      (savedReviews.value.has(item.path_hash) || lookup(item).state !== 'ready' || lookup(item).links_pending))
  })
  async function journal(profile, action, keys = []) {
    if (!window.pywebview?.api?.mod_brief_queue) return []
    try {
      const result = await window.pywebview.api.mod_brief_queue(profile, action, keys)
      if (result?.status === 'success') return result.data || []
    } catch { /* Keep the in-memory run available if checkpoint storage is unavailable. */ }
    journalError.value = true
    return null
  }
  const resumeCount = computed(() => resumable.value.length + pendingLanguages.value.length)
  let loadId = 0
  async function restoreQueue() {
    const id = ++loadId
    const profile = profileId.value
    if (!profile) return
    const keys = await journal(profile, 'list')
    if (id === loadId && profile === profileId.value && Array.isArray(keys)) saved.value = keys
  }
  async function discardQueue() {
    if (busy.value) return
    const profile = profileId.value
    if (await journal(profile, 'clear') && profileId.value === profile) saved.value = []
  }
  watch([profileId, () => mods.allModsMap.size > 0], ([profile, available], previous) => {
    if (previous?.[0] && previous[0] !== profile) {
      languageStats.value = { total: 0, done: 0, failed: 0 }
      saved.value = []
      lastRunIds.value = new Set()
      audit.value = null
      if (busy.value) stop()
    }
    if (available && profile && !busy.value) void restoreQueue()
  }, {immediate:true})
  // Only an explicit toolbar action may request a paid review of an unchanged item.
  function review(scope, mod) {
    return run(scope, mod, true)
  }
  async function run(scope, mod, manualReview = false) {
    if (libraryState.value !== 'ready') return
    if (busy.value) {
      // A manual addition shares the existing queue, backoff, progress and stop control.
      if (enqueue && !stopping.value && !pauseReason.value) {
        const additions = scope==='selected' ? canAppend.value : scope==='single' ? [mod] : []
        for (const item of additions) {
          if (canReadBrief(item) && !attemptedIds.value.has(item.path_hash) && !queuedIds.value.has(item.path_hash)
              && (manualReview || lookup(item).state !== 'ready' || lookup(item).links_pending)) {
            enqueue(item, manualReview)
          }
        }
      }
      return
    }
    const profile = profileId.value
    const retry = scope === 'retry' ? new Set(mod || []) : null
    const candidates = retry ? inventory.value.filter(item=>retry.has(item.path_hash) &&
      (['partial','empty'].includes(lookup(item).state) || lookup(item).recheck_failed)) :
      scope === 'resume' ? resumable.value : scope === 'failed' ? failures.value : scope === 'all' ? inventory.value : scope === 'selected' ? selected.value : [mod]
    const checkLanguages = manualReview || scope === 'all' || scope === 'resume'
    if (checkLanguages && language.loading) {
      busy.value = true
      stopping.value = false
      phase.value = 'local'
      try {
        await Promise.race([language.ensure(), new Promise(resolve => { cancelPreflight = resolve })])
      } finally {
        cancelPreflight = null
        busy.value = false
        phase.value = ''
      }
      if (profileId.value !== profile || stopping.value) return
    }
    const plannedLinks = new Set()
    const batches = (ids, force) => {
      const unique = [...new Set(ids)].filter(id => !plannedLinks.has(id))
      for (const id of unique) plannedLinks.add(id)
      const jobs = []
      for (let i = 0; i < unique.length; i += 6) jobs.push({ pairs: unique.slice(i, i + 6), force })
      return jobs
    }
    const languageJobs = scope === 'resume'
      ? [true, false].flatMap(force => batches(pendingLanguages.value.filter(p => p.force === force).map(p => p.id), force))
      : checkLanguages ? batches(language.plan(candidates, manualReview), manualReview) : []
    const linkKeys = jobs => jobs.flatMap(job => job.pairs.map(id => languageKey(id, job.force)))
    const rechecks = new Set()
    for (const item of candidates) {
      if (!canReadBrief(item)) continue
      const brief = lookup(item)
      if (brief.state === 'ready' && (manualReview ||
          (scope === 'resume' && savedReviews.value.has(item.path_hash)) ||
          ((retry || scope === 'failed') && brief.recheck_failed))) rechecks.add(item.path_hash)
    }
    const pendingKey = key => rechecks.has(key) ? reviewPrefix + key : key
    const plan = planBriefRun(candidates, lookup, rechecks)
    const { queue, cold } = plan
    let skipped = plan.skipped
    const titleQueue = retry ? [] : titles.plan(candidates.filter(canReadBrief))
    if (scope !== 'all' && !languageJobs.length && !queue.length && titleQueue.length) return titles.translate(null, candidates.filter(canReadBrief))
    const previous = scope === 'all' ? previousTranslations(candidates, lookup) : null
    let titleRun = null
    const before = briefSnapshot(candidates, lookup)
    const completed = new Set()
    if (!queue.length && !skipped && !languageJobs.length) return
    busy.value = true
    stopping.value = false
    pauseReason.value = ''
    let unwatchConcurrency
    const manual = []
    const active = new Set(mods.activeIds.map(id => mods.takeModById(id)?.path_hash))
    const stages = planBriefStages(queue, lookup, active, scope !== 'single' && scope !== 'failed' && !!window.pywebview?.api?.mod_brief_batch)
    const reviewCount = queue.filter(item => needsRelationsOnly(item, lookup(item))).length
    let failed = 0, done = 0, empty = 0, next = 0, total = queue.length
    const label = t('ui.brief.title', 'AI 简介')
    const halted = () => stopping.value || !!pauseReason.value || profile !== profileId.value
    const updateProgress = () => { progress.value = (done + failed + empty) + '/' + total }
    // All workers share one interruptible backoff after a provider rate limit.
    let cooldown = null, delay = 5000
    function slowDown() {
      if (cooldown || halted()) return
      cooling.value = true
      cooldown = new Promise(resolve => {
        const timer = setTimeout(() => wake?.(), delay)
        delay = Math.min(delay * 2, 60000)
        wake = () => {
          clearTimeout(timer)
          cooling.value = false
          wake = null
          cooldown = null
          resolve()
        }
      })
    }
    try {
      if ((queue.length || languageJobs.length || titleQueue.length) && scope !== 'single') {
        const previousHint = previous && (previous.titles || previous.briefs || previous.reused)
          ? '\n' + t('ui.brief.previous_plan', '有 {titles} 个标题、{briefs} 份简介待更新，新译成功前保留旧译。另有 {reused} 份简介原文未变，沿用译文。', previous)
          : ''
        const languageHint = plannedLinks.size ? '\n' + t('ui.localization.cost',
          '另检查 {n} 对汉化关联。仅发送候选双方的名称、包名、简介片段和匹配线索。', { n: plannedLinks.size }) : ''
        const titleHint = titleQueue.length ? '\n' + t('ui.titles.with_brief', '同时补译 {count} 个中文标题，分别保存结果。', {count: titleQueue.length}) : ''
        const recheckHint = rechecks.size ? '\n' + t('ui.brief.review_cost',
          '其中 {n} 项已完成，将重新检查冲突与关联，原文未变时保留中文译文。', {n: rechecks.size}) : ''
        const accepted = await confirm.confirmAction(label, t('ui.brief.cost',
          '优先检查已启用的风险项。约 {review} 份只需检查关系，{translate} 份需要翻译和检查。已跳过 {skip} 份。部分短简介将合并处理，可能产生模型费用。', { review: reviewCount, translate: queue.length - reviewCount, skip: skipped }) + previousHint + recheckHint + languageHint + titleHint,
          { type: 'info', confirmText: rechecks.size ? t('ui.brief.review_start', '开始复核') : t('ui.brief.start', '开始翻译') })
        if (!accepted) return
      }
      if (halted()) return
      audit.value = null
      lastRunIds.value = new Set()
      journalError.value = false
      stats.value = {tokens:0, estimated:false, eta:null, rate:0, active:0, limit:concurrency.value}
      languageStats.value = { total: plannedLinks.size, done: 0, failed: 0 }
      await journal(profile, 'add', [...queue.map(item => pendingKey(item.path_hash)), ...linkKeys(languageJobs)])
      queuedIds.value = new Set(queue.map(item => item.path_hash))
      updateProgress()
      // Read cached entries immediately. Only cold Workshop items share a lazy Steam request.
      const warm = new Map()
      if (cold.length > 3) {
        for (let i = 0; i < cold.length; i += 60) {
          const batch = cold.slice(i, i + 60)
          let promise
          const prepare = () => promise ??= window.pywebview.api.mod_brief_prefetch(batch.map(item => item.path_hash))
            .then(res => res?.status === 'success').catch(() => false)
          for (const item of batch) warm.set(item.path_hash, prepare)
        }
      }
      // Titles share the worker limit but never enter the brief journal or audit counters.
      titleRun = titles.begin(titleQueue)
      const titleBatches = titleRun?.batches.slice() || []
      const groups = [...languageJobs]
      let finishedGroups = 0, groupTotal = stages.reduce((n, stage) => n + stage.groups.length, 0), end = 0
      const startTime = Date.now()
      const hasWork = () => manual.length > 0 || next < end
      const recordResult = (item, target, response) => {
        const latest = asset(item)
        const save = data => {
          if (latest && target && target.local_version_id === latest.local_version_id && target.file_modify_time === latest.file_modify_time
              && target.brief_revision === latest.brief_revision) {
            publishBrief(latest, data)
          }
        }
        const data = response?.data
        if (data?.usage) {
          stats.value.tokens += Number(data.usage.tokens) || 0
          stats.value.estimated ||= !!data.usage.estimated
        }
        if (response?.status === 'success' && data?.state === 'ready') {
          save(data)
          completed.add(item.path_hash)
          done++
          if (!cooldown) delay = 5000
        } else if (response?.status === 'success' && data?.state === 'empty') {
          save(data)
          empty++
        } else {
          const code = response?.error_code || ''
          const reason = code.startsWith('AI.CONFIG.') ? 'config' : code === 'BRIEF.UNAVAILABLE' ? 'unavailable'
            : code === 'BRIEF.PROFILE' ? 'disconnected' : data?.failure_reason || 'request'
          failed++
          if (rechecks.has(item.path_hash) && (data?.retained || !data?.state)) {
            // Failed review attempts are retryable in this session. Never turn the
            // last good cached result into an unfinished brief or erase its tags.
            save({ ...target?.ai_brief, recheck_failed: true, failure_reason: reason,
              failure_http: data?.failure_http, failure_ms: data?.failure_ms })
          } else {
            // A new per-field checkpoint supersedes the entire old result. Transport errors
            // have no checkpoint, so leave the last displayed text and its flags in place.
            const base = data?.steps ? {} : target?.ai_brief
            save({ ...base, failure_http: undefined, failure_ms: undefined, ...data, state: 'partial', failure_reason: reason })
          }
          if (['config', 'auth', 'quota', 'model', 'disconnected'].includes(reason)) {
            pauseReason.value ||= reason
            wake?.()
          } else if (reason === 'rate_limit' && (queuedIds.value.size || stats.value.active > 1)) slowDown()
        }
      }
      async function process(group) {
        const keys = group.map(item => item.path_hash)
        const targets = group.map(asset)
        const valid = keys.filter((key, i) => canReadBrief(targets[i]))
        for (const key of keys) {
          queuedIds.value.delete(key)
          attemptedIds.value.add(key)
          lastRunIds.value.add(key)
          runningIds.value.add(key)
        }
        stats.value.active++
        try {
          const prepared = await warm.get(keys[0])?.()
          if (cooldown) await cooldown
          if (halted()) return
          const bridge = window.pywebview?.api
          const responses = new Map()
          try {
            if (!bridge?.mod_brief_analyze) {
              for (const key of valid) responses.set(key, {data:{failure_reason:'disconnected'}})
            } else if (valid.length > 1) {
              const res = await bridge.mod_brief_batch(valid, profile)
              for (const key of valid) {
                responses.set(key, res?.status !== 'success' ? res
                  : res.data?.[key] ? {status:'success',data:res.data[key]} : {error_code:'BRIEF.UNAVAILABLE'})
              }
            } else if (valid.length) {
              responses.set(valid[0], await bridge.mod_brief_analyze(valid[0], !!prepared, profile, rechecks.has(valid[0])))
            }
          } catch {
            for (const key of valid) responses.set(key, {data:{failure_reason:'request'}})
          }
          if (profile === profileId.value) {
            group.forEach((item, i) => recordResult(item, targets[i], responses.has(keys[i]) ? responses.get(keys[i]) : {error_code:'BRIEF.UNAVAILABLE'}))
            const settled = keys.filter(key => !pauseReason.value || completed.has(key))
            if (settled.length) await journal(profile, 'remove', settled.flatMap(key =>
              rechecks.has(key) ? [key, pendingKey(key)] : [key]))
          }
        } finally {
          stats.value.active--
          for (const key of keys) runningIds.value.delete(key)
          finishedGroups++
          Object.assign(stats.value, briefRunStats(Date.now()-startTime, finishedGroups, failed,
            done + empty + failed, groupTotal - finishedGroups))
          updateProgress()
        }
      }
      async function processLinks(job) {
        await job.saved
        if (halted()) return
        stats.value.active++
        try {
          const { usage, failure_reason: reason } = await language.review(profile, job.pairs, job.force)
          if (profile !== profileId.value) return
          stats.value.tokens += Number(usage?.tokens) || 0
          stats.value.estimated ||= !!usage?.estimated
          if (reason) {
            languageStats.value.failed += job.pairs.length
            if (['config','quota','auth','model','disconnected'].includes(reason)) {
              pauseReason.value ||= reason
              wake?.()
            } else if (reason === 'rate_limit' && hasWork()) slowDown()
            return
          }
          languageStats.value.done += job.pairs.length
          await journal(profile, 'remove', job.pairs.flatMap(id => [languageKey(id, true), languageKey(id, false)]))
        } finally { stats.value.active-- }
      }
      const workers = new Set()
      async function worker() {
        // Let in-flight requests finish when the user reduces concurrency.
        while (!halted() && hasWork() && workers.size <= stats.value.limit) {
          if (cooldown) { await cooldown; continue }
          const job = manual.shift() || groups[next++]
          if (job.pairs) {
            await processLinks(job)
          } else if (job.titles) {
            const current = titleRun
            await current.process(job.titles)
            if (current === titleRun && current.complete) {
              current.finish()
              titleRun = null
            }
          } else if (job.item) {
            await job.saved
            if (!halted()) await process([job.item])
          } else await process(job)
        }
      }
      function fillSlots() {
        while (!halted() && hasWork() && workers.size < stats.value.limit) {
          const job = worker().then(() => {
            workers.delete(job)
            // Several workers can retire together after a limit change.
            fillSlots()
          })
          workers.add(job)
        }
      }
      unwatchConcurrency = watch(concurrency, limit => {
        stats.value.limit = limit
        fillSlots()
      }, { immediate: true })
      enqueue = (item, explicit) => {
        const recheck = explicit && lookup(item).state === 'ready'
        // Full-run snapshots also include ready items skipped by the initial plan.
        if (before.has(item.path_hash)) {
          if (!recheck) return
          skipped = Math.max(0, skipped - 1)
        } else if (scope !== 'all') {
          before.set(item.path_hash, { ready: lookup(item).state === 'ready', revision: item.brief_revision })
        }
        if (recheck) rechecks.add(item.path_hash)
        queuedIds.value.add(item.path_hash)
        manual.push({item, saved: journal(profile, 'add', [pendingKey(item.path_hash)])})
        if (explicit) {
          const extras = batches(language.plan([item], true), true)
          for (const job of extras) manual.push({...job, saved:journal(profile, 'add', linkKeys([job]))})
          languageStats.value.total = plannedLinks.size
        }
        const extra = missingModTitles([item]).map(({path_hash, name}) => ({path_hash, name}))
        if (extra.length && window.pywebview?.api?.mod_title_translate) {
          if (titleRun) manual.push(...titleRun.split(extra))
          else {
            titleRun = titles.begin(extra)
            if (titleRun) manual.push(...titleRun.batches)
          }
        }
        groupTotal++
        total++
        updateProgress()
        fillSlots()
      }
      // Wait for workers added during a run as well as those present at the start.
      async function drain(until, stage) {
        end = until
        phase.value = stage
        do {
          fillSlots()
          await Promise.all(workers)
        } while (workers.size || (!halted() && hasWork()))
      }
      if (!stages.length && (languageJobs.length || titleBatches.length)) {
        groups.push(...titleBatches)
        await drain(groups.length, languageJobs.length ? 'language' : 'titles')
      }
      for (const stage of stages) {
        if (halted()) break
        for (const group of stage.groups) {
          groups.push(group)
          if (titleBatches.length) groups.push(titleBatches.shift())
        }
        if (stage === stages.at(-1)) groups.push(...titleBatches)
        await drain(groups.length, scope === 'single' ? '' : stage.phase)
      }
      enqueue = null
      phase.value = 'verify'
      if (profile !== profileId.value) return
      // Recount from disk, independently of worker counters and the displayed Mod objects.
      let after, verified = false
      try {
        const res = await window.pywebview?.api?.mod_brief_inventory?.(scope === 'all' ? null : [...before.keys()])
        if (res?.status === 'success' && res.data && typeof res.data === 'object') {
          after = new Map(Object.entries(res.data))
          verified = true
        }
      } catch { /* Disconnected bridge: clearly mark the view-only summary. */ }
      if (!verified) {
        after = briefSnapshot(inventory.value.filter(item => scope === 'all' || before.has(item.path_hash)), lookup)
      }
      audit.value = {
        ...compareBriefSnapshots(before, after, completed),
        previous, remaining: previous ? previousTranslations(inventory.value, lookup) : null,
        rechecks: rechecks.size, reviewed: [...rechecks].filter(key => completed.has(key)).length,
        verified, scope, failed, empty, done, unstarted: total - done - failed - empty,
      }
      const report = t('ui.brief.result', '完成 {done} · 未变 {skipped} · 无简介 {empty} · 未完成 {failed}', { done, skipped, empty, failed })
      const status = pauseReason.value ? t('ui.brief.paused', '任务已暂停') : stopping.value ? t('ui.brief.stopped', '已停止') : ''
      const message = [status, report].filter(Boolean).join(' · ')
      if (languageStats.value.failed) toast.warning(t('ui.localization.failed', '有 {n} 对汉化关联未完成，保留原结果，可继续上次任务。', {n:languageStats.value.failed}))
      if (failed || halted()) toast.warning(message)
      else toast.info(message)
    } catch {
      toast.error(t('ui.brief.error', '简介处理已中断，已保存的结果仍可使用。'))
    } finally {
      titleRun?.finish()
      unwatchConcurrency?.()
      enqueue = null
      wake?.()
      phase.value = ''
      queuedIds.value.clear()
      attemptedIds.value.clear()
      runningIds.value.clear()
      busy.value = false
      progress.value = ''
      await restoreQueue()
    }
  }
  return { busy, overview, libraryState, hydrateLibrary, fetchLinks, loadingLinks, audit, stats, languageStats, journalError, resumable, resumeCount, restoreQueue, discardQueue, stopping, pauseReason, cooling, runningIds, queuedIds, attemptedIds, phase, progress, selected, inventory, index, lookup, failures, run, review, stop, lastRunIds, canAppend }
})
