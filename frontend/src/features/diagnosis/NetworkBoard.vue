<template>
  <div class="board">
    <div class="tools">
      <div class="flex items-center gap-1 rounded-lg border border-border-base/15 bg-bg-inset/60 p-0.5">
        <button data-graph-all :aria-pressed="!focus" @click="emit('select','')"><Workflow/>{{ t('graph.all','全部问题') }}</button>
        <button data-graph-shared :disabled="!sharedCount" :aria-pressed="focus==='shared'" @click="showShared">
          <GitFork/>{{ t('graph.shared','高亮交叉点') }} {{ sharedCount }}
        </button>
      </div>
      <form class="search" @submit.prevent="jumpNext">
        <Search class="shrink-0"/>
        <input v-model.trim="query" data-graph-query type="search" :placeholder="t('graph.find','Mod、行号或错误')" class="w-16 min-w-0 flex-1 bg-transparent outline-none"/>
        <button v-if="query" :disabled="!matches.length" :title="t('graph.next','下一个匹配项')">
          {{ matches.length?(cursor+1)+'/'+matches.length:0 }}<ChevronDown/>
        </button>
      </form>
      <span class="legend"><i class="owner"/>{{ t('graph.owner','归属或引用') }}<i class="observed"/>{{ t('graph.observed','日志佐证') }}<i class="possible"/>{{ t('graph.possible','推测关联') }}</span>
    </div>
    <div class="relative min-h-0 flex-1 overflow-hidden">
      <div ref="viewport" data-graph-viewport class="viewport" :class="{dragging}" @scroll="measure"
        @pointerdown="start" @pointermove="drag" @pointerup="end" @pointercancel="end" @lostpointercapture="end"
        @wheel="wheel" @click="clearFocus">
        <div class="surface" :style="{width:scaledW+'px',height:scaledH+'px'}">
          <div class="plot" :style="{transform:'scale('+zoom+')',width:net.width+'px',height:net.height+'px'}">
            <div v-for="lane in net.lanes" :key="lane.column" class="label" :style="{left:lane.x+'px'}">
              <component :is="laneIcon(lane)"/>{{ laneName(lane) }} <small>{{ lane.nodes.length }}</small>
            </div>
            <svg :width="net.width" :height="net.height" class="pointer-events-none absolute inset-0" aria-hidden="true">
              <defs>
                <marker v-for="color in ['owner','possible','observed']" :key="color" :id="uid+color" :class="color"
                  viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                  <path d="M0 0L10 5L0 10L3 5Z" fill="currentColor"/>
                </marker>
              </defs>
              <path v-for="e in net.edges" :key="e.id" :d="e.path" :class="[e.kind,{'faded':edgeFaded(e)}]"
                fill="none" stroke="currentColor" :stroke-width="focus && !edgeFaded(e)?2.5:1.7"
                :marker-end="'url(#'+uid+e.kind+')'"/>
            </svg>
            <button v-for="node in net.nodes" :key="node.id" type="button" :data-node="node.id"
              :class="['node',node.kind,{dim:!lit.has(node.id),shared:node.shared,hot:node.impact===100,selected:focus===node.id}]"
              :style="{left:node.x+'px',top:node.y+'px',width:node.width+'px',height:node.height+'px'}"
              :title="node.title||labels[node.effect]" :aria-pressed="focus===node.id"
              @click.stop="emit('select',node.id)" @contextmenu.prevent="node.kind==='mod' && emit('menu',$event,node)">
              <template v-if="node.kind==='mod'">
                <span class="line text-accent-special"><Boxes/>Mod
                  <span class="ml-auto max-w-[76px] truncate text-text-soft">
                    {{ node.blocked==='inactive'?t('graph.notActive','未启用'):node.selected?t('graph.try','建议试停'):node.advice==='check'||(node.blocked==='reference'&&!node.advice)?t('graph.check','复核'):t('graph.retain','保留') }}
                  </span>
                  <span v-if="node.shared" class="cross">{{ t('graph.cross','交叉') }}</span>
                </span>
                <strong :class="tone(node)">{{ node.name }}</strong>
                <span class="line text-text-soft">{{ t('graph.score','建议暂停分') }}
                  <b class="text-sm" :class="scoreTone(node.score)">{{ node.score??'—' }}</b>
                  <small v-if="node.lines.length>1" class="ml-auto">×{{ node.lines.length }}</small>
                </span>
              </template>
              <template v-else-if="node.kind==='effect'">
                <span class="line" :class="scoreTone(node.impact)"><Focus/>{{ node.impact===100?t('graph.blocked','严重影响'):t('graph.impact','影响程度') }}
                  <small class="ml-auto">{{ t('graph.points','{n} 分',{n:node.impact}) }}</small>
                </span>
                <strong>{{ labels[node.effect] }}</strong>
                <span class="line text-text-soft">{{ evidenceLabel(node) }}<span v-if="node.events.length>1"> · {{ t('graph.lines','{n} 组日志证据',{n:node.events.length}) }}</span></span>
              </template>
              <template v-else>
                <span class="line" :class="tone(node)">
                  <component :is="node.level==='ERROR'?CircleAlert:TriangleAlert"/>
                  {{ node.level==='ERROR'?t('ui.log_issue.error','错误'):t('ui.log_issue.warning','警告') }}
                  <small v-if="node.total>1">+{{ node.total-1 }}</small>
                  <span v-if="node.shared" class="cross ml-auto">{{ t('graph.cross','交叉') }}</span>
                </span>
                <strong>{{ node.total>1?t('graph.follow','后续日志 · {n} 组',{n:node.total}):node.title }}</strong>
                <span class="line text-text-soft">{{ evidenceLabel(node) }}
                  <span v-if="node.count>1" class="truncate"> · {{ t('graph.repeats','重复 {n} 次',{n:node.count.toLocaleString()}) }}</span>
                  <span v-else-if="node.ref" class="truncate font-mono text-[11px]"> · {{ node.ref }}</span>
                </span>
              </template>
            </button>
          </div>
        </div>
      </div>
      <div class="zoom">
        <button data-zoom-out :title="t('graph.smaller','缩小')" @click="scale(zoom/1.18)"><Minus/></button>
        <button class="tabular-nums" @click="scale(1)" :title="t('graph.reset','原始大小')">{{ Math.round(zoom*100) }}%</button>
        <button data-zoom-in :title="t('graph.larger','放大')" @click="scale(zoom*1.18)"><Plus/></button>
        <button data-zoom-fit :title="t('graph.fit','适应窗口')" @click="fit(true)"><Scan/></button>
      </div>
      <svg v-if="overflow" class="minimap" viewBox="0 0 140 90" data-graph-minimap @click="navigate" :aria-label="t('graph.mini','图谱导航')">
        <rect v-for="n in net.nodes" :key="n.id" :x="n.x*140/net.width" :y="n.y*90/net.height" :width="n.width*140/net.width"
          :height="Math.max(1,n.height*90/net.height)" :fill="n.kind==='mod'?'#a78bfa':n.kind==='effect'?'#22d3ee':n.level==='ERROR'?'#ff7070':'#facc15'" :opacity="lit.has(n.id)?0.85:0.22"/>
        <rect :x="sx*140/scaledW" :y="sy*90/scaledH" :width="Math.min(140,vw*140/scaledW)" :height="Math.min(90,vh*90/scaledH)" fill="#63deff15" stroke="currentColor" stroke-width="1.5"/>
      </svg>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch, nextTick, onMounted, onBeforeUnmount, getCurrentInstance } from 'vue'
