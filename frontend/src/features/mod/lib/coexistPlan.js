import { normalizePackageId } from './modIdentity.js'
import { sourceKind } from './sourcePlan.js'

// The selected row can be a Steam projection. Always decide against the
// canonical inventory entry so selecting either side of a pair is equivalent.
export function planCoexistence(rows, inventory, disabled = new Map(), store = 'workshop') {
  const selection = Array.isArray(rows) ? rows : []
  const seen = new Set()
  const create = new Set()
  const update = new Set()
  let existingCount = 0
  let sameCount = 0
  let lockedCount = 0
  for (const row of selection) {
    const id = normalizePackageId(row?.canonical_package_id || row?.package_id)
    if (!id || seen.has(id) || row.disabled || row.isMissing || row.has_package_conflict) continue
    const mod = inventory.get(id)
    if (!mod) continue
    seen.add(id)
    if (mod.version_lock || row.version_lock) {
      if (mod.coexist_workshop_variant) existingCount++
      lockedCount++
      continue
    }
    const kind = sourceKind(mod, id)
    if (kind === 'skipped' || disabled.has(id + '_local')) continue
    if (store === 'self') {
      if (row.store === 'self' && row.path_hash && !row.is_coexistence) create.add(row.path_hash)
      continue
    }
    if (store !== 'workshop') continue
    if (kind === 'pair') {
      existingCount++
      const steam = mod.coexist_workshop_variant
      if (!steam.path_hash || mod.store !== 'local') continue
      const version = String(mod.version || '').trim()
      if (version && version === String(steam.version || '').trim()) {
        sameCount++
        continue
      }
      update.add(steam.path_hash)
    } else if (kind === 'onlineOnly' && !mod.is_coexistence && !row.is_coexistence && mod.path_hash) {
      create.add(mod.path_hash)
    }
  }
  return {
    pathHashes: [...create], updateHashes: [...update], existingCount, sameCount, lockedCount,
    createCount: create.size, skippedCount: selection.length - create.size,
    updateSkippedCount: selection.length - update.size,
  }
}
