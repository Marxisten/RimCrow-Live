<template>
  <section class="boot flex h-full min-h-0 flex-col gap-3 px-5 pb-4 text-xs" data-startup-profile>
    <div class="flex shrink-0 flex-wrap items-center gap-2">
      <label v-if="current" class="choice">
        <History class="size-4 text-accent-primary"/>{{ t('startup.inspect','当前') }}
        <select data-startup-session :value="current.id" @change="load($event.target.value)">
          <option v-for="item in view.history" :key="item.id" :value="item.id">{{ option(item) }}</option>
        </select>
      </label>
      <label v-if="older.length" class="choice">
        <ArrowRightLeft class="size-4 text-text-dim"/>{{ t('startup.compare','对照') }}
        <select data-startup-compare :value="previous?.id" @change="load(current.id,$event.target.value)">
          <option v-for="item in older" :key="item.id" :value="item.id">{{ option(item) }}</option>
        </select>
      </label>
      <button class="control" data-startup-refresh type="button" @click="load()" :disabled="reading" :title="t('startup.latest','刷新并查看最近一次')">
        <RefreshCw class="size-3.5" :class="{'animate-spin':reading}"/>{{ t('dubs.retry','刷新') }}
      </button>
      <button type="button" data-startup-enable class="control ml-auto" role="switch" :aria-checked="!!status.enabled"
        :class="{'text-accent-success!':status.enabled}" :title="enableTip"
        :disabled="editing || !status.available || (!status.enabled && !installedLP)" @click="state(!status.enabled)">
        <ToggleRight v-if="status.enabled" class="size-5"/><ToggleLeft v-else class="size-5"/>
        {{ t('startup.enable','记录逐 Mod 耗时') }}
      </button>
      <button type="button" class="control text-accent-special!" data-startup-analyze :title="t('startup.aiTip','仅发送这两次启动的数字摘要、变更类型和最多 16 个相关 Mod ID。')"
        :disabled="!canAnalyze || analyzing || reading" @click="analyze">
        <Sparkles class="size-4"/>{{ analyzing?t('dubs.aiBusy','分析中…'):t('startup.ai','AI 分析启动') }}
      </button>
    </div>

    <div v-if="error || setupError || aiError" role="alert" class="notice text-accent-danger">{{ error || setupError || aiError }}</div>
    <div v-if="status.live" class="notice" :class="live?'text-accent-primary':'text-accent-warn'" data-startup-live>
      <Clock3 class="size-4 shrink-0"/>
      <strong>{{ live?t('startup.loading','游戏启动中'):t('startup.interrupted','上次记录中断') }}</strong>
      <span>{{ stage(status.live.stage) }}</span>
      <b v-if="live" class="font-mono text-sm">{{ duration(status.live.stage_ms) }}</b>
      <span v-if="live" class="ml-auto">{{ t('startup.since','开始记录后') }} {{ duration(status.live.elapsed_ms) }} · {{ t('startup.wait','到达主菜单后显示逐项报告') }}</span>
    </div>
    <div v-if="notice" class="flex shrink-0 items-center gap-2 text-text-dim">
      <Info class="size-3.5 shrink-0 text-accent-primary"/><span>{{ notice }}</span>
      <button v-if="installedLP" class="ml-auto inline-flex shrink-0 items-center gap-1 text-accent-primary" @click="locate(lpId)">Loading Progress<Crosshair class="size-3.5"/></button>
    </div>
    <div v-if="advice" data-startup-advice class="notice text-accent-special">
      <Sparkles class="size-4 shrink-0"/>
      <button v-if="advice.focus" class="inline-flex shrink-0 items-center gap-1 font-bold" :disabled="!installed(advice.focus.owner)" @click="locate(advice.focus.owner)">
        {{ titleOf(advice.focus.owner) }} <Crosshair class="size-3.5"/>
      </button>
      <span class="text-text-soft">{{ advice.reason }} <b class="text-accent-special">{{ t('dubs.verify','建议验证') }}</b> {{ advice.next }}</span>
    </div>

    <div v-if="!current" class="grid flex-1 place-items-center overflow-auto" data-startup-empty>
      <div class="max-w-lg space-y-4 text-center">
        <Timer class="mx-auto size-12 text-accent-primary"/>
        <h3 class="text-lg font-bold">{{ reading?t('startup.reading','正在读取启动记录…'):t('startup.empty','尚无启动记录') }}</h3>
        <p v-if="!reading" class="text-sm leading-relaxed text-text-dim">{{ t('startup.guide','在当前清单启用 Loading Progress，打开「记录逐 Mod 耗时」后从 RimCrow 启动游戏。启动中可回来看阶段，到主菜单后自动生成排行。') }}</p>
      </div>
    </div>

    <template v-else>
      <div class="summary grid shrink-0 grid-cols-4 divide-x divide-border-base/10 rounded-xl border border-border-base/15 bg-bg-inset/50">
        <div>
          <span>{{ clockName }}</span><strong class="text-accent-primary" data-boot-elapsed>{{ duration(current.elapsed_ms) }}</strong>
          <small>{{ native?'Loading Progress':t('startup.marker','进程开始 → WPP 主菜单标记') }}</small>
        </div>
        <div>
          <span>{{ t('startup.delta','较对照') }}</span>
          <strong :class="tone(elapsedDelta)" data-boot-delta>{{ difference(elapsedDelta) }}</strong>
          <small>{{ priorText }}</small>
        </div>
        <div>
          <span>{{ current.manifest?t('startup.modCount','启动清单'):t('startup.recorded','记录的 Mod') }}</span>
          <strong data-boot-count>{{ count(current.count) }}</strong>
          <small>{{ changeSummary || t('startup.noListDiff','无可比的清单变化') }}</small>
        </div>
        <div>
          <span>{{ native?t('startup.slowest','归属耗时最高'):t('startup.longest','重复报错首尾跨度') }}</span>
          <strong :title="leader?.name" data-boot-max>{{ native?duration(leader?.ms):duration(repeat?.span_ms) }}</strong>
          <small :title="native?leader?.name:repeat?.key">{{ native?leader?.name||'—':repeat?.key||'—' }}</small>
        </div>
      </div>

      <div class="workspace grid min-h-0 flex-1 gap-3">
        <main class="card flex min-h-0 min-w-0 flex-col overflow-hidden">
          <div class="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-border-base/10 p-2.5">
            <button v-for="group in groups" :key="group.id" type="button" class="pill" :data-startup-filter="group.id"
              :aria-pressed="filter===group.id" @click="choose(group.id)">
              {{ group.label }} <span class="font-mono">{{ group.n }}</span>
            </button>
            <label class="ml-auto flex min-w-0 items-center gap-1 rounded-lg border border-border-base/15 bg-bg-inset px-2 py-1.5">
              <Search class="size-3.5 text-text-dim"/>
              <input data-startup-search v-model.trim="query" class="w-36 bg-transparent outline-none" :placeholder="t('startup.search','名称、包名或程序集')"/>
            </label>
          </div>
          <div class="flex shrink-0 flex-wrap items-center gap-2 bg-bg-inset/40 px-3 py-2 text-[11px] text-text-dim">
            <template v-if="filter==='changes' || flagKeys.includes(filter)">
              <button v-for="key in flagKeys" :key="key" :disabled="!totals[key]" class="hover:text-accent-primary disabled:opacity-40"
                :class="{'text-accent-primary':filter===key}" :data-change="key" @click="choose(filter===key?'changes':key)">
                {{ changes[key] }} {{ totals[key] }}
              </button>
            </template>
            <span v-else>{{ native ? t('startup.timeNote','加载线程与后台时间分列。后台任务可并行，不能相加。') : t('startup.intervalOnly','仅有清单和时间区间，本次没有逐 Mod 计时。') }}</span>
          </div>
          <div ref="scroll" class="min-h-0 flex-1 overflow-auto">
            <table class="w-full table-fixed text-left">
              <thead class="sticky top-0 z-10 bg-bg-surface text-text-dim">
                <tr><th v-for="col in columns" :key="col.key" :style="{width:col.w}">
                  <button type="button" class="inline-flex max-w-full items-center gap-0.5 text-left" :disabled="!col.sort" :data-boot-sort="col.key"
                    :class="{'text-accent-primary':sortKey===col.key}" @click="sort(col.key)">
                    {{ col.label }}<component v-if="sortKey===col.key" :is="desc?ArrowDown:ArrowUp" class="size-3.5 shrink-0"/>
                  </button>
                </th><th class="w-10"></th></tr>
              </thead>
              <tbody>
                <tr v-for="row in pageRows" :key="row.owner" :data-boot-row="row.owner"
                  :class="{'picked':focus?.owner===row.owner}" @click="focus=row">
                  <td>
                    <button class="block w-full truncate text-left font-semibold text-text-main" :title="row.name+' · '+row.owner">{{ row.name }}</button>
                    <div class="mt-0.5 truncate font-mono text-[10px] text-text-dim" :title="row.owner">{{ row.owner }}</div>
                  </td>
                  <td>
                    <div class="flex flex-wrap gap-1">
                      <span v-for="flag in flags(row)" :key="flag" class="tag" :class="flag==='removed'?'text-text-dim':'text-accent-primary'">{{ changes[flag] }}</span>
                      <span v-if="!flags(row).length" class="text-text-dim">—</span>
                    </div>
                  </td>
                  <template v-if="native">
                    <td class="font-mono text-accent-primary">
                      {{ duration(row.ms) }}
                      <div v-if="row.ms>0" class="mt-1 h-1 overflow-hidden rounded-full bg-bg-overlay/10">
                        <i class="block h-full rounded-full bg-accent-primary" :style="{width:barWidth(row.ms,leader.ms)}"/>
                      </div>
                    </td>
                    <td class="font-mono" :class="tone(row.delta_ms)">{{ difference(row.delta_ms) }}</td>
                    <td class="font-mono">{{ duration(row.worker_ms) }}</td>
                  </template>
                  <td v-else class="font-mono text-text-soft">{{ row.before??'—' }} → {{ row.index??'—' }}</td>
                  <td class="text-text-soft">
                    <div v-if="row.issues?.length" class="truncate text-accent-warn" :title="row.issues.map(issueText).join('\n')">
                      {{ issueText(row.issues[0]) }} {{ row.issues.length>1?'+'+(row.issues.length-1):'' }}
                    </div>
                    <span v-else-if="native" class="block truncate" :title="row.steps[0]?.[0]">{{ stage(row.steps[0]?.[0]) }}</span>
                    <span v-else class="text-text-dim">—</span>
                  </td>
                  <td><button v-if="installed(row.owner)" class="locate" :title="t('dubs.locate','在 Mod 列表定位')" data-boot-locate @click.stop="locate(row.owner)"><Crosshair class="size-4"/></button></td>
                </tr>
              </tbody>
            </table>
            <p v-if="!pageRows.length" class="p-8 text-center text-text-dim">{{ rows.length?t('startup.noResults','没有匹配的 Mod'):t('startup.noSnapshot','没有匹配的启动清单，无法核对具体 Mod。') }}</p>
          </div>
          <div class="flex shrink-0 items-center gap-2 border-t border-border-base/10 px-3 py-2 text-text-dim">
            <span class="mr-auto truncate">{{ native?t('startup.pick','选择一行查看细分耗时和历史曲线'):t('startup.hint','选择一行核对报错线索。新增或同名不等于导致变慢。') }}</span>
            <button :disabled="page<=1" @click="page--" :title="t('startup.prevPage','上一页')"><ChevronLeft class="size-4"/></button>
            <span class="font-mono">{{ page }} / {{ pages }}</span>
            <button :disabled="page>=pages" @click="page++" :title="t('startup.nextPage','下一页')"><ChevronRight class="size-4"/></button>
          </div>
        </main>


        <aside class="flex min-h-0 min-w-0 flex-col gap-3 overflow-auto pr-1">
          <section v-if="focus" class="card box border-accent-primary/35" data-startup-detail>
            <header>
              <b class="truncate" :title="focus.name">{{ focus.name }}</b>
              <button v-if="installed(focus.owner)" class="locate ml-auto" @click="locate(focus.owner)" :title="t('dubs.locate','在 Mod 列表定位')"><Crosshair class="size-4"/></button>
              <button @click="focus=null" :title="t('startup.collapse','收起详情')"><X class="size-4"/></button>
            </header>
            <p class="truncate font-mono text-[11px] text-text-dim" :title="focus.owner">{{ focus.owner }}</p>
            <div v-if="native" class="my-2 flex flex-wrap items-center gap-x-4 gap-y-1 font-mono">
              <b class="text-base text-accent-primary">{{ duration(focus.ms) }}</b>
              <span>{{ t('startup.compare','对照') }} {{ duration(focus.previous_ms) }}</span>
              <span :class="tone(focus.delta_ms)">{{ difference(focus.delta_ms) }}</span>
            </div>
            <p v-if="focus.index || focus.before" class="my-2 text-text-dim">{{ t('startup.position','加载位置') }} {{ focus.before ?? '—' }} → {{ focus.index ?? '—' }}</p>
            <p class="my-1 break-words text-accent-warn" v-for="issue in focus.issues" :key="issue.key">{{ issueText(issue) }} · #{{ issue.line }}</p>
            <p v-if="focus.issues?.some(i=>i.kind==='assembly')" class="mt-2 text-text-dim">{{ t('startup.names','新增或变更项中有与报错命名空间同名的 DLL，需要单独复测。') }}</p>
            <template v-for="block in breakdown" :key="block.label">
              <div v-if="block.rows?.length" class="mt-3">
                <p class="mb-2 font-bold">{{ block.label }}</p>
                <div v-for="[label,ms] in block.rows" :key="label" class="mb-1.5 flex items-center justify-between gap-2 text-text-soft">
                  <span class="truncate" :title="label">{{ stage(label) }}</span><span class="shrink-0 font-mono">{{ duration(ms) }}</span>
                </div>
              </div>
            </template>
            <p v-if="!native && !focus.issues?.length" class="text-text-dim">{{ t('startup.unmeasured','此项没有单独计时。启用记录后可在下一次启动完成时查看。') }}</p>
          </section>

          <section class="card box">
            <StartupTrend :current="current" :history="view.history" :row="native ? focus : null"
              :label="native && focus ? t('startup.modCurve','此 Mod 启动耗时') : t('startup.curve','启动耗时趋势')"
              @select="selectPoint"/>
            <p class="mt-1 text-[11px] text-text-dim">{{ t('startup.trendTip','点击记录查看。空心灰点代表缺测或计时口径不同。') }}</p>
          </section>

          <section v-if="stages.length" class="card box">
            <header><Layers class="size-4 text-accent-primary"/>{{ t('startup.stages','加载阶段') }}</header>
            <div v-for="entry in stages.slice(0,allStages ? stages.length : 6)" :key="entry.name" class="mt-2">
              <div class="mb-1 flex items-center gap-2">
                <span class="mr-auto truncate" :title="entry.name">{{ stage(entry.name) }}</span>
                <span v-if="entry.delta!=null" class="font-mono" :class="tone(entry.delta)">{{ difference(entry.delta) }}</span>
                <span class="shrink-0 font-mono text-text-main">{{ duration(entry.ms) }}</span>
              </div>
              <div class="h-1 overflow-hidden rounded-full bg-bg-overlay/10">
                <i class="block h-full rounded-full bg-accent-primary/80" :style="{width:barWidth(entry.ms,stages[0].ms)}"/>
              </div>
            </div>
            <button v-if="stages.length>6" class="mt-3 text-accent-primary" @click="allStages=!allStages">{{ allStages?t('startup.less','收起'):t('startup.more','展开全部阶段') }}</button>
          </section>
          <section v-if="repeat || signals.patch_ms" class="card box" data-startup-signals>
            <header><ScanSearch class="size-4 text-accent-warn"/>{{ t('startup.clues','时间线索') }}</header>
            <div v-if="repeat" class="mb-3 space-y-1.5">
              <p class="break-words font-mono text-text-main">{{ repeat.key }}</p>
              <p v-if="repeat.xml" class="text-accent-warn">{{ repeat.xml }} · {{ t('startup.matched','解析出错次数相同') }}</p>
              <div class="flex flex-wrap items-center gap-2 font-mono text-text-main">
                <b class="text-base">{{ duration(repeat.span_ms) }}</b>
                <span :class="tone(repeatDelta)" v-if="repeatDelta!=null">{{ difference(repeatDelta) }}</span>
                <span class="ml-auto text-text-dim">#{{ repeat.line }} – #{{ repeat.end_line }}</span>
              </div>
              <div v-if="repeatDelta!=null" class="space-y-1">
                <div v-for="entry in repeatBars" :key="entry.label" class="flex items-center gap-2 text-[11px]">
                  <span class="min-w-8 text-text-dim">{{ entry.label }}</span>
                  <div class="h-1.5 flex-1 rounded-full bg-bg-overlay/10"><i class="block h-full rounded-full" :class="entry.color" :style="{width:barWidth(entry.ms,repeatMax)}"/></div>
                  <span class="ml-auto font-mono">{{ duration(entry.ms) }}</span>
                </div>
              </div>
              <p class="leading-relaxed text-text-dim">{{ t('startup.gap','同类报错 {n} 次。首尾间隔包含等待和其他工作，不能归给单个 Mod。',{n:repeat.count}) }}</p>
            </div>
            <div v-if="signals.patch_ms" class="flex flex-wrap gap-2 border-t border-border-base/10 pt-2">
              <b class="mr-auto">XML Extensions</b><span class="font-mono text-text-soft">{{ duration(signals.patch_ms) }}</span>
              <p class="w-full text-[11px] text-text-dim">{{ t('startup.patchTotal','补丁操作累计 {n} 次，失败 {errors} 次。',{n:count(signals.patch_count),errors:signals.patch_failed}) }}</p>
            </div>
          </section>
          <section v-if="evidenceRows.length" class="card box">
            <header><FileWarning class="size-4 text-accent-warn"/>{{ t('startup.review','关联异常，建议复测') }}</header>
            <button v-for="row in evidenceRows.slice(0,10)" :key="row.owner" class="flex w-full items-center gap-2 border-b border-border-base/10 py-2 text-left last:border-b-0" @click="focus=row">
              <span class="min-w-0 flex-1">
                <strong class="block truncate text-text-main">{{ row.name }}</strong>
                <span class="block truncate text-[11px] text-text-dim">{{ issueText(row.issues[0]) }}</span>
              </span>
              <span v-if="row.added" class="tag text-accent-primary">{{ changes.added }}</span>
              <ChevronRight class="size-3.5"/>
            </button>
          </section>
          <p v-if="view.skipped || signals.limited" class="px-2 text-accent-warn">{{ t('startup.skipped','部分文件不完整或超过读取限制，已跳过。') }}</p>
        </aside>
      </div>
    </template>
  </section>
