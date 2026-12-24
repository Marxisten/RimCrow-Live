import { normalizePackageId as pid } from './modIdentity.js'
import { isBuiltinManagedPackageId } from './packageScope.js'

// Only report dependencies satisfied before this edit and broken by this edit.
export function buildImpact(active, removing, getMod, version = '') {
  const mods = new Map()
  for (const token of active) {
    const mod = getMod(token)
    if (mod && !mod.isMissing && !mod.disabled) mods.set(pid(token), {token, mod})
  }
  const ids = new Set(removing.map(pid))
  const rows = []
  for (const [id, {token, mod}] of mods) {
    if (ids.has(id)) continue
    const lost = new Set()
    for (const dep of mod.rules?.dependencies ?? mod.dependencies_mods ?? []) {
      if (dep.effective === false) continue
      const versions = dep.version_requirement
      if (version && Array.isArray(versions) && versions.length && !versions.includes('all') && !versions.includes(version)) continue
      const options = [dep.target_id || dep.package_id || dep, ...(dep.alternatives || [])]
        .map(pid).filter(p => mods.has(p))
      if (options.length && options.every(p => ids.has(p))) {
        options.forEach(p => lost.add(mods.get(p).token))
      }
    }
    if (lost.size) rows.push({token, lost:[...lost], protected:isBuiltinManagedPackageId(id) || !!mod.has_package_conflict})
  }
  return rows
}
