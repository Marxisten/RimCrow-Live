// A link describes two physical copies. Effective coverage depends on the current draft.
export function joined(link) {
  return link.source === 'manual' || link.decision === 'yes'
    || (!link.decision && link.source === 'script')
}

export function buildCoverage(snapshot, active) {
  const entries = new Map(), missing = new Set(), partial = new Set(), unknown = new Set()
  for (const [key, meta] of Object.entries(snapshot?.assets || {})) {
    entries.set(key, { ...meta, links: [], status: meta.pack ? 'pack' : 'unknown' })
  }
  for (const link of snapshot?.links || []) {
    if (!entries.has(link.owner) || !entries.has(link.pack)) continue
    entries.get(link.owner).links.push(link)
    entries.get(link.pack).links.push(link)
  }
  for (const [key, info] of entries) {
    if (info.pack) continue
    const enabled = new Set(info.links.filter(link => active.has(link.pack) && joined(link))
      .map(link => link.pack))
    const uncovered = (info.groups || []).filter(group => !group.packs.some(id => enabled.has(id)))
    info.gains = Object.fromEntries(info.links.filter(link => !active.has(link.pack) && joined(link))
      .map(({pack}) => [pack, uncovered.reduce((n, group) => n + (group.packs.includes(pack) ? group.count : 0), 0)])
      .filter(([, count]) => count > 0))
    info.missing = uncovered.reduce((n, group) => n + group.count, 0)
    info.examples = uncovered.flatMap(group => group.examples).slice(0, 5)
    info.translated = info.total - info.missing
    info.incomplete ||= [...enabled].some(id => entries.get(id)?.incomplete)
    const chinese = info.has_zh || [...enabled].some(id => entries.get(id)?.has_zh)
    if (!info.incomplete && info.total) {
      info.status = !info.missing ? 'covered' : info.translated || chinese ? 'partial' : 'missing'
    } else if (!info.incomplete && chinese) {
      info.status = 'detected'
    }
    if (!active.has(key)) continue
    if (info.status === 'missing') missing.add(key)
    if (info.status === 'partial') partial.add(key)
    if (info.status === 'unknown') unknown.add(key)
  }
  return { entries, missing, partial, unknown }
}

// Full runs only spend tokens on new, ambiguous evidence. Single and selected explicitly recheck.
export function planLanguageReviews(snapshot, targets, manual) {
  return (snapshot?.links || []).filter(link =>
    link.source !== 'manual' && (targets.has(link.owner) || targets.has(link.pack))
      && (manual || (link.source === 'candidate' && !link.decision))).map(link => link.id)
}
