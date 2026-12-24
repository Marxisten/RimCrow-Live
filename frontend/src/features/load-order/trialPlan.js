import { buildImpact } from '../mod/lib/dependencyImpact.js'
import { normalizePackageId as pid } from '../mod/lib/modIdentity.js'
import { isBuiltinManagedPackageId } from '../mod/lib/packageScope.js'

// Retain a requirement if any remaining owner would lose its last provider.
// Re-evaluate until no linked block or transitive requirement gets split.
export function trialPlan(active, chosen, get, chain, version) {
  const selected=new Set(chosen), remove=new Set(), protectedIds=new Map()
  const byId=new Map(active.map(t=>[pid(t),t]))
  function protect(t,reason) {
    remove.delete(t)
    protectedIds.set(t,reason)
  }
  for (const t of active) {
    if (!selected.has(t)) continue
    const m=get(t)
    if (isBuiltinManagedPackageId(t) || m?.source==='core' || m?.source==='dlc' || !m || m.isMissing || m.has_package_conflict) protect(t,'protected')
    else remove.add(t)
  }
  let size
  do {
    size=remove.size
    for (const t of remove) {
      if ((chain(t)||[]).some(id=>byId.has(pid(id)) && !remove.has(byId.get(pid(id))))) protect(t,'linked')
    }
    for (const row of buildImpact(active,[...remove],get,version)) {
      for (const t of row.lost) if (remove.has(t)) protect(t,row.token)
    }
  } while (size!==remove.size)
  return {ids:active.filter(t=>!remove.has(t)),remove:[...remove],protectedIds}
}
