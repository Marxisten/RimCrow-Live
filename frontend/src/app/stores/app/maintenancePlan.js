// Failure entries and unversioned tool installs cannot be permanently ignored.
export function maintenanceItem(kind, data) {
  const item = data.raw || data
  const id = [kind, item.source, data.id || item.workshop_id || item.repo_url || item.data_type || item.tool_id || item.name].join('|')
  const version = String(item.latest_version || item.online_time || item.remote_version || item.remote_signature ||
    item.remote_etag || item.remote_updated_at || item.remoteManifest || item.latestTime || '')
  return { id, kind, item, version, title:data.title || item.name || item.title || item.tool_id || item.data_type,
    detail:[data.meta?.[0] || item.source_label, item.message || data.description].filter(Boolean).join(' · '),
    status:kind==='check'?'failed':'ready', original:data }
}

export function affectsActive(row, active) {
  const x=row.item
  return active.some(m => Boolean(m) && (
    (x.pathHash && m.path_hash===x.pathHash) ||
    (x.package_id && String(m.package_id).toLowerCase()===x.package_id.toLowerCase()) ||
    (x.local_folder && String(m.path||'').split(/[\\/]/).filter(Boolean).pop()===x.local_folder) ||
    ((x.workshop_id || x.workshopId) && String(m.workshop_id)===String(x.workshop_id || x.workshopId))))
}

export function verifiedTargets(items,task) {
  const details=task?.metrics?.target_details || {}
  return items.filter(item=>details[String(item.workshopId || item.workshop_id || item.raw?.workshopId)]?.complete_reason==='installed')
}
export function maintenanceVersion(row) {
  return row.version && row.kind!=='check' ? JSON.stringify([row.id,row.version]) : ''
}
