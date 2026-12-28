import { normalizePackageId, isSteamPackageToken } from './modIdentity.js'
import { listModTitle } from './modTitles.js'
import { sourceKind } from './sourcePlan.js'

export function lockRows(tokens, inventory, chinese) {
  const rows=[]
  for (const [index,token] of tokens.entries()) {
    const id=normalizePackageId(token)
    const root=inventory.get(id)
    if (!root || root.store==='self' || root.has_package_conflict) continue
    const pin=root.version_lock
    if (!pin && (sourceKind(root,id)==='skipped' || !['local','workshop'].includes(root.store))) continue
    const local=root.store==='local'? root : null
    const remote=root.store==='workshop'?root:root.coexist_workshop_variant
    const online=!pin && (isSteamPackageToken(token)||root.store==='workshop')
    const active=(online?remote:local)||root
    const name=listModTitle(active===root ? root : {...root,...active,title_zh:active.title_zh||root.title_zh},chinese)||root.name||id
    rows.push({id,position:index+1,online,pin,local,remote,name,
      search:[id,name,root.name,root.title_zh,root.previous_title_zh,remote?.name,remote?.title_zh,remote?.workshop_id].filter(Boolean).join(' ').toLowerCase(),
      changed:!!(pin?.missing||pin?.update||(!pin&&root.coexist_sync_state==='outdated'))})
  }
  return rows
}

export function lockTargets(rows,action) {
  return rows.filter(({pin,remote})=>{
    if (action==='lock') return !pin
    if (!pin) return false
    if (action==='steam') return !!remote
    if (action==='update') return !!remote && !pin.missing
    if (action==='restore') return !!pin.stable && pin.stable!==pin.digest
    if (action==='rollback') return !!pin.previous && pin.previous!==pin.digest
    return true
  }).map(row=>row.id)
}

export function narrowRows(rows,filter,query) {
  const q=query.trim().toLowerCase()
  return rows.filter(row=>(
    filter==='all'||(filter==='locked'&&row.pin)||(filter==='open'&&!row.pin)||
    (filter==='update'&&row.changed)||(filter==='previous'&&row.pin?.previous)
  ) && (!q||row.search.includes(q)||'#'+row.position===q))
}

export const previewChoices=items=>items.filter(i=>i.eligible&&!i.missing?.length&&!i.overlap?.length).map(i=>i.id)
