// The denominator is Dubs' sampled root for the current page, not the whole
// render interval for Tick or Update. One Tick can share a render with other Ticks.
export function frameList(blocks = []) {
  const out = []
  let click = '', until = 0, prev = 0
  for (const block of blocks) {
    for (const [at, root, cycle, pressed, values] of block.frames) {
      if (pressed) {
        click = pressed
        until = at + 500
      } else if (at > until && !(prev < until && at - root/1000 <= until)) {
        click = ''
      }
      out.push({at,root,cycle,pressed,click,values,entries:block.entries,area:block.area})
      prev = at
    }
  }
  return out
}

export const ms = us => (Number(us || 0)/1000).toFixed(us >= 100000 ? 1 : us >= 10000 ? 2 : 3)
export function clock(at) {
  if (!at) return '—'
  const d = new Date(at)
  return [d.getHours(),d.getMinutes(),d.getSeconds()].map(n=>String(n).padStart(2,'0')).join(':') + '.' + String(d.getMilliseconds()).padStart(3,'0')
}
export function sessionTime(id) {
  if (!id) return ''
  return new Date(Date.UTC(+id.slice(0,4),+id.slice(4,6)-1,+id.slice(6,8),+id.slice(8,10),+id.slice(10,12),+id.slice(12,14))).toLocaleString()
}

export function mergeWindow(old, incoming) {
  const previous = old?.session === incoming.session && old?.page === incoming.page ? old.blocks : []
  const blocks = new Map([...previous, ...incoming.blocks].map(b => [b.frames.at(-1)[0],b]))
  return {...incoming, blocks:incoming.window.map(ts=>blocks.get(ts)).filter(Boolean)}
}

function fields(entry) {
  const [owner,label,method,def,source,type] = entry
  return {owner:owner.toLowerCase(),label,method,def,source:source.toLowerCase(),type}
}

export function rankProfile(frames, group='mod', kind='', ownerOnly='') {
  let duration = 0, samples = 0
  const rows = new Map(), dictionaries = new Map()
  for (const frame of frames) {
    if (kind === 'click' ? !frame.click : kind && frame.area !== kind) continue
    duration += frame.root
    samples++
    if (!dictionaries.has(frame.entries)) {
      dictionaries.set(frame.entries,frame.entries.map(e => {
        const meta = fields(e)
        if (group === 'def' && !meta.def) return null
        if (ownerOnly && (meta.owner || "@unknown") !== ownerOnly) return null
        const title = group === 'mod' ? meta.owner : group === 'def' ? meta.def : meta.label || meta.method || meta.type
        const key = group === 'mod' ? title : JSON.stringify([meta.owner,title,group === 'def' ? meta.source : meta.method])
        if (!rows.has(key)) rows.set(key, {key,title,...meta,methods:new Set(),sources:new Set(),
          total:0,inclusive:0,peak:0,calls:0,spikes:0,worst:0,worstCycle:0})
        const row = rows.get(key)
        if (meta.method || meta.label) row.methods.add(meta.method || meta.label)
        if (meta.source) row.sources.add(meta.source)
        return row
      }))
    }
    const lookup = dictionaries.get(frame.entries)
    const totals = new Map()
    for (let i=0; i<frame.values.length; i+=4) {
      const row = lookup[frame.values[i]]
      if (!row) continue
      const own = frame.values[i+3]
      row.inclusive += frame.values[i+1]
      row.calls += frame.values[i+2]
      row.total += own
      totals.set(row,(totals.get(row) || 0)+own)
    }
    for (const [row,us] of totals) {
      if (us > row.peak || !row.worst) {
        row.peak = us
        row.worst = frame.at
        row.worstCycle = frame.cycle
      }
      if (us >= 5000) row.spikes++
    }
  }
  return [...rows.values()].filter(row=>row.calls > 0).map(row => ({
    ...row, sources:[...row.sources],methods:[...row.methods],
    percent:duration ? row.total/duration*100 : 0,
    perFrame:row.total/samples, perCall:row.total/row.calls, callsPerFrame:row.calls/samples,
  })).sort((a,b)=>b.total-a.total)
}

export function nativeRows(block) {
  return (block?.native || []).map(([id,avg,peak,calls,cycles,spikes,percent,self])=>{
    const m=fields(block.entries[id])
    return {...m,key:String(id),title:m.label || m.method || m.type,
      perFrame:avg,peak,percent,calls,spikes,cycles,self,total:avg*cycles,
      callsPerFrame:cycles ? calls/cycles : 0,perCall:calls ? avg*cycles/calls : 0}
  })
}

// Peak-preserving resampling. Each displayed point still references a real cycle.
export function chartBins(frames, width) {
  if (!frames.length || width <= 0) return []
  const count = Math.min(frames.length, Math.max(1, Math.floor(width)))
  if (count === frames.length) return frames
  return Array.from({length:count}, (_,i)=>{
    const lo=Math.floor(i*frames.length/count), hi=Math.floor((i+1)*frames.length/count)
    let best=frames[lo], press=''
    for(let j=lo;j<hi;j++){
      if (frames[j].pressed) press=frames[j].pressed
      if (frames[j].root>best.root) best=frames[j]
    }
    return press ? {...best,marker:press} : best
  })
}

// Select lines by worst individual cycle, not average. A short stall must not
// disappear behind a constantly busy, otherwise well-behaved mod.
export function traceMods(frames, pin=null) {
  const peaks = new Map()
  const totals = frames.map(frame=>{
    const mods=new Map()
    let selected=0,leader=null
    for(let i=0;i<frame.values.length;i+=4) {
      const id=frame.values[i], own=frame.values[i+3]
      const [pkg,label,method,def,source]=frame.entries[id]
      const owner=pkg.toLowerCase()
      if (!own) continue
      if (!mods.has(owner)) mods.set(owner,{owner,time:0,method:'',max:0})
      const entry=mods.get(owner)
      entry.time+=own
      if(own>entry.max) { entry.max=own; entry.method=method || label }
      if(!leader || entry.time>leader.time) leader=entry
      if(entry.time>(peaks.get(owner)||0)) peaks.set(owner,entry.time)
      if(!pin || owner!==pin.owner)continue
      if(pin.mode==='method' && (label!==pin.label || method!==pin.method))continue
      if(pin.mode==='def' && (def!==pin.def || source.toLowerCase()!==pin.source))continue
      selected+=own
    }
    return {mods,selected,leader}
  })
  const series = pin ? [pin] : [...peaks].sort((a,b)=>b[1]-a[1]).slice(0,3).map(([owner])=>({owner,mode:'mod',key:owner}))
  return {series,points:frames.map((f,i)=>({...f,leader:totals[i].leader,
    lines:series.map(s=>pin ? totals[i].selected : totals[i].mods.get(s.owner)?.time || 0)}))}
}

export function relatedPackages(frames, owner) {
  const groups = {type:new Set(), patch:new Set(), def:new Set()}
  for (const f of frames) {
    for (let i=0;i<f.values.length;i+=4) {
      const [pkg,,,,source,,typeOwner,patches]=f.entries[f.values[i]]
      if(pkg.toLowerCase()!==owner)continue
      if(typeOwner) groups.type.add(typeOwner.toLowerCase())
      if(source) groups.def.add(source.toLowerCase())
      for(const id of (patches||'').split('|')) if(id)groups.patch.add(id.toLowerCase())
    }
  }
  return Object.entries(groups).flatMap(([role,ids])=>[...ids]
    .filter(id=>id!==owner && !id.startsWith('ludeon.')).map(owner=>({owner,role})))
}
