import { normalizePackageId as pid } from '../mod/lib/modIdentity.js'

// Compare the relative rank among common packages, not offsets caused by inserts/deletes.
export function compareOrders(before, after) {
  const index = list => new Map(list.map((token,i)=>[pid(token), {token, pos:i+1}]))
  const a = index(before), b = index(after)
  const common = [...a.keys()].filter(id=>b.has(id))
  const rank = new Map(common.map((id,i)=>[id,i]))
  const changes = []
  let i = 0
  for (const [id, entry] of b) {
    const old = a.get(id)
    if (!old) changes.push({...entry, kind:'add'})
    else {
      const moved = rank.get(id) !== i++
      if (old.token !== entry.token || moved) changes.push({...entry, old, kind:old.token !== entry.token?'source':'move'})
    }
  }
  for (const [id, old] of a) if (!b.has(id)) changes.push({token:old.token,old,kind:'remove'})
  return changes
}