import { Boxes, ChevronDown, CircleAlert, Focus, GitFork, ListTree, Minus, Plus, Scan, Search, TriangleAlert, Workflow } from 'lucide-vue-next'
import { t } from '../../shared/i18n'
import { evidenceLabel,highlight } from './logGraph'
import { effects } from './graphLabels'
const props=defineProps({net:{type:Object,required:true},focus:String})
const emit=defineEmits(['select','menu','line'])
const uid='log-graph-'+getCurrentInstance().uid+'-'
const labels=computed(effects)
const tone=n=>n.level==='ERROR'?'text-red-400':'text-yellow-300'
const scoreTone=n=>n>=80?'text-red-400':n>=40?'text-yellow-300':'text-accent-primary'
const laneIcon=lane=>lane.column===0?Boxes:lane.column===1?CircleAlert:lane.nodes[0].kind==='effect'?Focus:ListTree
const laneName=lane=>lane.column===0?t('graph.mods','关联 Mod'):lane.column===1?t('graph.first','首批报错'):
  lane.nodes[0].kind==='effect'?t('graph.impact','影响程度'):t('graph.later','后续日志')
const lit=computed(()=>highlight(props.net,props.focus))
const sharedCount=computed(()=>props.net.nodes.filter(n=>n.shared).length)
const edgeFaded=e=>!props.focus ? e.quiet : props.focus==='shared' ? e.quiet||!(lit.value.has(e.from)||lit.value.has(e.to))
  : !lit.value.has(e.from)||!lit.value.has(e.to)
