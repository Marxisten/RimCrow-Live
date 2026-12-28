import { isSteamPackageToken, normalizePackageId, normalizePackageToken } from './modIdentity.js'
import { isBuiltinManagedPackageId, isOfficialMod } from './packageScope.js'

const usable = mod => !!mod?.path && !mod.isMissing && !mod.disabled && !mod.has_package_conflict &&
  (!mod.state || mod.state === 'present')
const pathKey = path => String(path).replaceAll('\\', '/').replace(/\/+$/, '').toLowerCase()

// Only use the pair established by inventory arbitration. A name, Workshop ID or
// archived local version alone does not establish a switchable installation.
export function sourceKind(mod, pid) {
  if (!usable(mod) || isBuiltinManagedPackageId(pid) || isOfficialMod(mod)) return 'skipped'
  const steam = mod.coexist_workshop_variant
  if (!steam) return mod.store === 'workshop' ? 'onlineOnly' : 'localOnly'
  if (!usable(steam) || mod.store === 'workshop' || (steam.store && steam.store !== 'workshop') ||
      (steam.package_id && normalizePackageId(steam.package_id) !== pid) ||
      pathKey(mod.path) === pathKey(steam.path) || isOfficialMod(steam)) return 'skipped'
  return 'pair'
}

// Group targets by the actual token in the list, not the first selected row.
export function planSources(tokens, inventory) {
  const plan = { total:0, toLocal:[], toSteam:[], swap:[], onlineOnly:0, localOnly:0, skipped:0 }
  const seen = new Set()
  for (const id of tokens) {
    const token = normalizePackageToken(id)
    const pid = normalizePackageId(token)
    if (!pid || seen.has(pid)) continue
    seen.add(pid)
    plan.total++
    const mod = inventory.get(pid)
    const kind = mod?.version_lock ? 'skipped' : sourceKind(mod, pid)
    if (kind === 'pair') {
      plan.swap.push(token)
      if (isSteamPackageToken(token)) plan.toLocal.push(token)
      else plan.toSteam.push(token)
    } else {
      plan[kind]++
    }
  }
  return plan
}
