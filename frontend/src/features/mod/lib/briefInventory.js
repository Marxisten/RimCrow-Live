import { stripPackageTokenSuffix } from './modIdentity.js'
import { isOfficialMod } from './packageScope.js'
import { buildWorkshopWebUrl } from '../../../shared/lib/steamUri.js'

export const canReadBrief = mod => !!mod?.path_hash && !!mod.path && !mod.disabled && !mod.isMissing && !isOfficialMod(mod)

// Count physical copies once. Old text is readable, but never satisfies a translation job.
export function previousTranslations(items, lookup) {
  const seen = new Set()
  const result = { titles: 0, briefs: 0, reused: 0 }
  for (const mod of items) {
    if (!canReadBrief(mod) || seen.has(mod.path_hash)) continue
    seen.add(mod.path_hash)
    const brief = lookup(mod)
    if (mod.previous_title_zh && !mod.title_zh) result.titles++
    if (brief?.previous_translation && !brief.translation) result.briefs++
    else if (brief?.updated && brief.state === 'ready' && brief.translation) result.reused++
  }
  return result
}

// The backend classifies the effective Steam/local text and verifies the saved revision.
export function needsRelationsOnly(mod, brief) {
  if (brief?.previous_translation && !brief.translation) return false
  return brief?.state === 'ready' || mod.brief_mode === 'relations'
    || (['partial', 'review'].includes(brief?.state) && !!brief.translation)
}

// Full inventory preflight is local. No account, Steam or model request is needed here.
export function planBriefRun(inputs, lookup, rechecks = new Set()) {
  const unique = new Map()
  for (const mod of inputs) {
    if (canReadBrief(mod)) unique.set(mod.path_hash, mod)
  }
  const relations = [], translations = []
  for (const mod of unique.values()) {
    const brief = lookup(mod)
    if (brief?.state === 'ready' && !brief.links_pending && !rechecks.has(mod.path_hash)) continue
    if (needsRelationsOnly(mod, brief)) relations.push(mod)
    else translations.push(mod)
  }
  // Prefer already available Steam metadata within each pass.
  const cachedFirst = items => [...items.filter(m => !m.brief_needs_steam), ...items.filter(m => m.brief_needs_steam)]
  const queue = [...cachedFirst(relations), ...cachedFirst(translations)]
  return { queue, cold: queue.filter(m => m.brief_needs_steam), skipped: unique.size - queue.length }
}

export function briefSnapshot(items, lookup) {
  const snapshot = new Map()
  for (const item of items) {
    if (!canReadBrief(item)) continue
    snapshot.set(item.path_hash, { ready: lookup(item).state === 'ready', revision: item.brief_revision })
  }
  return snapshot
}

export function compareBriefSnapshots(before, after, completed) {
  function counts(snapshot) {
    let ready = 0
    for (const row of snapshot.values()) if (row.ready) ready++
    return { total: snapshot.size, ready, pending: snapshot.size - ready }
  }
  let added = 0, removed = 0, changed = 0, mismatch = 0
  for (const key of after.keys()) if (!before.has(key)) added++
  for (const [key, previous] of before) {
    const current = after.get(key)
    if (!current) removed++
    else if (previous.revision && current.revision && previous.revision !== current.revision) changed++
    else if (current.ready !== (previous.ready || completed.has(key))) mismatch++
  }
  return {
    start: counts(before), end: counts(after), added, removed, changed, mismatch,
    matches: !added && !removed && !changed && !mismatch,
  }
}

const clean = value => String(value || '').normalize('NFKC').trim().toLowerCase().replace(/\s+/g, ' ')
const steamId = value => /^\d{6,20}$/.test(String(value || '')) ? String(value) : ''
const pageId = value => /^[1-9]\d{5,19}$/.test(String(value || '')) ? String(value) : ''
// Translator-confirmed alternate names are navigation hints only. Never add these to index.names.
const workshopAliases = new Map([
  ['魔界科技-灵能职业包', 'aranmaho.makai.psycast'],
])

function pageFromUrl(value) {
  if (!value) return ''
  const uri = String(value).trim()
  const steam = uri.match(/^steam:\/\/url\/CommunityFilePage\/(\d+)\/?$/i)
  if (steam) return pageId(steam[1])
  try {
    const url = new URL(uri)
    if (!/^https?:$/.test(url.protocol) || !/^(www\.)?steamcommunity\.com$/.test(url.host)
        || !/^\/(sharedfiles|workshop)\/filedetails\/?$/i.test(url.pathname)) return ''
    const ids = url.searchParams.getAll('id')
    return ids.length === 1 ? pageId(ids[0]) : ''
  } catch { return '' }
}

export function briefWorkshopTarget(row, cachedId) {
  const id = row.pageId || (row.workshopQuery && pageId(cachedId))
  if (id) return { url: buildWorkshopWebUrl(id), search: false }
  if (row.status !== 'missing' && row.status !== 'ambiguous') return null
  const url = new URL('https://steamcommunity.com/workshop/browse/?appid=294100')
  url.searchParams.set('searchtext', row.name)
  return { url: url.href, search: true }
}

