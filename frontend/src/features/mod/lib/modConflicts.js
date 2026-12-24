import { buildBriefIndex } from './briefInventory.js'
import { extractWorkshopId, isSteamPackageToken, normalizePackageId, normalizePackageToken } from './modIdentity.js'
import { isBuiltinManagedPackageId, isOfficialMod } from './packageScope.js'
import { normalizeVersion } from './versioning.js'

const list = value => Array.isArray(value) ? value : []
const clean = value => String(value || '').normalize('NFKC').trim().toLowerCase().replace(/\s+/g, ' ')
const priority = ['declared', 'dependency', 'potential', 'avoided', 'unresolved']

function participant(mod, active) {
  const pid = normalizePackageId(mod.canonical_package_id || mod.package_id)
  const token = normalizePackageToken(mod.active_package_token || mod.package_id)
  const steam = mod.store === 'workshop' || isSteamPackageToken(token)
  const selected = active.get(pid)
  // A lone workshop install uses the bare token. With coexisting copies only the selected asset is active.
  const enabled = selected && (selected === token || (isSteamPackageToken(selected) ? steam : !steam))
  return {
    pid, token: enabled ? selected : token, steam, assetId: mod.path_hash || mod.path,
    localVersion: mod.local_version_id, aliases: [mod.name, mod.display_name],
    name: mod.alias_name || mod.display_name || mod.name || pid,
    workshopId: extractWorkshopId(mod.workshop_id) || extractWorkshopId(mod.url),
    status: mod.disabled ? 'disabled' : enabled ? 'active' : 'inactive',
    protected: isOfficialMod(mod) || isBuiltinManagedPackageId(pid),
  }
}

function absent(pid, item = {}, status = 'missing') {
  const workshopId = extractWorkshopId(item.workshop_id) || extractWorkshopId(item.workshop_url)
  return { pid, name: item.display_name || item.name || pid || ('Steam #' + workshopId), workshopId, status }
}

// Check again after the confirmation dialog. The game or the chosen copy can change in the meantime.
export function canDeactivate(mods, target) {
  if (mods.activeLocked || target?.status !== 'active' || target.protected || !mods.activeIds.includes(target.token)) return false
  const current = mods.takeModById(target.token)
  return !!current?.path && !current.disabled && !current.isMissing && !isOfficialMod(current)
    && !isBuiltinManagedPackageId(target.pid) && (current.path_hash || current.path) === target.assetId
    && current.local_version_id === target.localVersion
}

// Declarations carry names, URLs and version constraints. Also keep effective external rules with their own source.
function relations(mod, dependency, version) {
  const raw = dependency ? mod.dependencies_mods : mod.incompatible_mods
  const rules = dependency ? mod.rules?.dependencies : mod.rules?.incompatible
  const result = []
  const native = new Set()
  for (const entry of [...list(raw), ...list(rules)]) {
    const item = typeof entry === 'string' ? { package_id: entry } : entry
    const pid = normalizePackageId(item?.target_id || item?.package_id)
    if (!pid || item.effective === false) continue
    const versions = list(item.version_requirement)
    if (version && versions.length && !versions.includes('all') && !versions.includes(version)) continue
    const external = item.target_id && item.source?.type && item.source.type !== 'native'
    if (!external && native.has(pid)) continue
    if (!external) native.add(pid)
    const alternatives = list(item.alternatives).map(normalizePackageId).filter(Boolean)
    const field = dependency ? 'modDependencies' : 'incompatibleWith'
    result.push({
      pid, item, alternatives, source: external ? 'rule' : 'native',
      sourceName: item.source?.name || '',
      text: [field + ' → ' + [pid, ...alternatives].join(' | '), item.source?.detail?.comment].filter(Boolean).join('\n'),
    })
  }
  return result
}

// Used by the active list without loading AI, logs or the full conflict inventory.
export function declaredIncompatibilities(mod, version) {
  return relations(mod, false, normalizeVersion(version))
}

function briefExcerpt(brief, item) {
  if (typeof item.evidence === 'string' && item.evidence.trim()) {
    return [item.condition, item.evidence.trim()].filter(Boolean).join('\n')
  }
  const text = String(brief.source_text || '')
  const lower = text.toLowerCase()
  for (const key of [item.name, item.package_id, item.workshop_id]) {
    if (!key) continue
    const start = lower.indexOf(String(key).toLowerCase())
    if (start < 0) continue
    const left = Math.max(0, start - 100)
    const right = start + String(key).length + 120
    return (left ? '…' : '') + text.slice(left, right).trim() + (right < text.length ? '…' : '')
  }
  return ''
}

function searchable(row) {
  const { mods, evidence = [], log } = row
  row.sources = log ? [log.match] : [...new Set(evidence.map(e => e.source))]
  row.search = clean([
    ...mods.flatMap(m => [m.name, m.pid, m.workshopId, ...(m.aliases || [])]),
    ...evidence.flatMap(e => [e.sourceName, e.mention, e.text]),
    ...(log ? [log.filename + ':' + log.line, log.message, log.detail] : []),
  ].join(' '))
  return row
}