const viewport=ref(null),zoom=ref(1),vw=ref(0),vh=ref(0),sx=ref(0),sy=ref(0)
const scaledW=computed(()=>Math.ceil(props.net.width*zoom.value))
const scaledH=computed(()=>Math.ceil(props.net.height*zoom.value))
const overflow=computed(()=>scaledW.value>vw.value+10||scaledH.value>vh.value+10)
let observer,mode='auto',origin=null,wasDrag=false
const dragging=ref(false)
function measure(){
  const v=viewport.value
  if(!v?.clientWidth)return
  vw.value=v.clientWidth;vh.value=v.clientHeight;sx.value=v.scrollLeft;sy.value=v.scrollTop
}
function fit(all=false){
  measure()
  if(!vw.value||!vh.value)return
  mode=all?'fit':'auto'
  const ratio=Math.min((vw.value-12)/props.net.width,(vh.value-10)/props.net.height)
  const readable=props.net.height>1500?Math.min(1.05,Math.max(.72,(vw.value-18)/props.net.width)):.8
  zoom.value=all?Math.max(.01,Math.min(1.35,ratio)):Math.min(1.15,Math.max(readable,ratio))
}
async function scale(to,x=vw.value/2,y=vh.value/2){
  mode='manual'
  const a=(sx.value+x-Math.max(0,(vw.value-scaledW.value)/2))/zoom.value
  const b=(sy.value+y-Math.max(0,(vh.value-scaledH.value)/2))/zoom.value
  zoom.value=Math.max(Math.min(.22,zoom.value),Math.min(2.6,to))
  await nextTick()
  viewport.value?.scrollTo(a*zoom.value-x,b*zoom.value-y)
}
function wheel(e){
  if(e.ctrlKey||e.metaKey){
    e.preventDefault()
    const r=viewport.value.getBoundingClientRect()
    scale(zoom.value*(e.deltaY>0 ? .88 : 1.13),e.clientX-r.left,e.clientY-r.top)
  }
}
function start(e){
  wasDrag=false
  if(e.button!==0||e.target.closest('button'))return
  origin={x:e.clientX,y:e.clientY,left:sx.value,top:sy.value}
  viewport.value.setPointerCapture(e.pointerId)
}
function drag(e){
  if(!origin)return
  const dx=e.clientX-origin.x,dy=e.clientY-origin.y
  if(Math.abs(dx)+Math.abs(dy)>3)wasDrag=dragging.value=true
  if(dragging.value)viewport.value.scrollTo(origin.left-dx,origin.top-dy)
}
function end(){origin=null;dragging.value=false}
function clearFocus(){if(!wasDrag)emit('select','')}
function navigate(e){
  const r=e.currentTarget.getBoundingClientRect()
  viewport.value.scrollTo((e.clientX-r.left)*scaledW.value/r.width-vw.value/2,(e.clientY-r.top)*scaledH.value/r.height-vh.value/2)
}
async function reveal(id,force=false){
  const n=props.net.ids.get(id)
  if(!n||!viewport.value)return
  if(zoom.value<.65){mode='manual';zoom.value=.86;await nextTick()}
  const x=(n.x+n.width/2)*zoom.value,y=(n.y+n.height/2)*zoom.value
  if(force||x-n.width*zoom.value/2<sx.value||x+n.width*zoom.value/2>sx.value+vw.value||
    y-n.height*zoom.value/2<sy.value||y+n.height*zoom.value/2>sy.value+vh.value)
    viewport.value?.scrollTo(x-vw.value/2,y-vh.value/2)
}
defineExpose({reveal})
function showShared(){
  emit('select','shared')
  reveal(props.net.nodes.find(n=>n.shared)?.id)
}
const query=ref(''),cursor=ref(-1)
const matches=computed(()=>{
  const value=query.value.toLowerCase().replace(/^#/,'')
  if(!value)return []
  if (/^\d+$/.test(value)) {
    const exact=props.net.nodes.filter(n=>['issue','child'].includes(n.kind)&&n.events.some(r=>r.line===Number(value)))
    if(exact.length)return exact
  }
  return props.net.nodes.filter(n=>[n.title,n.pid,labels.value[n.effect],...n.events.flatMap(r=>[r.title,r.line,r.ref,r.evidence])]
    .some(s=>String(s??'').toLowerCase().includes(value)))
})
watch(query,()=>{cursor.value=-1})
function jumpNext(){
  if(!matches.value.length)return
  cursor.value=(cursor.value+1)%matches.value.length
  const id=matches.value[cursor.value].id
  emit('select',id)
  if (/^#?\d+$/.test(query.value))emit('line',Number(query.value.replace(/^#/,'')))
  reveal(id,true)
}
onMounted(()=>{
  fit()
  if(props.focus)reveal(props.focus,true)
  observer=new ResizeObserver(()=>{measure();if(mode!=='manual')fit(mode==='fit')})
  observer.observe(viewport.value)
})
onBeforeUnmount(()=>observer?.disconnect())
</script>

<style scoped>
@reference "../../app/styles/style.css";
.board { @apply flex min-h-0 flex-1 flex-col bg-bg-inset; container-type:inline-size; }
.tools { @apply flex flex-wrap items-center gap-x-3 gap-y-1.5 px-3 pt-2.5 pb-1.5 text-xs; }
.tools button,.zoom button { @apply flex shrink-0 items-center gap-1.5 rounded-md px-2 py-1.5 font-semibold text-text-soft hover:bg-bg-overlay/10 disabled:opacity-40; }
.tools button[aria-pressed="true"] { @apply bg-accent-primary/10 text-accent-primary; }
.tools svg,.zoom svg,.node svg,.label svg { @apply size-3.5 shrink-0; }
.search { @apply flex h-8 min-w-24 flex-1 items-center gap-1.5 rounded-md border border-border-base/15 bg-bg-overlay/5 pl-2 pr-1 text-text-dim focus-within:border-accent-primary/50; }
.search input { @apply text-text-main; }
.search button { @apply px-0.5 text-[.65rem]; }
.legend { @apply ml-auto flex shrink-0 items-center gap-1 text-[.68rem] text-text-soft; }
.legend i { width:16px;border-top:2px solid;margin-left:.4rem; }
.legend .possible { border-top-style:dashed; }
.owner { color:#b29aff; }
.observed { @apply text-accent-primary; }
.possible { @apply text-accent-warn; }
path.possible { stroke-dasharray:5 5; }
path.faded { opacity:.10; }
.viewport { @apply absolute inset-0 select-none overflow-auto; cursor:grab;overscroll-behavior:contain;touch-action:none;
  background:radial-gradient(circle at 1px 1px,color-mix(in srgb,var(--color-accent-primary) 16%,transparent) 1px,transparent 1.1px) 0 0/17px 17px;
  display:grid;place-items:safe center; }
.dragging { cursor:grabbing; }
.surface { position:relative;overflow:clip;flex:none; }
.plot { position:absolute;left:0;top:0;transform-origin:top left; }
.label { @apply absolute top-2 flex items-center gap-2 font-semibold text-text-soft; font-size:14px; }
small { @apply inline-flex items-center rounded border border-border-base/10 bg-bg-overlay/5 px-1.5 py-0.5 font-medium; font-size:11px; }
.node { @apply absolute flex flex-col justify-between rounded-xl border border-border-base/20 bg-bg-surface text-left shadow-sm hover:border-accent-primary/80 focus-visible:outline-2 focus-visible:outline-accent-primary;
  transition:opacity .12s,border-color .12s; padding:10px 12px; }
.node .line { @apply flex w-full items-center gap-1.5 truncate font-medium; font-size:12px;min-height:19px; }
.node .cross { @apply rounded bg-accent-primary/10 px-1.5 font-bold text-accent-primary; font-size:11px; }
.node strong { @apply line-clamp-2 w-full font-bold; overflow-wrap:anywhere;font-size:14px;line-height:18px; }
.node.mod { @apply border-accent-special/45; }
.node.effect { @apply border-accent-primary/35; }
.node.effect.hot { @apply border-red-400/55; }
.node.shared { @apply border-accent-primary/60; }
.node.dim { opacity:.26; }
.node:hover,.node:focus-visible { @apply border-accent-primary opacity-100; }
.node.selected { @apply border-accent-primary ring-2 ring-accent-primary/35; }
.zoom { @apply absolute bottom-3 left-3 flex gap-0.5 rounded-lg border border-border-base/15 bg-bg-surface/95 p-0.5 text-[.68rem] shadow-lg; }
.zoom button { @apply p-1.5; }
.minimap { @apply absolute right-4 bottom-4 cursor-crosshair rounded-md border border-border-base/20 bg-bg-surface/95 p-1.5 text-text-main shadow-xl; width:110px;height:72px; }
@container(max-width:670px){.legend{margin-left:0;}.minimap{width:83px;height:56px;}.tools{column-gap:.4rem}.tools button{padding:.3rem}}
@media(prefers-reduced-motion: reduce){.node{transition:none}}
</style>
