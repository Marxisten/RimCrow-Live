import {normalizePackageId, normalizePackageToken} from './modIdentity.js'

// Only the saved endpoints are indexed. A-B plus A-C never implies B-C.
export function runtimeIndex(rows) {
  const result = new Map()
  for (const row of rows || []) {
    if (!row.report || !Number.isInteger(row.line)) continue
    if (![1,2].includes(row.members?.length)) continue
    const ids = row.members.map(m => normalizePackageId(m.pid))
    if (ids.some(id=>!id) || new Set(ids).size !== ids.length) continue
    for (const pid of ids) {
      if (!result.has(pid)) result.set(pid, [])
      result.get(pid).push(row)
    }
  }
  return result
}

function installed(mod) {
  return !!mod?.path && !mod.disabled && !mod.isMissing && !mod.has_package_conflict &&
    (!mod.state || mod.state==='present')
}

function changed(member,mod) {
  if (!installed(mod)) return false
  if (member.token?.endsWith('_steam') && mod.store!=='workshop') return true
  if (member.token?.endsWith('_local') && mod.store==='workshop') return true
  if (!member.stamp) return false
  const fields=['path_hash','version','file_modify_time','file_size','local_version_id']
  return fields.some((field,i) => String(member.stamp[i] || '') !== String(mod[field] || ''))
}

export function runtimeRows(index,selected,active,resolve) {
  const pid = normalizePackageId(selected?.package_id)
  const hits = index.get(pid)
  if (!hits?.length) return []
  const tokens = new Map()
  for (const token of active) {
    const key = normalizePackageId(token)
    tokens.set(key,tokens.has(key) ? null : normalizePackageToken(token))
  }
  const activeMod = id => tokens.get(id) ? resolve(tokens.get(id)) : null
  const self = activeMod(pid)
  const selectedActive = installed(selected) && installed(self) &&
    (selected.path_hash ? selected.path_hash===self.path_hash : selected.path===self.path)
  return hits.map(row => {
    const peer = row.members.find(m=>m.pid!==pid)
    const activePeer = peer ? activeMod(peer.pid) : null
    const enabled = peer ? installed(activePeer) : selectedActive
    const locate = !!peer && (enabled || installed(resolve(peer.pid)))
    const different = row.members.some(m=>changed(m,activeMod(m.pid)))
    const status = different && selectedActive && enabled ? 'changed' : row.status
    const history = !selectedActive || !enabled || !['matching','review'].includes(status)
    return {...row,peer,history,enabled,locate,status}
  }).sort((a,b)=>b.score-a.score || b.date-a.date || a.line-b.line)
}

// Invalidate late responses on every request, including profile switches and unmount.
export function runtimeRequest(commit) {
  let revision = 0
  return async (api,profile) => {
    const request = ++revision
    if (!profile || !api?.diagnosis_reports) return
    try {
      const res = await api.diagnosis_reports(profile,'runtime_issues',{})
      if (request!==revision || res?.status!=='success' || res.data?.profile!==profile) return
      commit(profile,res.data.rows || [])
    } catch {
      // Optional read-only hints must never block the rest of the details pane.
    }
  }
}
