export function duration(value) {
  if (!Number.isFinite(value)) return '—'
  const n=Math.abs(value)
  if (n < 1000) return (n < 10 ? +n.toFixed(2) : Math.round(n))+' ms'
  if (n < 59995) return (n/1000).toFixed(2)+' s'
  const total=Math.round(n/1000), h=Math.floor(total/3600)
  const pad=k=>String(k).padStart(2,'0')
  return (h ? h+':' : '')+pad(Math.floor(total%3600/60))+':'+pad(total%60)
}

export function difference(a,b=0) {
  if (!Number.isFinite(a)||!Number.isFinite(b)) return '—'
  return (a>b?'+':a<b?'−':'')+duration(a-b)
}

export const flagKeys=['added','removed','source','changed','moved']
export const flags=row=>flagKeys.filter(k=>row[k])
export function rank(rows,filter,sort,desc,query) {
  const q=query.trim().toLowerCase()
  return rows.filter(row=>{
    if (filter==='time' && row.ms==null) return false
    if (filter==='changes' && !flags(row).length) return false
    if (filter==='issues' && !row.issues?.length) return false
    if (flagKeys.includes(filter) && !row[filter]) return false
    return !q || [row.owner,row.name,row.original,...(row.issues||[]).map(i=>i.key)]
      .some(value=>value?.toLowerCase().includes(q))
  }).sort((a,b)=>{
    const x=a[sort],y=b[sort]
    if (sort==='relevance') {
      return (Number(!!b.issues?.length)-Number(!!a.issues?.length)) || (Number(!!b.added)-Number(!!a.added)) ||
        ((a.index??Infinity)-(b.index??Infinity))
    }
    if (x==null || y==null) return x==null ? (y==null?0:1) : -1
    return (typeof x==='string' ? x.localeCompare(y,undefined,{numeric:true}) : x-y)*(desc?-1:1)
  })
}

export function topStages(rows=[]) {
  const totals=new Map()
  rows.forEach(s=>totals.set(s.name,(totals.get(s.name)||0)+s.ms))
  return Array.from(totals,([name,ms])=>({name,ms})).sort((a,b)=>b.ms-a.ms)
}

export function repeatDiff(current,previous) {
  return current?.key && current.key===previous?.key ? current.span_ms-previous.span_ms : null
}

export function series(history,current,row=null) {
  if (!current) return []
  return history.map((h,i)=>{
    const same=h.kind===current.kind && !!h.menu_ms===!!current.menu_ms && !!h.hooks===!!current.hooks
    const ms=row ? row.history_ms?.[i] : h.elapsed_ms
    return {...h,value:same && Number.isFinite(ms)?ms:null}
  }).reverse()
}

export function stamp(ms){
  if(!ms)return '—'
  const d=new Date(ms)
  const pad=n=>String(n).padStart(2,'0')
  return pad(d.getMonth()+1)+'/'+pad(d.getDate())+' '+pad(d.getHours())+':'+pad(d.getMinutes())
}


export function matchStartupMark(mod, index) {
  if (!mod || !mod.path_hash || mod.disabled || mod.isMissing) return null
  const id = String(mod.package_id || '').toLowerCase().replace(/_steam$/, '')
  const hit = index.get(id)
  if (!hit || !Number.isFinite(hit.ms)) return null
  const asset = [mod.path_hash, mod.version, mod.file_modify_time, mod.file_size, mod.local_version_id]
  return asset.every((v,k)=>String(v || '') === hit.asset[k]) ? hit : null
}
