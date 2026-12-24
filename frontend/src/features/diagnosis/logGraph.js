// Stable, data-only layout. Links describe evidence, never executable changes.
const number = value => Number.isFinite(+value) ? +value : 0
const ordered = (rows, by) => [...rows].sort((a,b)=>by(a)-by(b))
const unique = list => [...new Set(list)]

export function graphPreview(graph) {
  const crash = graph.problems.find(p=>p.effect==='fatal_exit')
  const priority = (crash && graph.mods.find(m=>m.selected&&m.lines.includes(crash.line))) || graph.mods.find(m=>m.selected)
  const first = crash || graph.problems.find(p=>p.line===priority?.line) || graph.problems[0]
  const recipe = crash && graph.problems.find(p=>p.effect==='recipe')
  const rows = [first,recipe,...graph.problems.filter(p=>p!==first&&p!==recipe)].filter(Boolean)
  const issues = rows.slice(0,2)
  const mods = graph.mods.filter(m=>issues.some(p=>m.lines.includes(p.line))).slice(0,3)
  const paths = []
  mods.forEach((m,i)=>issues.forEach((p,j)=>{
    if (!m.lines.includes(p.line)) return
    const x = 300*(i+.5)/mods.length, end = 300*(j+.5)/issues.length
    paths.push('M'+x+' 0 C'+x+' 16 '+end+' 10 '+end+' 28')
  }))
  return {first,issues,mods,paths,priority}
}

