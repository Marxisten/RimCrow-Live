import { needsRelationsOnly } from './briefInventory.js'

export function planBriefStages(queue, lookup, active, allowBatch) {
  const stages = new Map(['risk', 'relations', 'active', 'translate'].map(phase => [phase, {phase, groups: []}]))
  const batches = new Map()
  for (const item of queue) {
    const brief = lookup(item)
    const enabled = active.has(item.path_hash)
    const risk = item.brief_risk || item.incompatible_mods?.length || item.rules?.incompatible?.length
    const review = needsRelationsOnly(item, brief)
    const phase = enabled && risk ? 'risk' : review ? 'relations' : enabled ? 'active' : 'translate'
    const groups = stages.get(phase).groups
    // A just-finished short item can retain its original short flag until the next scan.
    // Explicit reviews must use the per-item endpoint, including its full link context.
    if (allowBatch && item.brief_short && !item.brief_needs_steam && !risk && !['partial', 'ready'].includes(brief?.state)) {
      let batch = batches.get(phase)
      if (!batch || batch.length === 4) {
        batch = []
        batches.set(phase, batch)
        groups.push(batch)
      }
      batch.push(item)
    } else groups.push([item])
  }
  return [...stages.values()].filter(stage => stage.groups.length)
}

export function briefRunStats(elapsedMs, groupsFinished, failed, itemsFinished, groupsLeft) {
  return {
    eta: groupsFinished ? Math.ceil(elapsedMs * groupsLeft / groupsFinished / 1000) : null,
    rate: itemsFinished ? Math.round(1000 * failed / itemsFinished) / 10 : 0,
  }
}
