import {normalizePackageId as pid} from '../mod/lib/modIdentity.js'

// Selected packages get their position from the backup. Unselected entries keep
// their order and source, including extras which never appeared in the backup.
export function restorePlan(live, backup, selected) {
  const wanted = new Set(selected.map(pid))
  const order = new Map(backup.map((token,i)=>[pid(token),i]))
  const result = live.filter(token=>!wanted.has(pid(token)))
  let cursor=0
  for(const [key,i] of order){
    if(!wanted.has(key))continue
    let at=result.findIndex((id,j)=>j>=cursor && order.get(pid(id))>i)
    if(at===-1){
      at=result.length
      for(let j=result.length-1;j>=cursor;j--){
        if(order.get(pid(result[j]))<i){at=j+1;break}
      }
    }
    result.splice(at,0,backup[i])
    cursor=at+1
  }
  return result
}