function remember(index, key, pid) {
  if (key) index.set(key, index.has(key) && index.get(key) !== pid ? '' : pid)
}

// Index names once per inventory change. Never guess between same-name packages.
export function buildBriefIndex(items, disabledMods = []) {
  const ids = new Map(), names = new Map(), packages = new Map(), disabled = new Map()
  for (const mod of [...items, ...disabledMods]) {
    for (const item of [mod, mod?.coexist_workshop_variant]) {
      if (!item?.path || item.isMissing) continue
      const pid = stripPackageTokenSuffix(item.canonical_package_id || item.package_id)
      if (!pid) continue
      const wid = steamId(item.workshop_id)
      if (item.disabled) {
        if (!disabled.has(pid)) disabled.set(pid, [])
        disabled.get(pid).push({ wid, hash: item.path_hash })
      } else if (!packages.get(pid)) packages.set(pid, wid)
      remember(ids, wid, pid)
      for (const name of [item.name, item.display_name, item.alias_name]) remember(names, clean(name), pid)
    }
  }
  return { ids, names, packages, disabled }
}

export function resolveBriefTags(brief, index) {
  const seen = new Set()
  const rows = []
  const links = new Map((brief?.links?.items || []).map(entry => [steamId(entry.workshop_id), entry]))
  const linkNames = new Map()
  const mentionedPages = new Set()
  // Older briefs can have link labels in the source without an ID on the saved relation.
  const anchors = /\[url=["']?([^\]\s"']+)["']?\]([^\r\n]{1,300}?)\[\/url\]/gi
  for (const [, uri, title] of String(brief?.source_text || '').matchAll(anchors)) {
    const id = pageFromUrl(uri.replace(/&amp;/gi, '&'))
    if (id) remember(linkNames, clean(title), id)
  }
  for (const entry of [...links.values(), ...(brief?.links?.unresolved || [])]) {
    const id = pageId(entry.workshop_id)
    if (id) remember(linkNames, clean(entry.name), id)
  }
  for (const kind of ['conflicts', 'related', 'links']) {
    const entries = kind === 'links' ? [...links.values(), ...(brief.links?.unresolved || [])] : brief?.[kind]
    if (!Array.isArray(entries)) continue
    for (const raw of entries) {
      const item = typeof raw === 'string' ? {name: raw} : raw
      if (!item) continue
      const wid = steamId(item.workshop_id)
      const direct = stripPackageTokenSuffix(item.package_id)
      const named = clean(item.name)
      const byId = wid ? index.ids.get(wid) : undefined
      const byName = named ? index.names.get(named) : undefined
      // Only use titles when the author did not supply a stronger identifier.
      let ambiguous = wid ? byId === '' || !!(byId && direct && direct !== byId) : !direct && byName === ''
      const candidate = wid ? byId : direct || byName
      const pid = !ambiguous && candidate && (index.packages.has(candidate) || index.disabled?.has(candidate)) ? candidate : ''
      const disabled = (index.disabled?.get(pid) || []).filter(item => !wid || item.wid === wid)
      const installed = !!pid && index.packages.has(pid)
      if (!installed && disabled.length > 1) ambiguous = true
      const status = ambiguous ? 'ambiguous' : installed ? 'installed' : disabled.length ? 'disabled' : 'missing'
      const key = pid || wid || direct || named
      if (!key || seen.has(key) || (kind === 'links' && status === 'missing' && mentionedPages.has(wid))) continue
      seen.add(key)
      // Keep page selection separate from the proof needed for a local crosshair or status.
      const workshopId = wid || index.packages.get(pid) || disabled[0]?.wid || ''
      const linkedName = !direct && !pid ? linkNames.get(named) : undefined
      const alias = !direct && !pid && !ambiguous && linkedName === undefined
        ? workshopAliases.get(named.replace(/\s*-\s*/g, '-')) : ''
      const target = pageId(workshopId) || pageFromUrl(item.workshop_url) || pageFromUrl(item.steam_url)
        || pageFromUrl(item.url) || linkedName || (alias && pageId(index.packages.get(alias))) || ''
      const workshopQuery = !target && status === 'missing' && linkedName !== '' && !wid
        ? { name: item.name || direct, package_id: direct || alias || '' } : null
      if (target && kind !== 'links') mentionedPages.add(target)
      rows.push({
        kind, key, pid, status, name: links.get(wid)?.name || item.name || direct || 'Steam #' + wid,
        origin: links.get(target)?.source,
        relation: item.relation, condition: item.condition, evidence: item.evidence,
        workshop_id: workshopId, pageId: target, workshopQuery,
        disabledHash: status === 'disabled' ? disabled[0].hash : '',
        linkedId: wid,
      })
    }
  }
  return rows
}
