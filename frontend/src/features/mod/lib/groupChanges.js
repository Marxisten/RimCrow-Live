import { normalizePackageId as pid } from './modIdentity.js'

// Groups store package IDs only. Use each current list's actual token, including its source suffix.
export function groupChanges(mods, ids) {
  const tokens = list => new Map(list.map(token => [pid(token), token]))
  const active = tokens(mods.activeIds)
  const inactive = tokens(mods.inactiveIds)
  const temporary = tokens(mods.tempIds)
  const plan = { enable: [], disable: [], temporary: 0, unavailable: 0 }
  for (const key of new Set(ids.map(pid).filter(Boolean))) {
    if (active.has(key)) plan.disable.push(active.get(key))
    else if (temporary.has(key)) plan.temporary++
    else if (inactive.has(key) && mods.hasRealModById(inactive.get(key))) plan.enable.push(inactive.get(key))
    else plan.unavailable++
  }
  return plan
}
