export function aliasPatch(row,current) {
  if(!row?.package_id || !current) return null
  const before={}, patch={}
  for(const field of ['alias_name','notes']){
    const next=String(row[field]||'').trim()
    const prev=String(current[field]||'').trim()
    if(!next || next===prev || (prev && !row.overwrite)) continue
    before[field]=prev
    patch[field]=next
  }
  return Object.keys(patch).length ? {mod_id:row.package_id, before, overwrite:!!row.overwrite,...patch} : null
}
export const needsGeneration=row=>!String(row.alias_name||'').trim() && !String(row.notes||'').trim()
