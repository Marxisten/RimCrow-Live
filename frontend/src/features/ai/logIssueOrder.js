import { normalizePackageId } from '../mod/lib/modIdentity.js'

const canonical = token => typeof token === 'string' ? normalizePackageId(token) : ''
const core = 'ludeon.rimworld'
const official = id => id === core || id.startsWith(core + '.')
const unavailable = mod => !mod?.path || mod.isMissing || mod.disabled

// The reply supplies constraints, never replacement tokens or a replacement list.
// Reject the entire proposal when any constraint cannot be checked.
export function planLogOrder(active, issue, resolve) {
  if (issue?.cause !== 'order' || !Array.isArray(issue.mods) ||
      !Array.isArray(issue.moves) || !issue.moves.length) return {error: 'empty'}
  const mentioned = new Set(issue.mods.map(mod => canonical(mod?.package_id)))
  const entries = new Map()
  let lastOfficial = core
  for (const [index, token] of active.entries()) {
    const id = canonical(token)
    if (!id || entries.has(id)) return {error: 'invalid'}
    entries.set(id, {token, from: index + 1})
    if (official(id)) lastOfficial = id
  }

  const prerequisites = new Map()
  for (const move of issue.moves) {
    const id = canonical(move?.package_id)
    const after = canonical(move?.after)
    if (!id || !after || !mentioned.has(id) || id === after) return {error: 'invalid'}
    if (!entries.has(id) || !entries.has(after)) return {error: 'missing'}
    const entry = entries.get(id)
    const mod = resolve(entry.token)
    const anchor = resolve(entries.get(after).token)
    if (unavailable(mod) || unavailable(anchor)) return {error: 'missing'}
    if (official(id) || ['core','dlc'].includes(mod.source) || mod.locked || mod.section || anchor.section)
      return {error: 'protected'}
    const required = after === core ? lastOfficial : after
    if (required !== after && unavailable(resolve(entries.get(required).token))) return {error: 'missing'}
    entry.name = mod.name || id
    if (!prerequisites.has(id)) prerequisites.set(id, new Set())
    prerequisites.get(id).add(required)
  }

  // Defer a named item only until all its anchors have appeared. Untouched tokens
  // stay in the same relative order, even when several moves form a chain.
  const waiting = new Map()
  const placed = new Set()
  const changes = []
  const ids = []
  for (const tokenId of entries.keys()) {
    const ready = [tokenId]
    for (const id of ready) {
      const remaining = prerequisites.get(id)
      if (remaining?.size) {
        for (const parent of remaining) {
          if (placed.has(parent)) remaining.delete(parent)
          else {
            if (!waiting.has(parent)) waiting.set(parent, [])
            waiting.get(parent).push(id)
          }
        }
        if (remaining.size) continue
      }
      const {token, name, from} = entries.get(id)
      placed.add(id)
      ids.push(token)
      if (name && from !== ids.length) changes.push({token, name, from, to: ids.length})
      for (const child of waiting.get(id) || []) {
        const pending = prerequisites.get(child)
        pending.delete(id)
        if (!pending.size) ready.push(child)
      }
    }
  }
  if (ids.length !== active.length) return {error: 'invalid'}
  return changes.length ? {ids, changes} : {error: 'done'}
}
