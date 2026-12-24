export const metricOrder = ['click','frame','vram','rise','commit','private','stall','ui','errors','warnings']
export const units = {click:'ms',frame:'ms',vram:'MiB',rise:'MB',commit:'MB',private:'MB',stall:'s',errors:'/s',warnings:'/s',ui:'/s'}
export const displayClock = (ms,precise=false) => new Date(ms).toISOString().slice(11,precise ? 23 : 19)
export const formatAmount = n => String(Math.round(Number(n) * 100) / 100)
export const defaultMetric = view => metricOrder.find(k=>view?.series?.[k]?.length) || ''
export const rangeArgs = (mode,at) => {
  if(mode==='game') return [-1,0]
  if(mode==='recent') return [-2,0]
  if(mode==='zoom' && at) return [at-30000,at+30000]
  return [0,0]
}

export function pickLog(files, current) {
  const file=files.find(f=>f.name===current)
  if(file && (file.size!==0 || file.archived || file.name!=='RimCrow_Realtime.log')) return current
  return files.find(f=>f.name==='Player.log')?.name || current || files[0]?.name || ''
}

export function peakIndex(points,metric) {
  return points.reduce((best,p,i)=>best<0 || (metric==='commit' ? p[1]<points[best][1] : p[1]>points[best][1]) ? i : best,-1)
}

export function axis(points, start, end, width, metric) {
  const left=54,right=Math.max(left+50,width-20),top=17,bottom=135
  if(start===end){start-=1000;end+=1000}
  const rawMax=Math.max(1,...points.map(p=>p[1]))
  const rawMin=metric==='private' && points.length>1 ? Math.min(...points.map(p=>p[1])) : 0
  const min=rawMin < rawMax ? rawMin : 0
  const unit=10**Math.floor(Math.log10(rawMax-min))
  const step=unit/10
  const max=Math.max(min+step,Math.ceil(rawMax/step)*step)
  return {left,right,top,bottom,min,max,start,end,
    x:t=>left+(t-start)/(end-start)*(right-left),
    y:n=>bottom-(n-min)/(max-min)*(bottom-top)}
}

export function closest(points,scale,x,y) {
  let best=-1, distance=Infinity
  for(let i=0;i<points.length;i++){
    const a=Math.abs(scale.x(points[i][0])-x)
    const b=Math.abs(scale.y(points[i][1])-y)
    const d=a+Math.min(14,b*0.25)
    if(d<distance){best=i;distance=d}
  }
  return best
}

export function timelinePath(points,scale,metric) {
  const path=[]
  const density=Math.ceil((scale.end-scale.start)/900)
  for(let i=0;i<points.length;i++){
    const [t,v]=points[i]
    const gap=i && t-points[i-1][0]
    const broken=metric==='frame' && gap>Math.max(3200,3*density)
    const x=scale.x(t).toFixed(1), y=scale.y(v).toFixed(1)
    if(units[metric]==='/s' && gap>Math.max(2000,2*density)){
      // Zero *matching log records* in the gap. This is not a frame-time series.
      path.push('L'+scale.x(points[i-1][0]+1000).toFixed(1)+','+scale.bottom)
      path.push('L'+scale.x(t-1000).toFixed(1)+','+scale.bottom)
    }
    path.push((i && !broken?'L':'M')+x+','+y)
  }
  return path.join(' ')
}

export function groupContext(rows,focusLine) {
  const groups=[]
  for(const item of rows){
    const last=groups.at(-1)
    // Keep the anchor and all performance events distinct. Never group solely by an error header.
    if(last && item.line!==focusLine && last.line!==focusLine && ['error','warning'].includes(item.kind)
      && last.kind===item.kind && last.message===item.message && last.details===item.details
      && Math.abs(last.at-item.at)<1000){
      last.repeats++
      last.others.push(item)
    } else groups.push({...item,repeats:1,others:[]})
  }
  return groups
}
