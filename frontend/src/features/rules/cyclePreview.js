// Breadth-first paths in the conflict graph. No writes or sorter calls.
export function shortestCycle(edges) {
  const graph=new Map()
  for (const {from_id:a,to_id:b} of edges) {
    if(!graph.has(a))graph.set(a,new Set())
    graph.get(a).add(b)
  }
  let best=[]
  for (const start of graph.keys()) {
    const parents=new Map([[start,null]])
    const queue=[start]
    for(let i=0;i<queue.length;i++){
      const node=queue[i]
      if(graph.get(node)?.has(start)){
        const path=[start]
        for(let v=node;v!=null;v=parents.get(v))path.push(v)
        if(!best.length||path.length<best.length)best=path.reverse()
        break
      }
      for(const next of graph.get(node)||[])if(!parents.has(next)){parents.set(next,node);queue.push(next)}
    }
  }
  return best
}

export function previewCycles(groups,disabled) {
  const affected=new Set()
  const changed=groups.map(({cycle})=>{
    const keep=cycle.filter(edge=>{
      const rules=edge.rules||[]
      if (rules.some(disabled)) {affected.add(edge.from_id);affected.add(edge.to_id)}
      return !rules.length || rules.some(rule=>!disabled(rule))
    })
    return {before:shortestCycle(cycle),after:shortestCycle(keep)}
  })
  return {groups:changed, cleared:changed.filter(g=>g.before.length&&!g.after.length).length,affected:[...affected]}
}
