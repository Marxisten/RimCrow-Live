export function bundlePlan(id,target,workspace,mods,trash){
  const rows=new Map()
  const blocked=new Set([...trash,...mods.disabledMods].map(item=>String(item.workshop_id||'')).filter(Boolean))
  for(const item of [{...target,workshop_id:id},...(target.related?.dependencies||[])]){
    const wid=String(item.workshop_id||'').trim()
    const name=item.name||item.title||item.display_name||wid||'?'
    const key=wid||'?'+name
    if(rows.has(key))continue
    const valid=/^[1-9]\d{0,19}$/.test(wid) && item.item_type!=='collection' && (!item.appid||String(item.appid)==='294100')
    const state=!valid?'unknown':blocked.has(wid)?'blocked':workspace.installedAllIds.has(wid)||mods.hasInstalledWorkshopId(wid)?'installed':workspace.subscribedWorkshopIds.has(wid)?'waiting':'missing'
    rows.set(key,{key,id:wid,name,state})
  }
  return [...rows.values()]
}
