<template>
  <div class="space-y-1.5 text-xs tabular-nums">
    <div class="flex items-center justify-between gap-4">
      <div class="min-w-0 flex items-center gap-3">
        <span class="inline-flex shrink-0 items-center gap-1.5 text-accent-primary">
          <i class="h-0.5 w-4 rounded-full bg-current"></i>{{ unit }}
        </span>
        <button type="button" v-for="(line,i) in series" :key="line.key" data-dubs-series
          class="inline-flex min-w-0 max-w-[260px] items-center gap-1.5 font-semibold hover:underline"
          :title="line.name" :style="{color:colors[i]}" @click="emit('pin',pin ? null : line)">
          <i class="h-0.5 w-4 shrink-0 rounded-full bg-current"></i>
          <span class="truncate">{{ line.name }}</span>
          <span class="shrink-0 font-mono">{{ ms(cursor?.lines[i]) }}</span>
        </button>
        <span class="inline-flex shrink-0 items-center gap-1 text-accent-warn">
          <MousePointer2 class="size-3.5" />{{ t('dubs.clickMark','点击') }}
        </span>
      </div>
      <div class="flex min-w-0 items-center gap-2 font-mono text-text-soft">
        <span class="truncate">{{ target(cursor?.click) }}</span>
        <span v-if="cursor" class="shrink-0">{{ clock(cursor.at) }} · {{ ms(cursor.root) }} ms</span>
      </div>
    </div>
    <div ref="canvas" tabindex="0" role="slider" data-dubs-chart
      :aria-label="t('dubs.point','选择采样点')" aria-valuemin="1" :aria-valuemax="points.length"
      :aria-valuenow="position+1" :aria-valuetext="cursor ? clock(cursor.at)+' '+ms(cursor.root)+' ms' : ''"
      class="relative cursor-crosshair rounded-md focus-visible:outline-2 focus-visible:outline-accent-primary"
      @pointermove="!selected && (hover = fromEvent($event))" @pointerleave="hover = -1" @click="choose(fromEvent($event))"
      @keydown.left.prevent="choose(position-1)" @keydown.right.prevent="choose(position+1)"
      @keydown.home.prevent="choose(0)" @keydown.end.prevent="choose(points.length-1)">
      <svg aria-hidden="true" class="w-full h-[clamp(92px,16vh,190px)] overflow-visible" viewBox="0 0 1000 150" preserveAspectRatio="none">
        <defs><linearGradient id="rc-dubs-shade" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stop-color="currentColor" stop-opacity=".28" class="text-accent-primary"/>
          <stop offset="1" stop-color="currentColor" stop-opacity=".015" class="text-accent-primary"/>
        </linearGradient></defs>
        <g class="text-text-dim/25" stroke="currentColor" stroke-dasharray="3 5">
          <line v-for="i in 4" :key="i" x1="0" x2="1000" :y1="(i-1)*46+6" :y2="(i-1)*46+6" />
        </g>
        <path :d="shade" fill="url(#rc-dubs-shade)"/>
        <path :d="rootPath" class="text-accent-primary" fill="none" stroke="currentColor" stroke-linejoin="round" vector-effect="non-scaling-stroke" stroke-width="2"/>
        <path v-for="(d,i) in lines" :key="i" :d="d" fill="none" :stroke="colors[i]" stroke-linejoin="round" vector-effect="non-scaling-stroke" stroke-width="1.8"/>
        <line v-for="i in marks" :key="i" :x1="x(i)" :x2="x(i)" y1="4" y2="146" stroke="currentColor" class="text-accent-warn" stroke-dasharray="4 4" />
        <line v-if="cursor" :x1="x(position)" :x2="x(position)" y1="0" y2="148" stroke="currentColor" class="text-text-main/70" />
      </svg>
      <div v-if="cursor" class="pointer-events-none absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-bg-inset bg-accent-primary ring-2 ring-accent-primary/40"
        :style="{left:x(position)/10+'%',top:y(cursor.root)/1.5+'%'}" />
      <div class="pointer-events-none absolute top-0 left-1 text-[10px] text-text-dim">{{ ms(maximum) }} ms</div>
    </div>
    <div class="flex items-center gap-2 text-xs text-text-dim" v-if="cursor" data-dubs-leader>
      <span class="shrink-0 font-mono">{{ clock(frames[0]?.at) }}</span>
      <div class="mx-auto flex min-w-0 items-center gap-2">
        <template v-if="cursor.leader">
          <span class="shrink-0">{{ t('dubs.leader','该点耗时最高') }}</span>
          <strong class="truncate text-text-main">{{ title(cursor.leader.owner) }}</strong>
          <b class="shrink-0 font-mono text-accent-warn">{{ ms(cursor.leader.time) }} ms</b>
          <span class="truncate font-mono text-text-soft" :title="cursor.leader.method">{{ cursor.leader.method }}</span>
        </template>
        <span v-else>{{ t('dubs.noOwner','该点没有可归属的调用。') }}</span>
      </div>
      <span class="shrink-0 font-mono">{{ clock(frames.at(-1)?.at) }}</span>
    </div>
    <div class="sr-only">
      <span>{{ clock(frames[0]?.at) }}</span>
      <span>{{ t('dubs.inspectHint','点击曲线锁定一个采样点，左右键逐个查看') }}</span>
      <span>{{ clock(frames.at(-1)?.at) }}</span>
    </div>
  </div>
</template>

<script setup>
import {computed,ref,watch} from 'vue'
import {MousePointer2} from 'lucide-vue-next'
import {t} from '../../shared/i18n.js'
import {traceMods,clock,ms} from './metrics.js'
const props=defineProps({frames:Array,selected:Object,pin:Object,unit:String,target:Function,title:Function})
const emit=defineEmits(['pick','pin'])
const hover=ref(-1)
const colors=['#ad88fc','#37ce8e','#f38b63']
const chart=computed(()=>traceMods(props.frames,props.pin))
const points=computed(()=>chart.value.points)
const series=computed(()=>chart.value.series.map(s=>({...s,name:s.name || props.title(s.owner)})))
watch(()=>props.frames,()=>{hover.value=-1})
const maximum=computed(()=>Math.max(1000,...points.value.map(p=>Math.max(p.root,...p.lines))))
const marks=computed(()=>points.value.flatMap((p,i)=>p.pressed||p.marker?[i]:[]))
const position=computed(()=>{
  if(props.selected) {
    const index=points.value.findIndex(f=>f.at===props.selected.at && f.cycle===props.selected.cycle)
    if(index>=0)return index
  }
  if(hover.value>=0 && hover.value<points.value.length)return hover.value
  return points.value.reduce((best,f,i)=>f.root>points.value[best].root?i:best,0)
})
const cursor=computed(()=>points.value[position.value])
const x=i=>points.value.length<=1 ? 500 : i*1000/(points.value.length-1)
const y=us=>144-138*us/maximum.value
const path=key=>points.value.map((p,i)=>(i?'L':'M')+x(i).toFixed(2)+' '+y(key==='root'?p.root:p.lines[key]).toFixed(2)).join(' ')
const rootPath=computed(()=>path('root'))
const lines=computed(()=>series.value.map((_,i)=>path(i)))
const shade=computed(()=>points.value.length>1 ? rootPath.value+' L1000 144 L0 144 Z':'')
function fromEvent(e){
  const rect=e.currentTarget.getBoundingClientRect()
  return Math.max(0,Math.min(points.value.length-1,Math.round((e.clientX-rect.left)/rect.width*(points.value.length-1))))
}
function choose(i){
  const p=props.frames[i]
  if(!p)return
  hover.value=-1
  emit('pick',p)
}
</script>