export function layoutNetwork(graph) {
  const width=208, height=100, gap=76, step=120, left=20, top=40
  const nodes=[], edges=[], ids=new Map(), lanes=[]
  function add(id,kind,column,fields) {
    const node = {id,kind,column,width,height,...fields}
    ids.set(id,node)
    nodes.push(node)
    return node
  }
  const seen=new Set()
  function connect(from,to,kind,quiet=false) {
    const key=JSON.stringify([from,to])
    if (!ids.has(from)||!ids.has(to)||seen.has(key)||from===to) return
    seen.add(key)
    edges.push({id:key,from,to,kind,quiet})
  }
  const {problems,mods}=graph
  const byLine=new Map(problems.map(p=>[p.line,p]))
  const depth=new Map()
  for(const p of ordered(problems,p=>p.line)) {
    for(const line of p.related||[]) {
      if(byLine.has(line)&&line>p.line)
        depth.set(line,Math.min(2,Math.max(depth.get(line)||0,(depth.get(p.line)||0)+1)))
    }
  }
  for(const m of mods) add('m:'+m.pid,'mod',0,{...m,title:m.name,
    events:m.lines.map(n=>byLine.get(n)).filter(Boolean)})
  const leaves=[]
  let last=1
  for(const p of problems) {
    const column=1+(depth.get(p.line)||0)
    const issue=add('i:'+p.line,'issue',column,{...p,events:[p]})
    last=Math.max(last,column)
    leaves.push(issue)
    const children=p.children||[]
    // One collapsed node keeps every retained representative available in the evidence inspector.
    const groups=children.length>3||p.child_count>children.length||problems.length>32
      ? (children.length?[children]:[]) : children.map(c=>[c])
    for(const events of groups) {
      const many=groups.length===1
      const entry=events[0]
      const child=add('c:'+entry.line,'child',column+1,{...entry,events,parent:p.line,
        total:many?p.child_count||events.length:1,
        count:many?p.child_repeats||events.reduce((s,c)=>s+c.count,0):entry.count,
        level:events.some(c=>c.level==='ERROR')?'ERROR':'WARNING'})
      last=Math.max(last,column+1)
      connect(issue.id,child.id,'possible')
      if(child.total===1) leaves.push(child)
    }
  }
  for(const p of problems) {
    for(const next of p.related||[]) if(next>p.line)connect('i:'+p.line,'i:'+next,'possible')
  }
  for(const m of mods) for(const link of m.links) {
    // Reporting wrappers can appear on every stack. Keep them inspectable, without turning
    // every incident into an apparent intersection.
    const quiet=link.role==='observer'||(m.links.length>=6 && link.evidence==='mention')
    connect('m:'+m.pid,'i:'+link.line,link.evidence==='possible'?'possible':'owner',quiet)
  }
  // An unknown consequence stays on its own error; it is never a spurious common cause.
  for(const n of leaves) {
    if(!n.impact||n.effect==='unknown')continue
    const id='e:'+n.effect
    const impact=ids.get(id)||add(id,'effect',last+1,{impact:n.impact,effect:n.effect,events:[],level:n.level})
    impact.events.push(...n.events)
    if(n.level==='ERROR')impact.level='ERROR'
    connect(n.id,id,n.effect==='rules'?'possible':'observed')
  }
  const incoming=new Map(),outgoing=new Map()
  for(const node of nodes){incoming.set(node.id,[]);outgoing.set(node.id,[])}
  edges.forEach(e=>{outgoing.get(e.from).push(e);incoming.get(e.to).push(e)})
  for(const n of nodes) {
    const neighbors=n.kind==='mod'?outgoing.get(n.id):incoming.get(n.id)
    n.shared=n.kind!=='effect'&&neighbors.filter(e=>!e.quiet).length>1
    n.line??=n.events[0]?.line
    n.location??=n.events[0]?.location
    n.count??=n.events.reduce((v,e)=>v+number(e.count),0)
  }
  for(const column of unique(nodes.map(n=>n.column)).sort((a,b)=>a-b)) {
    lanes.push({column,nodes:nodes.filter(n=>n.column===column),x:left+lanes.length*(width+gap)})
  }
  // Reorder within lanes using neighbours. No reflow while highlighting/following a branch.
  const rows=Math.max(1,...lanes.map(l=>l.nodes.length))
  const span=rows*step
  const long=rows>12
  function position(lane,anchors) {
    if(long && anchors) {
      // Project neighbours onto the free slots, then push apart in both directions.
      // Single Mod/effect lanes should stay next to the evidence, even on an 80-row report.
      let bottom=top+span-step
      for(let i=lane.nodes.length-1;i>=0;i--){
        const n=lane.nodes[i]
        n.y=Math.min(bottom,Math.round(anchors.get(n.id)))
        bottom=n.y-step
      }
      let next=top
      for(const n of lane.nodes){
        n.y=Math.max(n.y,next)
        next=n.y+step
      }
      return
    }
    const pitch=Math.min(step*1.48,span/lane.nodes.length)
    lane.nodes.forEach((n,i)=>{
      n.x=lane.x
      n.y=Math.round(top+span/2+(i-(lane.nodes.length-1)/2)*pitch-height/2)
    })
  }
  lanes.forEach(lane=>position(lane))
  if(long){
    const root=lanes.find(l=>l.column===1)
    const preferred=new Set(mods.filter(m=>m.selected).map(m=>m.line))
    if(root) {
      root.nodes=ordered(root.nodes,n=>preferred.has(n.line)?-1:0)
      position(root,new Map(root.nodes.map((n,i)=>[n.id,top+i*step])))
    }
  }
  for(const [series,map,key] of [[lanes,incoming,'from'],[[...lanes].reverse(),outgoing,'to']]) {
    for(const lane of series) {
      if(long&&((map===incoming&&lane.column<2)||(map===outgoing&&lane.column!==0)))continue
      const weights=new Map(lane.nodes.map(n=>{
        const edges=map.get(n.id)
        const regular=edges.filter(e=>!e.quiet)
        const list=(regular.length?regular:edges).map(e=>ids.get(e[key]).y)
        if(long&&(n.kind==='effect'||n.selected)&&list.length) return [n.id,Math.min(...list)]
        return [n.id,list.length?list.reduce((a,b)=>a+b,0)/list.length:n.y]
      }))
      lane.nodes=ordered(lane.nodes,n=>weights.get(n.id))
      position(lane,weights)
    }
  }
  for(const [map,key] of [[outgoing,'to'],[incoming,'from']])for(const list of map.values())
    list.sort((a,b)=>ids.get(a[key]).y-ids.get(b[key]).y)
  const port=(node,list,e)=>node.y+height/2+(list.indexOf(e)-(list.length-1)/2)*Math.min(18,72/list.length)
  for(const edge of edges) {
    const a=ids.get(edge.from),b=ids.get(edge.to)
    const x=a.x+width, y=port(a,outgoing.get(a.id),edge), u=b.x-3,v=port(b,incoming.get(b.id),edge)
    const curve=Math.min(gap*.62,(u-x)*.58)
    if (b.kind==='effect' && incoming.get(b.id).length>6) {
      // Use a shared vertical rail for a repeated consequence rather than 60 near-parallel
      // curves crossing unrelated rows. Keep separate paths so highlighting still works.
      const rail=b.x-18-8*(lanes.at(-1).nodes.indexOf(b)%6)
      let g=y
      const between=lanes.filter(l=>l.x>a.x&&l.x<b.x)
      if(between.length) {
        const occupied=between.flatMap(l=>l.nodes)
        const free=t=>occupied.every(n=>t<n.y-4||t>n.y+height+4)
        if(!free(g)) {
          const options=occupied.flatMap(n=>[n.y-9,n.y+height+9])
          g=ordered(options.filter(free),t=>Math.abs(t-y))[0]
        }
      }
      const target=b.y+height/2
      edge.path='M'+x+' '+y+' C'+(x+32)+' '+y+' '+(x+24)+' '+g+' '+(x+48)+' '+g+
        ' H'+rail+' V'+target+' H'+u
    } else if (a.column===b.column) {
      const k=x+gap*.54
      edge.path='M'+x+' '+y+' C'+k+' '+y+' '+k+' '+v+' '+(x+3)+' '+v
    } else if (u-x>gap*2) {
      // Route skipped lanes through a row gutter instead of crossing the text on an intermediate node.
      const lane=lanes.find(l=>l.x>a.x&&l.x<b.x)
      const gutters=lane.nodes.map(n=>n.y-10).concat(lane.nodes.at(-1).y+height+10)
      const g=ordered(gutters,t=>Math.abs(t-(y+v)/2))[0]
      edge.path='M'+x+' '+y+' C'+(x+curve)+' '+y+' '+(x+gap-curve)+' '+g+' '+(x+gap)+' '+g+
        ' H'+(u-gap)+' C'+(u-gap+curve)+' '+g+' '+(u-curve)+' '+v+' '+u+' '+v
    } else {
      edge.path='M'+x+' '+y+' C'+(x+curve)+' '+y+' '+(u-curve)+' '+v+' '+u+' '+v
    }
  }
  return {nodes,edges,lanes,ids,incoming,outgoing,width:Math.max(1,lanes.length)*(width+gap)-gap+left*2,
    height:top+span+10}
}