</template>

<script setup>
import { computed, nextTick, ref, shallowRef, watch } from 'vue'
import {
  ArrowDown, ArrowRightLeft, ArrowUp, ChevronLeft, ChevronRight, Clock3, Crosshair,
  FileWarning, History, Info, Layers, RefreshCw, ScanSearch, Search, Sparkles,
  Timer, ToggleLeft, ToggleRight, X,
} from 'lucide-vue-next'
import { t } from '../../shared/i18n.js'
import { useModStore } from '../mod/stores/modStore'
import { useTitleStore } from '../mod/stores/titleStore'
import { listModTitle } from '../mod/lib/modTitles.js'
import { useStartup } from './useStartup.js'
import { duration, difference, stamp, flags, flagKeys, rank, topStages, repeatDiff } from './startup.js'
import { stageNames, changeLabels, issueText } from './startupLabels.js'
import StartupTrend from './StartupTrend.vue'
import { useStartupMarks } from './startupMarks.js'

const props=defineProps({profile:String,visible:Boolean})
const mods=useModStore(), titles=useTitleStore()
const marks=useStartupMarks()
const jump=marks.target?.profile===props.profile ? marks.target : null
marks.target=null
const {view,status,advice,load,state,analyze,editing,reading,analyzing,message,error,setupError,aiError}=useStartup(props,jump?.session)
const query=ref(''), filter=ref('all'), sortKey=ref('ms'), desc=ref(true), page=ref(1), scroll=ref(null)
const focus=shallowRef(null), allStages=ref(false)
const lpId='ilyvion.loadingprogress'
const current=computed(()=>view.value?.current), previous=computed(()=>view.value?.previous)
const older=computed(()=>{
  const entries=view.value?.history||[]
  return entries.slice(entries.findIndex(s=>s.id===current.value?.id)+1)
})
const native=computed(()=>current.value?.kind==='native')
const live=computed(()=>status.value.live?.state==='loading')
const changes=computed(changeLabels), names=computed(stageNames)
const stage=key=>Object.hasOwn(names.value,key) ? names.value[key] : key || '—'
const count=n=>n==null?'—':n.toLocaleString()
const barWidth=(value,max)=>max>0 ? Math.min(100,100*value/max)+'%' : '0%'
const tone=n=>n>0?'text-accent-warn':n<0?'text-accent-success':'text-text-dim'
const option=h=>[stamp(h.started),duration(h.elapsed_ms),h.kind==='native'?'LP':t('startup.byLog','区间')].join('  ·  ')
function installed(id){
  const mod=props.profile===mods.inventoryProfileId && mods.allModsMap.get(id)
  return mod?.path && !mod.isMissing ? mod : null
}
const titleOf=(id,fallback='')=>{
  const mod=installed(id)
  return mod && listModTitle(mod,titles.chinese) || fallback || id
}
const installedLP=computed(()=>mods.isPackageActive(lpId))
function locate(id){ if(installed(id))mods.revealModReference(id) }
const enableTip=computed(()=>t('startup.enableTip','控制 Loading Progress 的启动跟踪和自动保存报告。默认关闭，独立于 Dubs。'))
const notice=computed(()=>{
  if(status.value.pending)return t('startup.queued','已排队，下次通过 RimCrow 启动时应用。游戏运行期间不会改写配置。')
  if(message.value)return message.value
  if(!installedLP.value)return t('startup.inactive','逐项记录需要启用 Loading Progress。历史结果仍可查看。')
  if(status.value.available===false)return t('startup.notReady','无法唯一确定 Loading Progress 配置，请检查本地副本或在游戏中开启记录和自动保存。')
  if(current.value && !native.value)return status.value.enabled
    ?t('startup.oldLog','这次只有日志区间，历史启动无法补测。新记录在主菜单后可用。')
    :t('startup.off','这次没有逐项计时。打开右上方「记录逐 Mod 耗时」，下次启动后可按耗时排序。')
  if(!status.value.enabled && !reading.value)return enableTip.value
  return ''
})

