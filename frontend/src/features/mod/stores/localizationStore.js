import { computed, onScopeDispose, ref, shallowRef, watch } from 'vue'
import { defineStore } from 'pinia'
import { useProfileStore } from '../../profiles/profileStore'
import { useModStore } from './modStore'
import { buildCoverage, planLanguageReviews } from '../lib/localization'
import { normalizePackageId } from '../lib/modIdentity'

const api = () => window.pywebview?.api

export const useLocalizationStore = defineStore('modLocalization', () => {
  const mods = useModStore()
  const profiles = useProfileStore()
  const profile = computed(() => profiles.activeContext?.profile_id || profiles.currentProfileId)
  const snapshot = shallowRef(null)
  const loading = ref(false), error = ref(false)
  const activeHashes = computed(() => new Set(mods.activeIds.map(id => mods.takeModById(id)?.path_hash).filter(Boolean)))
  const coverage = computed(() => buildCoverage(snapshot.value, activeHashes.value))
  const reviewable = computed(() => new Map((snapshot.value?.links || [])
    .filter(link => link.source !== 'manual').map(link => [link.id, link])))
  const copies = computed(() => new Map(mods.getAvailableModInstances()
    .filter(m => m.path_hash && m.path && !m.disabled && !m.isMissing)
    .map(m => [m.path_hash, m])))
  const available = computed(() => new Set([...coverage.value.entries].filter(([id, row]) =>
    activeHashes.value.has(id) && Object.keys(row.gains || {}).some(hash => {
      const pack = copies.value.get(hash)
      return pack && !mods.isPackageActive(pack.package_id)
    })).map(([id]) => id)))
  const activeConditions = (ids, conditions) => {
    if (!conditions?.length) return ''
    const relevant = new Set(conditions)
    const dlc = relevant.has('ludeon.rimworld.*')
    return ids.map(normalizePackageId).filter(id => relevant.has(id) || (dlc && id.startsWith('ludeon.rimworld.'))).sort().join('|')
  }

  let revision = 0, timer, pending, deep = false
  function schedule(reset = false, rescan = false) {
    revision++
    deep = rescan || (!reset && deep)
    clearTimeout(timer)
    if (reset) snapshot.value = null
    error.value = false
    loading.value = !!(profile.value && mods.allModsMap.size && api()?.mod_localization_inventory)
    if (loading.value) timer = setTimeout(ensure, 240)
  }
  // One in-flight scan. Changes during a scan coalesce into a single update.
  async function refresh() {
    while (loading.value) {
      const tick = revision, id = profile.value, ids = [...mods.activeIds]
      try {
        const result = await api().mod_localization_inventory(id, ids, deep)
        if (tick !== revision || id !== profile.value) continue
        if (result?.status !== 'success' || !result.data?.assets || !Array.isArray(result.data.links)) {
          throw new Error('inventory')
        }
        const conditions = result.data.conditions
        if (activeConditions(ids, conditions) !== activeConditions(mods.activeIds, conditions)) continue
        snapshot.value = { ...result.data, conditionKey: activeConditions(ids, conditions) }
        error.value = false
      } catch {
        if (tick !== revision || id !== profile.value) continue
        error.value = true
        snapshot.value = null
      }
      deep = false
      loading.value = false
    }
  }
  function ensure() {
    clearTimeout(timer)
    if (!loading.value) return
    pending ||= refresh().finally(() => { pending = undefined })
    return pending
  }

  watch(profile, () => schedule(true))
  watch([() => mods.allModsMap, () => mods.allModsMap.size, () => profiles.activeContext?.game_version],
    () => schedule(!mods.allModsMap.size), { immediate: true })
  // Rules and local versions may change without replacing the full list.
  watch(() => [...mods.allModsMap.values()].flatMap(m => [m, m.coexist_workshop_variant])
    .filter(m => m?.path_hash && !m.isMissing)
    .map(m => [m.path_hash, m.file_modify_time, m.local_version_id, m.is_language_pack,
      ...(m.language_pack_owner_result?.owners || []).map(o => o.package_id + '/' + o.source_flags)].join(':')).join('|'),
    () => schedule())
  watch(() => activeConditions(mods.activeIds, snapshot.value?.conditions), (value, before) => {
    if (value !== before && snapshot.value && !loading.value && value !== snapshot.value.conditionKey) schedule()
  })
  onScopeDispose(() => { revision++; loading.value = false; clearTimeout(timer) })

  function plan(items, force) {
    if (!api()?.mod_localization_review) return []
    return planLanguageReviews(snapshot.value, new Set(items.map(item => item?.path_hash)), force)
  }
  async function missingKeys(hash, info) {
    const enabled = info.links.filter(link => activeHashes.value.has(link.pack)).map(link => link.pack)
    try {
      const response = await api()?.mod_localization_missing?.(profile.value, hash, enabled)
      if (response?.status === 'success' && Array.isArray(response.data) && response.data.length === info.missing) {
        return response.data
      }
    } catch { /* Fall back to the examples in the current snapshot. */ }
    return []
  }
  async function review(id, keys, force) {
    if (profile.value !== id) return { failure_reason: 'stale' }
    let result
    try { result = await api().mod_localization_review(id, keys, force) }
    catch { return { failure_reason: 'request' } }
    if (id !== profile.value || !snapshot.value) return { failure_reason: 'stale' }
    const data = result?.data
    if (result?.status !== 'success' || !keys.every(key => ['yes','no','unsure'].includes(data?.decisions?.[key]))) {
      return { failure_reason: data?.failure_reason || 'invalid', usage: data?.usage }
    }
    const changes = new Set(keys)
    const links = snapshot.value.links.map(link => changes.has(link.id)
      ? { ...link, decision: data.decisions[link.id] } : link)
    snapshot.value = { ...snapshot.value, links }
    return { usage: data.usage }
  }

  return { loading, error, coverage, activeHashes, available, copies, reviewable, ensure, plan, review, missingKeys,
    retry: (rescan = false) => schedule(false, rescan === true) }
})