export function highlight(network,focus) {
  if(!focus)return new Set(network.ids.keys())
  if(focus==='shared')return new Set(network.nodes.filter(n=>n.shared).map(n=>n.id))
  const active=new Set()
  for(const [map,key] of [[network.incoming,'from'],[network.outgoing,'to']]){
    const pending=[focus],visited=new Set()
    while(pending.length){
      const id=pending.pop()
      if(visited.has(id))continue
      visited.add(id)
      active.add(id)
      for(const edge of map.get(id)||[])pending.push(edge[key])
    }
  }
  return active
}

export function quoteEvidence(node,filename,entry) {
  const events=entry?[entry]:node.events.slice(0,3)
  const prefix=node.pid?'Mod '+node.pid+' · ':''
  return '【引用日志 '+filename+'】'+prefix+events.map(row=>
    evidenceLabel(row)+(row.ref?' Ref '+row.ref:'')+' '+String(row.evidence||row.title||'')
      .replace(/\s+/g,' ').slice(0,230)).join('\n')
}

export const evidenceLabel = row => row?.location || (row?.line===0 || row?.target_line===0 ? 'summary.txt' :
  '#'+(row?.line ?? row?.target_line))

// The active Player.log can rotate while a response is streaming. Retain a read-only, unscored view.
export function readonlyReport(filename,issues) {
  const mods=new Map()
  const problems=issues.map(row=>{
    for(const m of row.mods||[]){
      if(!m.package_id)continue
      if(!mods.has(m.package_id))mods.set(m.package_id,{pid:m.package_id,name:m.name||m.package_id,
        score:null,level:row.level,blocked:'unverified',links:[],lines:[],line:row.target_line})
      const mod=mods.get(m.package_id)
      mod.lines.push(row.target_line)
      mod.links.push({line:row.target_line,evidence:'mention',role:m.role})
      if(row.level==='ERROR')mod.level='ERROR'
    }
    return {line:row.target_line,location:row.location,evidence:row.evidence,level:row.level,reason:row.reason,
      cause:row.cause,title:row.title,count:row.repeat_count||1,ref:row.ref,children:[],effect:'unknown'}
  })
  return {filename,issues,base:[],source:'assistant',graph:{problems,mods:[...mods.values()],ai:false,
    plan:{tokens:[],covered:[],skipped:[],unavailable:'unverified'}}}
}
