export const routingKeys=['proxy','use_proxy_on_steamcmd','use_proxy_on_ai','steam_download_tunnel']
export const mirrorKeys=['github_mirror_id','github_mirrors','github_dynamic_mirrors_enabled']
export const routeSecret=k=>k==='network.proxy.username'||k==='network.proxy.password'
export function routingPatch(payload){
  const scoped={}
  for(const key of mirrorKeys) if(Object.hasOwn(payload,key)) scoped[key]=payload[key]
  if(payload.network) scoped.network=Object.fromEntries(routingKeys.filter(k=>Object.hasOwn(payload.network,k)).map(k=>[k,payload.network[k]]))
  const cleared=(payload._clear_secret_keys||[]).filter(routeSecret)
  const keys=Object.keys(scoped)
  if(cleared.length) scoped._clear_secret_keys=cleared
  return {...scoped,_changed_keys:keys}
}