export function buildModConflicts({
  instances, activeIds, disabledMods = [], version = '', lookup = mod => mod.ai_brief, index = buildBriefIndex(instances),
}) {
  const active = new Map(activeIds.map(id => [normalizePackageId(id), normalizePackageToken(id)]))
  const byPid = new Map()
  const byWorkshop = new Map()
  const available = new Map()
  let activeCount = 0, briefCount = 0
  for (const mod of [...instances, ...disabledMods]) {
    if (!mod?.path || mod.isMissing) continue
    const info = participant(mod, active)
    if (!info.pid) continue
    if (!byPid.has(info.pid) || info.status === 'active') byPid.set(info.pid, info)
    if (mod.disabled || available.has(info.token)) continue
    if (info.workshopId && (!byWorkshop.has(info.workshopId) || info.status === 'active')) byWorkshop.set(info.workshopId, info)
    if (info.status === 'active') activeCount++
    available.set(info.token, { mod, info })
  }

  const groups = new Map()
  function add(owner, target, evidence, dependencyId) {
    if (owner.pid === target.pid) return
    const targetKey = target.token || [target.pid, target.workshopId, clean(target.name)]
    const id = dependencyId
      ? JSON.stringify(['dep', owner.token, dependencyId])
      : JSON.stringify(target.token ? [owner.token, targetKey].sort() : [owner.token, targetKey])
    let category
    if (dependencyId) category = 'dependency'
    else if (!target.token) category = 'unresolved'
    else if (owner.status !== 'active' || target.status !== 'active') category = 'avoided'
    else category = evidence.source === 'brief' ? 'potential' : 'declared'

    const row = groups.get(id) || { id, mods: [owner, target], category, evidence: [] }
    if (category === 'declared') row.category = category
    row.evidence.push({ owner, ...evidence })
    groups.set(id, row)
  }

  const gameVersion = normalizeVersion(version)
  for (const { mod, info } of available.values()) {
    for (const dependency of [false, true]) {
      if (dependency && info.status !== 'active') continue
      for (const relation of relations(mod, dependency, gameVersion)) {
        const { pid, item, alternatives, source, sourceName, text } = relation
        let target = byPid.get(pid)
        if (dependency) {
          const choices = [target, ...alternatives.map(id => byPid.get(id))].filter(Boolean)
          if (choices.some(m => m.status === 'active')) continue
          target = choices.find(m => m.status === 'inactive') || choices[0]
        }
        add(info, target || absent(pid, item), { source, sourceName, text }, dependency && pid)
      }
    }

    const brief = lookup(mod)
    if (!brief || brief.steps?.conflicts === false || ['new', 'updated', 'empty'].includes(brief.state)) continue
    if (Array.isArray(brief.conflicts)) briefCount++
    for (const raw of list(brief.conflicts)) {
      const item = typeof raw === 'string' ? { name: raw } : raw
      const name = clean(item?.name)
      const wid = extractWorkshopId(item?.workshop_id)
      const direct = normalizePackageId(item?.package_id)
      if (!wid && !direct && !name) continue
      // Do not use a title as a substitute for an unknown explicit ID or choose among identical names.
      const pid = wid ? index.ids.get(wid) : direct || index.names.get(name)
      const target = pid && (!direct || pid === direct) && (wid ? byWorkshop.get(wid) : byPid.get(pid))
      add(info, target || absent(direct, item, 'unresolved'), {
        source: 'brief', sourceName: brief.source, mention: item.name || direct || wid, text: briefExcerpt(brief, item),
      })
    }
  }
  const rows = [...groups.values()].map(searchable)
  rows.sort((a, b) => priority.indexOf(a.category) - priority.indexOf(b.category))
  return { rows, byPid, activeCount, availableCount: available.size, briefCount }
}

// A log entry is a historical clue, never another vote for a present-day conflict.
export function buildLogConflicts(data, byPid) {
  const priority = row => row.category === 'conflict' && row.log.match === 'explicit' ? 0
    : row.log.match === 'explicit' ? 1 : row.log.match === 'stack' ? 2 : row.category === 'keybinding' ? 4 : 3
  return list(data?.rows).map((entry, i) => {
    const pids = new Set(list(entry.pids).map(normalizePackageId).filter(Boolean))
    return searchable({
      id: [data.filename, entry.line, i].join(':'), category: entry.kind,
      mods: [...pids].map(pid => byPid.get(pid) || absent(pid)),
      log: { ...entry, filename: data.filename },
    })
  }).sort((a, b) => priority(a) - priority(b))
}

export function filterConflicts(rows, { category = '', source = '', query = '' }) {
  const words = clean(query).split(' ')
  return rows.filter(row => (!category || row.category === category)
    && (!source || row.sources.includes(source)) && words.every(word => row.search.includes(word)))
}