const elapsedDelta=computed(()=>view.value?.comparable ? current.value.elapsed_ms-previous.value.elapsed_ms:null)
const clockName=computed(()=>!native.value ? t('startup.window','启动区间') : current.value.menu_ms ?
  t('startup.menu','到主菜单') : t('startup.loaded','主体加载完成'))
const priorText=computed(()=>{
  if(!previous.value)return t('startup.noBase','无更早记录')
  return view.value.comparable ? stamp(previous.value.started)+' · '+duration(previous.value.elapsed_ms)
    :t('startup.notComparable','计时不完整或口径不同')
})
const signals=computed(()=>current.value?.signals||{})
const repeat=computed(()=>signals.value.repeat)
const lastRepeat=computed(()=>previous.value?.signals?.repeat)
const repeatDelta=computed(()=>repeatDiff(repeat.value,lastRepeat.value))
const repeatMax=computed(()=>Math.max(repeat.value?.span_ms||0,lastRepeat.value?.span_ms||0))
const repeatBars=computed(()=>[
  {label:t('startup.inspect','当前'),ms:repeat.value?.span_ms,color:'bg-accent-primary'},
  {label:t('startup.compare','对照'),ms:lastRepeat.value?.span_ms,color:'bg-text-dim'},
])
const rows=computed(()=> (view.value?.rows || []).map(r=>({
  ...r,original:installed(r.owner)?.name || r.name, name:titleOf(r.owner,r.name),
})))
const totals=computed(()=>Object.fromEntries(flagKeys.map(key=>[key,rows.value.filter(row=>row[key]).length])))
const changeSummary=computed(()=>flagKeys.filter(k=>totals.value[k]).map(k=>changes.value[k]+' '+totals.value[k]).join(' · '))
const measured=computed(()=>rows.value.filter(r=>r.ms!=null))
const leader=computed(()=>measured.value.filter(r=>r.ms>0).sort((a,b)=>b.ms-a.ms)[0])
const evidenceRows=computed(()=>rank(rows.value,'issues','relevance',true,''))
const canAnalyze=computed(()=>!!evidenceRows.value.length || measured.value.some(r=>!r.owner.startsWith('ludeon.') && (r.ms>0 || r.worker_ms>0)))
const changed=computed(()=>rows.value.filter(r=>flags(r).length))
const groups=computed(()=>[
  ...(native.value?[{id:'time',label:t('startup.rank','耗时排行'),n:measured.value.length}]:[]),
  {id:'changes',label:t('startup.diff','清单变化'),n:changed.value.length},
  {id:'issues',label:t('startup.issues','异常线索'),n:evidenceRows.value.length},
  {id:'all',label:t('startup.all','全部'),n:rows.value.length},
])
const mainLabel=computed(()=>t('startup.primary','加载线程'))
const workerLabel=computed(()=>t('startup.worker','后台'))
const columns=computed(()=>[
  {key:'name',label:'Mod',sort:true,w:native.value?'27%':'35%'},
  {key:'changes',label:t('startup.change','变更'),w:native.value?'12%':'16%'},
  ...(native.value?[
    {key:'ms',label:mainLabel.value,sort:true,w:'14%'},
    {key:'delta_ms',label:t('startup.delta','较对照'),sort:true,w:'13%'},
    {key:'worker_ms',label:workerLabel.value,sort:true,w:'12%'},
  ]:[{key:'index',label:t('startup.order','对照 → 当前'),sort:true,w:'18%'}]),
  {key:'details',label:native.value?t('startup.step','阶段 / 线索'):t('startup.issues','异常线索')},
])
const filtered=computed(()=>rank(rows.value,filter.value,sortKey.value,desc.value,query.value))
const pages=computed(()=>Math.max(1,Math.ceil(filtered.value.length/50)))
const pageRows=computed(()=>filtered.value.slice(50*(page.value-1),50*page.value))
const stages=computed(()=>{
  const old=new Map(topStages(previous.value?.stages).map(r=>[r.name,r.ms]))
  return topStages(current.value?.stages).map(s=>({...s,delta:view.value?.comparable && old.has(s.name) ? s.ms-old.get(s.name) : null}))
})
const breakdown=computed(()=>[
  {label:mainLabel.value,rows:focus.value?.steps},
  {label:workerLabel.value,rows:focus.value?.worker_steps},
])
function choose(mode){
  filter.value=mode
  sortKey.value=mode==='time'?'ms':mode==='all'?'index':'relevance'
  desc.value=mode==='time'
  focus.value=null
  page.value=1
}
function sort(key){
  desc.value=sortKey.value===key ? !desc.value : !['name','index'].includes(key)
  sortKey.value=key
}
let keepOwner=jump?.owner || ''
function selectPoint(id) {
  if(current.value.id===id)return
  keepOwner=native.value?focus.value?.owner:''
  load(id)
}
watch(view,()=>{
  choose(native.value?'time':changed.value.length?'changes':evidenceRows.value.length?'issues':'all')
  focus.value=rows.value.find(r=>r.owner===keepOwner)||null
  keepOwner=''
  query.value=''
  allStages.value=false
  const selected=focus.value
  if(selected)nextTick(async ()=>{
    if(focus.value!==selected)return
    const n=filtered.value.findIndex(row=>row.owner===selected.owner)
    if(n<0)return
    page.value=Math.floor(n/50)+1
    await nextTick()
    if(focus.value===selected)scroll.value?.querySelector('.picked')?.scrollIntoView({block:'center'})
  })
})
watch([query,filter,sortKey,desc],()=>{page.value=1})
watch([page,query,filter,sortKey,desc],()=>{if(scroll.value)scroll.value.scrollTop=0})
</script>
<style scoped>
@reference "../../app/styles/style.css";
.boot { font-variant-numeric: tabular-nums; }
.workspace { grid-template-columns:minmax(0,1fr) clamp(19rem,27%,27rem); }
.choice,.control,.pill,.notice,.tag { @apply inline-flex items-center gap-1.5 rounded-lg font-semibold; }
.choice,.control { @apply h-9 min-w-0 border border-border-base/15 bg-bg-inset/70 px-2.5 text-text-soft; }
.choice select { @apply max-w-[17rem] min-w-0 cursor-pointer bg-transparent text-text-main outline-none; }
.choice option { @apply bg-bg-surface; }
.notice { @apply shrink-0 gap-2 bg-bg-overlay/5 px-3 py-2; }
.control:hover,.pill:hover,tbody tr:hover { @apply bg-bg-overlay/5; }
.card { @apply shrink-0 rounded-xl border border-border-base/15 bg-bg-inset/30; }
.box { @apply p-3.5 leading-relaxed; }
.box header { @apply mb-2 flex items-center gap-2 truncate text-[13px] font-bold text-text-main; }
.summary>div { @apply flex min-w-0 flex-col gap-1 px-4 py-3; }
.summary span,.summary small { @apply truncate text-text-dim; }
.summary small { @apply text-[11px]; }
.summary strong { @apply truncate font-mono text-[1.55rem] leading-tight; }
.pill { @apply bg-bg-overlay/5 px-2.5 py-1.5 text-text-dim; }
.pill[aria-pressed=true] { @apply bg-accent-primary/15 text-accent-primary; }
button:disabled { @apply cursor-default; }
button:enabled { @apply cursor-pointer; }
button:focus-visible,select:focus-visible { @apply outline-2 outline-accent-primary; }
.control:disabled,button:disabled:not(th button) { @apply opacity-50; }
.tag { @apply rounded-md border border-current/15 bg-current/5 px-1.5 py-0.5 text-[11px]; }
.locate { @apply rounded-md p-1 text-accent-primary hover:bg-accent-primary/10; }
th,td { @apply px-2.5 py-2; }
td { @apply border-t border-border-base/10; }
tbody { @apply text-text-soft; }
tbody tr { @apply cursor-pointer; }
tbody tr.picked { @apply bg-accent-primary/10; box-shadow:inset 3px 0 currentColor; }
tbody tr.picked td:first-child button { @apply text-accent-primary; }
@media (max-width:1250px){
  .workspace { grid-template-columns:minmax(0,1fr) 18rem; }
  .box { padding:10px; }
  .summary>div {padding:9px 11px;}
  .choice select {max-width:13rem;}
  th,td {padding:7px 5px;}
}
@media (max-width:990px),(max-height:610px){
  .boot {overflow:auto;}
  .workspace { display:flex; flex-direction:column; flex:0 0 auto; }
  main {height:65vh;}
  .summary {grid-template-columns:repeat(2,minmax(0,1fr));}
  .summary strong {font-size:1rem;}
  .choice select {max-width:11rem;}
}
</style>
