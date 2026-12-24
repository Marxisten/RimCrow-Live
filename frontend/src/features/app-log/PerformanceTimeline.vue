<template>
  <section data-perf-root class="perf flex-1 min-h-0 overflow-y-auto custom-scrollbar bg-bg-inset text-text-main">
    <div class="perf-head">
      <div class="flex flex-wrap items-center gap-2">
        <button data-perf-refresh class="btn" :disabled="busy" @click="refresh">
          <RefreshCw :class="{'animate-spin':busy}" />{{ t('perf.refresh','刷新') }}
        </button>
        <button v-if="live" class="btn" :aria-pressed="following" @click="toggleFollow">
          <Radio />{{ following?t('perf.tracking','跟随中'):t('perf.follow','跟随最新') }}
        </button>
        <span v-if="view?.first" class="muted">{{ dateSpan }} · {{ displayClock(view.start) }} – {{ displayClock(view.end) }}</span>
      </div>
      <button class="btn" role="switch" :aria-checked="!!sampling.enabled" data-perf-sampling
        :disabled="configuring || (!sampling.available && !sampling.enabled)" @click="switchSampling">
        <MousePointer2/>{{ t('perf.sample','点击采样') }}
        <span class="switch"><i/></span>
        {{ sampling.enabled ? t('perf.enabled','开') : t('perf.disabled','关') }}
      </button>
    </div>
    <div class="sample-note" :class="{'text-accent-warn':notice}">
      <Info/><span>{{ notice || sampleNote }}</span>
    </div>

    <div v-if="loadError" class="state" data-perf-error><AlertTriangle/>{{ sourceError }}</div>
    <div v-else-if="!view" class="state"><LoaderCircle class="animate-spin"/>{{ t('perf.loading','正在读取时间记录…') }}</div>
    <template v-else>
      <div class="range-row">
        <div class="flex items-center gap-1 flex-wrap">
          <button v-for="r in ranges" :key="r.key" class="choice" :aria-pressed="range===r.key"
            :disabled="busy || r.key==='game' && !view.latestGame" @click="setRange(r.key)">{{ r.title }}</button>
          <button class="choice" data-perf-zoom :disabled="busy || !point" :aria-pressed="range==='zoom'" @click="setRange('zoom')"><ZoomIn/>±30s</button>
        </div>
        <span class="muted" v-if="view.limited || reduced">{{ t('perf.reduced','已保留各时段的极值，放大可看细节') }}</span>
      </div>
      <div v-if="!metric" class="state">
        <Activity/>
        <span>{{ !view.timed ? t('perf.noClock','这份日志没有可用的时间记录。请切换到带时间的 Player.log 或历史归档。') :
          t('perf.noPoints','这段时间没有记录到性能数据或报错。可切到全程查看。') }}</span>
      </div>
      <template v-else>
        <div class="metric-list">
          <button v-for="m in metrics" :key="m" :data-perf-metric="m" :aria-pressed="metric===m"
            :style="{'--line':color(m)}" @click="setMetric(m)">
            <span class="metric-name">{{ names[m] }}</span>
            <svg viewBox="0 0 78 25" preserveAspectRatio="none" aria-hidden="true">
              <path v-if="mini[m].path" :d="mini[m].path" fill="none" stroke="currentColor" stroke-width="1.5"/>
              <circle v-else cx="39" cy="13" r="2.7" fill="currentColor"/>
              <line v-if="point" :x1="miniCursor" :x2="miniCursor" y1="1" y2="24" stroke="currentColor" stroke-opacity=".45"/>
            </svg>
            <strong>{{ mini[m].value }} <small>{{ units[m] }}</small></strong>
          </button>
        </div>
        <div class="chart-wrap" ref="area" :style="{'--line':color(metric)}">
          <div class="chart-head">
            <div class="flex items-baseline flex-wrap gap-x-2">
              <b class="text-text-main">{{ names[metric] }}</b>
              <span class="metric-value">{{ valueOf(cursor) }}</span>
              <span class="muted">{{ displayClock(cursor[0],true) }}</span>
            </div>
            <div class="flex flex-wrap items-center gap-1">
              <button class="btn" data-perf-peak @click="choose(peakIndex(points,metric))">{{ metric==='commit'?t('perf.min','最低点'):t('perf.max','最高点') }}</button>
              <button class="btn" data-perf-prev :disabled="index<=0" :aria-label="t('perf.prev','上一个点')" @click="choose(index-1)"><ChevronLeft/></button>
              <span class="tabular-nums muted">{{ index+1 }} / {{ points.length }}</span>
              <button class="btn" data-perf-next :disabled="index>=points.length-1" :aria-label="t('perf.next','下一个点')" @click="choose(index+1)"><ChevronRight/></button>
            </div>
          </div>
          <svg data-perf-chart class="main-chart" :viewBox="'0 0 '+width+' 164'" tabindex="0" role="slider"
            :aria-label="names[metric]" :aria-valuemin="1" :aria-valuemax="points.length" :aria-valuenow="index+1"
            :aria-valuetext="displayClock(point[0],true)+' '+valueOf(point)"
            @pointermove="hover=hit($event)" @pointerleave="hover=-1" @click="choose(hit($event))"
            @keydown.left.prevent="choose(index-1)" @keydown.right.prevent="choose(index+1)"
            @keydown.home.prevent="choose(0)" @keydown.end.prevent="choose(points.length-1)">
            <g v-for="n in [0,1,2,3]" :key="n">
              <line :x1="scale.left" :x2="scale.right" :y1="grid(n)" :y2="grid(n)" class="grid-line"/>
              <text :x="scale.left-8" :y="grid(n)+4" text-anchor="end">{{ tickValue(n) }}</text>
            </g>
            <text v-for="(time,i) in ticks" :key="i" :x="scale.x(time)" y="155"
              :text-anchor="!i?'start':i===ticks.length-1?'end':'middle'">{{ displayClock(time) }}</text>
            <path :d="linePath" fill="none" stroke="currentColor" stroke-width="2.25" stroke-linejoin="round" :stroke-dasharray="sparse?'5 4':undefined"/>
            <g v-if="points.length<=200">
              <circle v-for="(p,j) in points" :key="j" :cx="scale.x(p[0])" :cy="scale.y(p[1])" :r="points.length>80 ? 2.1 : 3.5" fill="currentColor"/>
            </g>
            <path :d="'M'+scale.x(point[0])+' '+scale.top+'V'+scale.bottom" stroke="currentColor" stroke-width="1.5" opacity=".75"/>
            <circle :cx="scale.x(point[0])" :cy="scale.y(point[1])" r="7" fill="var(--color-bg-inset)" stroke="currentColor" stroke-width="3"/>
            <circle v-if="hover>=0" :cx="scale.x(cursor[0])" :cy="scale.y(cursor[1])" r="5.2" stroke="var(--color-text-main)" fill="currentColor"/>
          </svg>
          <div class="chart-note">{{ metricHint }}</div>
        </div>
        <div class="context-bar">
          <div data-perf-current class="flex min-w-0 flex-wrap items-center gap-2">
            <Crosshair class="text-accent-primary"/><b>{{ displayClock(point[0],true) }}</b>
            <span :style="{color:color(metric)}">{{ valueOf(point) }}</span>
            <b v-if="metric==='click'" class="target">{{ targetLabel(point[3]) }}</b>
            <span v-else-if="point[2]>0" class="muted">#{{ point[2] }}</span>
          </div>
          <label>{{ t('perf.near','附近日志') }}
            <select v-model.number="radius" data-perf-radius @change="inspect">
              <option v-for="s in [2,5,15,30,60]" :key="s" :value="s">±{{ s }}s</option>
            </select>
          </label>
        </div>
        <div v-if="contextError" class="state" data-perf-error><AlertTriangle/>{{ sourceError }}</div>
        <div v-else-if="!context" class="state"><LoaderCircle class="animate-spin"/></div>
        <template v-else>
          <div v-if="context.maxFrame || context.nearClicks?.length || context.omitted" class="context-meta">
            <span v-if="context.maxFrame">{{ t('perf.localMax','附近最大帧间隔') }} {{ formatAmount(context.maxFrame[1]) }} ms</span>
            <span v-for="p in context.nearClicks" :key="p[2]">{{ displayClock(p[0],true) }} · {{ targetLabel(p[3]) }} · {{ formatAmount(p[1]) }} ms</span>
            <span v-if="context.omitted">{{ t('perf.omitted','仅显示邻近记录，另有 {n} 条',{n:context.omitted}) }}</span>
          </div>
          <div data-perf-rows class="rows custom-scrollbar" ref="rows">
            <div v-if="!context.rows.length" class="state">{{ t('perf.quiet','这段时间没有带时间戳的日志。可扩大时间范围。') }}</div>
            <div v-for="e in grouped" :key="e.line" class="entry" :class="[e.level,{focus:e.line===focusLine}]" :data-line="e.line">
              <span class="time">{{ displayClock(e.at,true) }}</span>
              <details class="break-words min-w-0">
                <summary><b v-if="kinds[e.kind]">{{ kinds[e.kind] }}</b><strong v-if="e.repeats>1" class="mr-2">×{{ e.repeats }}</strong>{{ describe(e) }}</summary>
                <button v-for="each in e.others" :key="each.line" class="raw mr-2" @click="go(each)">#{{ each.line }}<ArrowUpRight/></button>
                <pre>{{ e.message }}{{ e.details ? '\n'+e.details : '' }}</pre>
              </details>
              <button class="raw" data-perf-raw @click="go(e)"><span>#{{ e.line }}</span><ArrowUpRight/></button>
            </div>
          </div>
        </template>
      </template>
    </template>
  </section>
