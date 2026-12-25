<template>
  <div class="relative mt-2 select-none text-text-dim" data-startup-trend @mouseleave="hover=null">
    <div class="flex items-center justify-between gap-2">
      <strong class="truncate text-xs text-text-main">{{ label }}</strong>
      <span v-if="point" class="shrink-0 text-[11px] tabular-nums">{{ stamp(point.started) }} · <b class="text-accent-primary">{{ duration(point.value) }}</b></span>
    </div>
    <div class="relative mt-2 h-[78px] border-b border-border-base/15">
      <svg viewBox="0 0 320 78" preserveAspectRatio="none" class="absolute inset-0 h-full w-full overflow-visible" aria-hidden="true">
        <path v-for="y in [6,36,66]" :key="y" :d="'M0 '+y+' H320'" stroke="currentColor" opacity=".2" stroke-dasharray="3 4"/>
        <path v-for="(p,i) in segments" :key="i" :d="p+' V78 H'+start(p)+' Z'" fill="url(#startup-fill)"/>
        <defs>
          <linearGradient id="startup-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="currentColor" class="text-accent-primary" stop-opacity=".26"/>
            <stop offset="100%" stop-color="currentColor" class="text-accent-primary" stop-opacity=".01"/>
          </linearGradient>
        </defs>
        <path v-for="line in segments" :key="line" :d="line" stroke="currentColor" fill="none" class="text-accent-primary" stroke-width="2.3" vector-effect="non-scaling-stroke"/>
      </svg>
      <button v-for="item in chart" :key="item.id" type="button" data-boot-dot
        class="group absolute inset-y-0 flex -translate-x-1/2 justify-center hover:bg-accent-primary/5"
        :style="{left:(item.x/3.2)+'%',width:(95/chart.length)+'%'}"
        :aria-label="stamp(item.started)+' '+duration(item.value)" :aria-pressed="current.id===item.id"
        @focus="hover=item.id" @blur="hover=null" @mouseenter="hover=item.id" @click="$emit('select',item.id)">
        <i class="absolute top-0 bottom-0 w-px border-l border-dashed border-accent-primary/40" v-if="item.id===point?.id"/>
        <i class="absolute size-2 -translate-y-1/2 rounded-full border-2 transition-transform group-hover:scale-150"
          :class="item.value==null?'border-text-dim/50 bg-bg-surface':item.id===current.id?'border-accent-primary bg-bg-surface ring-4 ring-accent-primary/20':'bg-accent-primary border-bg-surface'"
          :style="{top:item.y+'px'}"/>
      </button>
    </div>
    <div class="mt-1 flex justify-between gap-2 text-[10px]">
      <span>{{ stamp(chart[0]?.started) }}</span><span>{{ stamp(chart.at(-1)?.started) }}</span>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { duration, series, stamp } from './startup.js'

const props=defineProps({history:Array,current:Object,row:Object,label:String})
defineEmits(['select'])
const hover=ref(null)
const chart=computed(()=>{
  const values=series(props.history,props.current,props.row)
  const maximum=Math.max(1,...values.map(entry=>entry.value??0))
  return values.map((item,index)=>({...item,
    x:Math.round((index+0.5)*320/values.length*10)/10,
    y:item.value==null?75:Math.round(70-61*item.value/maximum),
  }))
})
const point=computed(()=>chart.value.find(p=>p.id===(hover.value||props.current.id)))
const segments=computed(()=>{
  const result=[]
  let path=''
  for (const p of chart.value) {
    if (p.value==null) {
      if(path)result.push(path)
      path=''
    } else path+=(path?' L':'M')+p.x+' '+p.y
  }
  if(path)result.push(path)
  return result
})
function start(d){return d.substring(1,d.indexOf(' '))}
</script>
