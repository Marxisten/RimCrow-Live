import { normalizePackageId as pid, normalizePackageToken } from '../../mod/lib/modIdentity.js'
import { isOfficialPackageId } from '../../mod/lib/packageScope.js'

const index = tokens => new Map(tokens.map((token, i) => [pid(token), { token, position: i + 1 }]))
const same = (a, b) => a.length === b.length && a.every((v, i) => v === b[i])

// Only the backend's validated inventory, never raw Workshop child IDs, can enter this plan.
export function planCollection(active, report, mode = 'intersection', usable) {
  const before = [...active]
  const old = index(before)
  const skipped = [...(report.skipped || [])]
  const members = new Map()
  for (const raw of report.package_ids || []) {
    const token = normalizePackageToken(raw)
    const id = pid(token)
    const existing = old.get(id)
    let reason = ''
    if (!id || isOfficialPackageId(id)) reason = 'invalid'
    else if (members.has(id)) reason = 'duplicate'
    else if (!usable(token) || (existing && mode !== 'replace' && !usable(existing.token))) reason = 'unavailable'
    else if (!existing && mode === 'intersection') reason = 'inactive'
    if (reason) skipped.push({ token, reason })
    else members.set(id, mode === 'replace' ? token : existing?.token || token)
  }
  const ordered = [...members.values()]
  let next = before.slice()
  if (ordered.length && mode === 'replace') {
    next = [...before.filter(isOfficialPackageId), ...ordered]
  } else if (ordered.length) {
    let cursor = 0
    next = before.map(token => members.has(pid(token)) ? ordered[cursor++] : token)
    if (mode === 'merge') next.push(...ordered.slice(cursor))
  }
  const plan = { before, next, changed: !same(before, next), skipped,
    added: [], removed: [], moved: [], switched: [], kept: [] }
  const after = index(next)
  for (const [id, row] of after) {
    const previous = old.get(id)
    const kind = !previous ? 'added' : previous.token !== row.token ? 'switched'
      : previous.position !== row.position ? 'moved' : 'kept'
    plan[kind].push({token: row.token, oldToken: previous?.token, from: previous?.position, to: row.position})
  }
  for (const [id, row] of old) if (!after.has(id)) plan.removed.push({ token: row.token, from: row.position })
  return plan
}

export async function applyCollectionPlan(mods, plan, label) {
  if (!plan.changed || !mods.allowActiveEdit() || !same(plan.before, mods.activeIds)) return false
  return mods.runListHistoryTransaction({ type:'apply-collection-order', label }, () => {
    mods.setListIds('active', plan.next)
    // A pure reorder must not rebuild inactive or temporary lists from the last saved version.
    if (plan.added.length || plan.removed.length) {
      const inUse = new Set(plan.next.map(pid))
      const temp = mods.tempIds.filter(token => !inUse.has(pid(token)))
      for (const token of temp) inUse.add(pid(token))
      const returned = plan.removed.map(row => row.token).filter(token => mods.hasRealModById(token))
      const inactive = [...returned, ...mods.inactiveIds].filter(token => {
        if (inUse.has(pid(token))) return false
        inUse.add(pid(token))
        return true
      })
      mods.setListIds('temp', temp)
      mods.setListIds('inactive', inactive)
    }
    return true
  })
}