</template>

<script setup>
import {computed, nextTick, onBeforeUnmount, onDeactivated, onMounted, ref, shallowRef, watch} from 'vue'
import {Activity, AlertTriangle, ArrowUpRight, ChevronLeft, ChevronRight, Crosshair, Info, LoaderCircle, MousePointer2, Radio, RefreshCw, ZoomIn} from 'lucide-vue-next'
import {t} from '../../shared/i18n.js'
import {useAppStore} from '../../app/stores/appStore'
import {useModStore} from '../mod/stores/modStore'
import {useTitleStore} from '../mod/stores/titleStore'
import {listModTitle} from '../mod/lib/modTitles.js'
import {axis, closest, defaultMetric, displayClock, formatAmount, groupContext, metricOrder, peakIndex, rangeArgs, timelinePath, units} from './performanceTimeline.js'

const props=defineProps({profile:String, filename:String, live:Boolean, restore:Object})
const emit=defineEmits(['raw'])
const app=useAppStore(), inventory=useModStore(), titles=useTitleStore()
const busy=ref(false), configuring=ref(false), following=ref(false)
const view=shallowRef(null), context=shallowRef(null), sampling=ref({})
const loadError=ref(false), contextError=ref(false), notice=ref('')
const area=ref(), rows=ref(), width=ref(720), radius=ref(5)
const range=ref('game'), metric=ref(''), index=ref(0), hover=ref(-1)
let alive=true, timer, resize, revision=0, inspectId=0, settingsId=0, zoomAt=0
const names=computed(()=>({
  frame:t('perf.frame','帧间隔'), click:t('perf.click','点击附近'), vram:t('perf.vram','显存腾挪'),
  rise:t('perf.rise','内存突增'), private:t('perf.private','游戏私有内存'), commit:t('perf.commit','剩余提交额度'),
  stall:t('perf.stall','主线程无响应'), ui:t('perf.ui','界面记录'), errors:t('perf.errors','每秒报错'), warnings:t('perf.warnings','每秒警告'),
}))
const kinds=computed(()=>({
  uiTexture:t('perf.uiTexture','界面贴图'), pawnTexture:t('perf.pawnTexture','角色绘制'),
  gpuFallback:t('perf.fallback','显存分配失败'), texture:t('perf.texture','贴图腾挪'),
  memory:t('perf.rise','内存突增'), stall:t('perf.stall','主线程无响应'),
  ui:t('perf.ui','界面记录'), warning:t('perf.warn','警告'), error:t('perf.error','报错'),
}))
const ranges=computed(()=>[
  {key:'game',title:t('perf.game','最近开局')},{key:'all',title:t('perf.all','全程')},{key:'recent',title:t('perf.recent','近 5 分钟')},
])
const metricHint=computed(()=>{
  const key=metric.value
  if(key==='click')return t('perf.clickHint','点击当帧及随后 0.5 秒的最长帧间隔。选中对象只作线索，不能据此判定原因。')
  if(key==='frame')return t('perf.frameHint','每秒保留游戏前台的最大帧间隔，切出窗口时暂停。点选峰值查看附近记录。')
  if(key==='vram')return t('perf.vramHint','显存不足时移出的贴图量。虚线连接离散事件，不代表持续占用或耗时。')
  if(key==='stall')return t('perf.stallHint','同一次无响应只显示一个点，恢复后使用完整时长。≥ 代表仍未收到恢复记录。')
  if(key==='ui')return t('perf.uiHint','每秒含界面调用的日志条数。仅统计日志，无法推算点击次数或耗时。')
  if(units[key]==='/s')return t('perf.countHint','按日志时间每秒统计，重复报错计入总数。日志量不能直接换算成卡顿时长。')
  return t('perf.memHint','仅显示 WPP 报告内存突增时的读数。虚线之间没有连续采样。')
})
const sampleNote=computed(()=>{
  if(!sampling.value.available && sampling.value.reason){
    return ({version:t('perf.version','点击采样支持 RimWorld 1.7。仍可回看带时间的日志。'),
      tools:t('perf.tools','开启「使用辅助工具模组」后可配置点击采样。'),
      companion:t('perf.companion','未找到可用的 RimCrow 辅助模组，仍可回看现有日志。'),
      payload:t('perf.payload','此版本未带采样器，仍可回看现有日志。')})[sampling.value.reason]
  }
  if(sampling.value.enabled) return t('perf.onNote','下次启动并加载 RimCrow 辅助模组后采样。帧间隔、点击时间、选中项的定义名与来源包名仅保存在本机。')
  return t('perf.offNote','点击采样默认关闭。开启后下次进游戏生效，仅记录帧间隔和点击时的选中项，适用于共用辅助模组的环境。')
})
const sourceError=computed(()=>t('perf.changed','日志已轮换或读取失败。请刷新回看，或选择历史归档。'))
const dateSpan=computed(()=>{
  const day=n=>new Date(n).toISOString().slice(0,10)
  return day(view.value.start)===day(view.value.end)?day(view.value.start):day(view.value.start)+' – '+day(view.value.end)
})
const metrics=computed(()=>metricOrder.filter(k=>view.value?.series[k]?.length))
const points=computed(()=>view.value?.series[metric.value]||[])
const reduced=computed(()=>view.value?.counts?.[metric.value]>points.value.length)
const point=computed(()=>points.value[index.value])
const cursor=computed(()=>points.value[hover.value]||point.value)
const scale=computed(()=>axis(points.value,view.value.start,view.value.end,width.value,metric.value))
const sparse=computed(()=>units[metric.value]!=='/s' && metric.value!=='frame')
const linePath=computed(()=>timelinePath(points.value,scale.value,metric.value))
const ticks=computed(()=>{
  const a=scale.value,n=Math.min(8,Math.max(1,Math.floor((a.right-a.left)/112)))
  return Array.from({length:n+1},(_,i)=>a.start+(a.end-a.start)*i/n)
})
function tickValue(n){const {max,min}=scale.value;return formatAmount(min+(max-min)*n/3)}
function grid(n){const {top,bottom}=scale.value;return bottom-(bottom-top)*n/3}
function color(k){
  const tone=({click:'primary',frame:'success',vram:'warn',rise:'cool',stall:'danger',errors:'danger',warnings:'warn',commit:'warn',private:'cool',ui:'primary'})[k]
  return 'var(--color-accent-'+tone+')'
}
function valueOf(p){
  return (metric.value==='stall'&&p[3]==='open'?'≥ ':'')+formatAmount(p[1])+' '+units[metric.value]
}
function targetLabel(value=''){
  const [type,...id]=value.split(':')
  const kind=({thing:t('perf.thing','物品'),tab:t('perf.tab','菜单'),research:t('perf.research','研究'),build:t('perf.build','建造')})[type]
  if(!kind || !id[0])return t('perf.noTarget','选中项未知')
  if(id.length!==2 || !/^[\w.-]+$/.test(id[1]))return kind+' · '+id.join(':')
  const packageId=id[1]
  const mod=inventory.inventoryProfileId===props.profile ? inventory.allModsMap.get(packageId.toLowerCase()) : null
  const title=mod && !mod.isMissing ? listModTitle(mod,titles.chinese) : ''
  const source=title && title!==packageId ? title+' ('+packageId+')' : packageId
  return kind+' · '+id[0]+' · '+t('perf.owner','定义来源')+' '+source
}
function describe(e){
  if(e.kind==='error' && e.message.includes('MissingMethodException')){
    const method=e.message.match(/(?:!!\d |'|\s)(\w+(?:\.\w+){2,})\(/)?.[1]
    const frame=String(e.details||'').split('\n').map(l=>l.trim().match(/^at ([\w.+]+)\(/)?.[1])
      .find(s=>s && !/^(?:System|UnityEngine|MonoMod|Verse|RimWorld|Waylith)\./.test(s))
    if(frame&&method)return t('perf.missing','方法缺失')+' · '+method+' · '+frame
  }
  const moved=e.message.match(/moved ([\d.]+) (\w+) of textures out/)
  if(moved){
    const memory=e.details?.match(/driver ([\d.]+ GiB) used \/ ([\d.]+ GiB) budget/)
    return t('perf.moved','移出 {amount} 贴图后重试',{amount:moved[1]+' '+moved[2]})+(memory?' · '+memory[1]+' / '+memory[2]:'')
  }
  if(e.kind==='memory'){
    const m=e.message.match(/\+([\d,]+)MB.*?Private ([\d,]+)MB.*?남은 커밋 ([\d,]+)MB/)
    if(m)return '+'+m[1]+' MB · '+names.value.private+' '+m[2]+' MB · '+names.value.commit+' '+m[3]+' MB'
  }
  if(e.kind==='stall'){
    const m=e.message.match(/(?:응답 없음|응답 없던 시간)\s*([\d.]+)초/)
    if(m)return (e.message.includes('다시 돎')?'':'≥ ')+m[1]+' s'
  }
  return e.message.replace(/<\/?(?:color|b|i|size)(?:=[^>]+)?>/gi,'').slice(0,260)
}
const miniCursor=computed(()=>78*(point.value[0]-scale.value.start)/(scale.value.end-scale.value.start))
const mini=computed(()=>{
  const result={}, v=view.value
  for(const k of metrics.value){
    const pts=v.series[k],p=pts[peakIndex(pts,k)],a=axis(pts,v.start,v.end,300,k)
    const small={...a,bottom:23,x:n=>78*(n-a.start)/(a.end-a.start),y:n=>23-21*(n-a.min)/(a.max-a.min)}
    result[k]={value:formatAmount(p[1]),path:pts.length>1?timelinePath(pts,small,k):''}
  }
  return result
})
const focusLine=computed(()=>{
  if(point.value?.[2]>0)return point.value[2]
  const list=context.value?.rows||[]
  return list.reduce((best,e)=>!best || Math.abs(e.at-point.value[0])<Math.abs(best.at-point.value[0]) ? e : best,null)?.line
})
const grouped=computed(()=>groupContext(context.value?.rows||[],focusLine.value))
function hit(event){
  const rect=event.currentTarget.getBoundingClientRect()
  return closest(points.value,scale.value,(event.clientX-rect.left)*width.value/rect.width,(event.clientY-rect.top)*164/rect.height)
}
function choose(i){
  if(!points.value[i])return
  stopFollow()
  hover.value=-1
  index.value=i
  void inspect()
}
function setMetric(key){
  metric.value=key
  choose(peakIndex(points.value,key))
}
function setRange(key){
  stopFollow()
  range.value=key
  zoomAt=point.value?.[0]||0
  void load(true)
}
function go(e){
  stopFollow()
  emit('raw',{filename:props.filename,line:e.line,session:view.value.session,seconds:radius.value,
    pointLine:point.value[2],metric:metric.value,range:range.value,zoomAt})
}
async function inspect(){
  const seq=++inspectId
  const p=point.value
  context.value=null
  contextError.value=false
  if(!p)return
  try{
    const result=await window.pywebview.api.performance_context(props.profile,props.filename,view.value.session,p[2],radius.value)
    if(!alive||seq!==inspectId)return
    if(result?.status!=='success'||!Array.isArray(result.data?.rows))throw new Error('changed')
    context.value=result.data
    await nextTick()
    if(!alive||seq!==inspectId)return
    const anchor=rows.value?.querySelector('.focus')
    if(anchor) rows.value.scrollTop=anchor.offsetTop-(rows.value.clientHeight-anchor.clientHeight)/2
  }catch{
    if(alive && seq===inspectId){contextError.value=true;stopFollow()}
  }
}
async function load(keep=false, restore=null){
  const seq=++revision
  inspectId++
  const old=restore?.pointLine ?? point.value?.[2], session=restore?.session ?? view.value?.session
  if(restore){
    range.value=restore.range
    zoomAt=restore.zoomAt
    radius.value=restore.seconds
  }
  busy.value=true
  loadError.value=false
  try{
    if(!props.filename)throw new Error('empty')
    const [from,to]=rangeArgs(range.value,zoomAt)
    const res=await window.pywebview.api.performance_timeline(props.profile,props.filename,from,to)
    if(!alive || seq!==revision)return
    if(res?.status!=='success'||!res.data)throw new Error('changed')
    if(range.value==='game'&&!res.data.latestGame)range.value='all'
    const same=keep && res.data.session===session
    if(!same && (restore || range.value==='zoom')){
      range.value='game'
      zoomAt=0
      return await load()
    }
    const previous=restore?.metric || metric.value
    view.value=res.data
    hover.value=-1
    metric.value=(same||following.value) && metrics.value.includes(previous) ? previous : defaultMetric(view.value)
    const found=same?points.value.findIndex(p=>p[2]===old):-1
    index.value=following.value ? points.value.length-1 : found>=0?found:peakIndex(points.value,metric.value)
    await inspect()
  }catch{
    if(alive && seq===revision){loadError.value=true;view.value=null;stopFollow()}
  }finally{
    if(alive && seq===revision)busy.value=false
  }
}
function refresh(){stopFollow();void load(true)}
function stopFollow(){following.value=false;clearInterval(timer)}
function toggleFollow(){
  if(following.value)return stopFollow()
  following.value=true
  range.value='recent'
  void load(true)
  timer=setInterval(()=>{if(alive&&!busy.value&&!document.hidden)void load(true)},4000)
}
async function switchSampling(e){
  const seq=++settingsId
  configuring.value=true
  notice.value=''
  try{
    const res=await window.pywebview.api.performance_sampling(props.profile,e ? !sampling.value.enabled : null)
    if(!alive||seq!==settingsId)return
    if(res?.status!=='success')throw new Error('failed')
    sampling.value=res.data
    if(e)notice.value=sampling.value.enabled?t('perf.armed','已开启。下次进入游戏并加载 RimCrow 辅助模组后开始记录。'):
      t('perf.disarmed','下次启动停止采样，已有记录仍可回看。')
  }catch{
    if(alive&&seq===settingsId)notice.value=t('perf.notSaved','无法确认采样设置，请检查辅助模组和文件权限。')
  }finally{
    if(alive&&seq===settingsId)configuring.value=false
  }
}
watch(area,node=>{
  resize?.disconnect()
  if(node){
    const measure=()=>{width.value=Math.max(240,Math.round(node.clientWidth-24))}
    resize=new ResizeObserver(measure)
    resize.observe(node)
    measure()
  }
},{flush:'post'})
watch([()=>props.filename,()=>props.profile],()=>{
  stopFollow()
  range.value='game'
  view.value=null
  metric.value=''
  context.value=null
  void load()
  void switchSampling()
})
watch(()=>app.settings.enable_tool_mods,()=>{void switchSampling()})
onMounted(()=>{void load(!!props.restore,props.restore);void switchSampling()})
onDeactivated(stopFollow)
onBeforeUnmount(()=>{alive=false;stopFollow();resize?.disconnect()})
</script>

<style scoped>
.perf{container-type:inline-size;padding:12px 16px 14px;font-family:inherit;font-size:13px}
.perf-head,.chart-head,.range-row,.context-bar{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.perf button,.perf select{cursor:pointer;transition:background .15s,color .15s,border-color .15s}
.perf button:disabled{opacity:.45;cursor:default}
.perf button:focus-visible,.main-chart:focus-visible{outline:2px solid var(--color-accent-primary);outline-offset:2px}
.perf .lucide{width:15px;height:15px;flex-shrink:0}
.btn,.choice,select{display:inline-flex;gap:6px;align-items:center;justify-content:center;min-height:28px;padding:4px 9px;border:1px solid color-mix(in srgb,var(--color-text-main) 13%,transparent);border-radius:7px;background:var(--color-bg-surface);font-size:12px;color:var(--color-text-soft)}
.choice{background:none;border-color:transparent}
.perf button:not(:disabled):hover,.btn[aria-pressed=true],.choice[aria-pressed=true],.btn[aria-checked=true]{color:var(--color-accent-primary);border-color:color-mix(in srgb,currentColor 35%,transparent);background:color-mix(in srgb,currentColor 9%,transparent)}
.switch{width:29px;padding:3px;border-radius:12px;background:color-mix(in srgb,var(--color-text-dim) 30%,transparent)}
.switch i{display:block;background:currentColor;border-radius:50%;width:10px;height:10px}
[aria-checked=true] .switch i{margin-left:auto}
[aria-checked=true] .switch{background:color-mix(in srgb,var(--color-accent-primary) 24%,transparent)}
.muted,.chart-note,.sample-note,.context-meta,.time,.state{color:var(--color-text-dim);font-size:12px}
.sample-note,.context-meta{display:flex;align-items:center;gap:6px;line-height:1.5;margin:8px 0}
.sample-note.text-accent-warn{color:var(--color-accent-warn)}
.context-meta{flex-wrap:wrap;gap:6px 18px}
.range-row{border-top:1px solid color-mix(in srgb,var(--color-text-main) 9%,transparent);padding-top:7px}
.metric-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(110px,100%),1fr));gap:6px;margin:8px 0}
.metric-list button{min-width:0;display:grid;align-items:center;gap:3px;text-align:left;color:var(--line);border:1px solid color-mix(in srgb,var(--line) 12%,transparent);border-radius:9px;background:color-mix(in srgb,var(--line) 4%,transparent);padding:8px 10px}
.metric-list button[aria-pressed=true],.metric-list button:not(:disabled):hover{color:var(--line);border-color:var(--line);background:color-mix(in srgb,var(--line) 12%,transparent)}
.metric-name{font-weight:600;line-height:1.25;color:var(--color-text-main);font-size:12px;overflow-wrap:anywhere}
.metric-list strong{font-variant-numeric:tabular-nums;font-size:14px;white-space:nowrap}
.metric-list small{font-weight:400;font-size:11px}
.metric-list svg{width:100%;height:22px;overflow:visible}
.chart-wrap{border:1px solid color-mix(in srgb,var(--line) 20%,transparent);background:color-mix(in srgb,var(--line) 3%,transparent);border-radius:10px;padding:9px 12px;color:var(--line)}
.chart-head .metric-value{font-weight:700;font-size:16px}
.main-chart{height:auto;width:100%;cursor:crosshair;touch-action:pan-y;display:block}
.main-chart text{font-size:11px;fill:var(--color-text-dim)}
.grid-line{stroke:color-mix(in srgb,var(--color-text-main) 13%,transparent);stroke-dasharray:3 5}
.chart-note{line-height:1.5}
.context-bar{margin:10px 0;gap:6px}
.context-bar label,.raw{display:inline-flex;align-items:center;gap:7px;font-size:12px}
.target{overflow-wrap:anywhere}
.rows{position:relative;overflow:auto;min-height:96px;max-height:clamp(165px,32vh,440px);border:1px solid color-mix(in srgb,var(--color-text-main) 10%,transparent);border-radius:10px}
.entry{display:grid;align-items:baseline;grid-template-columns:auto 1fr auto;gap:10px;padding:7px 10px;color:var(--color-text-soft);border-left:3px solid transparent}
.entry+.entry{border-top:1px solid color-mix(in srgb,var(--color-text-main) 7%,transparent)}
.entry.focus{border-left-color:var(--color-accent-primary);background:color-mix(in srgb,var(--color-accent-primary) 12%,transparent)}
.entry details summary{cursor:pointer;overflow-wrap:anywhere;line-height:1.5}
.entry details b{margin-right:9px;color:var(--color-accent-primary)}
.entry.ERROR details b{color:var(--color-accent-danger)}
.entry.WARNING details b{color:var(--color-accent-warn)}
.entry pre{white-space:pre-wrap;overflow-wrap:anywhere;margin:6px 0 0;padding:8px;color:var(--color-text-soft);background:var(--color-bg-surface);font-size:12px;border-radius:6px}
.raw{gap:3px;color:var(--color-accent-primary);padding:2px;border-radius:4px}
.state{display:flex;gap:9px;align-items:center;justify-content:center;padding:28px 14px}
@container (max-width:750px){
 .metric-list{grid-template-columns:repeat(auto-fit,minmax(105px,1fr))}
 .metric-list button{padding:5px 7px}
 .metric-list svg{display:none}
 .entry{gap:5px;grid-template-columns:1fr auto}
 .entry details{grid-row:2;grid-column:1/-1}
 .time,.raw{font-size:11px}
}
</style>
