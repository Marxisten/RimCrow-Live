<template>
  <CommonModalShell persistent :show="visible" size="full" :title="t('dubs.title','Mod 性能分析')"
    :description="startup ? t('startup.source','用 Loading Progress 查看启动阶段和逐项耗时，对比两次实际加载清单。') : t('dubs.source','数据来自游戏内的 Dubs Performance Analyzer，跟随当前采样页。')" @close="close">
    <template #icon><Activity class="size-5"/></template>
    <template #title-extra>
      <div class="flex rounded-lg bg-bg-inset/70 p-0.5">
        <button type="button" data-tab-startup class="mode" :aria-pressed="startup" @click="app.modProfilerTab='startup'">
          <Clock3 class="size-3.5"/>{{ t('startup.title','启动耗时') }}
        </button>
        <button type="button" data-tab-runtime class="mode" :aria-pressed="!startup" @click="app.modProfilerTab='runtime'">
          <Activity class="size-3.5"/>{{ t('startup.runtime','运行性能') }}
        </button>
      </div>
      <span v-if="!startup" class="state" :class="live ? 'text-accent-success' : 'text-text-dim'">
        <i class="size-1.5 rounded-full bg-current"></i>{{ stateText }}
      </span>
    </template>
    <template #header-actions>
      <button v-if="!startup" type="button" class="action" data-dubs-enable role="switch" :aria-checked="!!settings.enabled"
        :disabled="editing || (!settings.enabled && !settings.available)" :title="reason || nextLaunch"
        @click="configure(!settings.enabled)">
        <ToggleRight v-if="settings.enabled" class="size-5 text-accent-success"/><ToggleLeft v-else class="size-5"/>
        {{ t('dubs.bridge','接入 Dubs') }}
      </button>
      <button v-if="!startup && view?.session" type="button" class="action" data-dubs-follow @click="following ? pause() : follow()">
        <Pause v-if="following" class="size-4"/><Radio v-else class="size-4 text-accent-primary"/>
        {{ following ? t('dubs.freeze','暂停跟随') : t('dubs.follow','跟随最新') }}
      </button>
    </template>
    <StartupProfile v-if="startup" :profile="profile" :visible="visible"/>
    <div v-else data-mod-profiler class="profiler flex h-full min-h-0 flex-col gap-3 px-5 pb-4 text-xs">
      <div v-if="error || notice || reason" class="flex shrink-0 items-center gap-2 rounded-lg bg-accent-warn/10 px-3 py-2 text-accent-warn">
        <Info class="size-4 shrink-0"/>{{ error || notice || reason }}
        <button v-if="error" class="underline" @click="follow">{{ t('dubs.retry','刷新') }}</button>
      </div>
      <div v-if="!view?.pages.length" class="grid flex-1 place-items-center overflow-auto">
        <div class="w-full max-w-2xl rounded-2xl border border-border-base/10 bg-bg-inset/55 p-7 text-sm leading-relaxed">
          <div class="mb-5 flex items-center gap-3">
            <ChartNoAxesCombined class="size-7 text-accent-primary"/>
            <h3 class="text-lg font-bold">{{ t('dubs.empty','查看哪些 Mod 拖慢了游戏') }}</h3>
          </div>
          <ol class="space-y-4">
            <li v-for="(step,i) in steps" :key="i" class="flex gap-3">
              <span class="flex size-6 shrink-0 items-center justify-center rounded-full bg-accent-primary/15 font-bold text-accent-primary">{{ i+1 }}</span>
              <span>{{ step }}</span>
            </li>
          </ol>
          <p class="mt-5 border-t border-border-base/10 pt-4 text-xs text-text-dim">{{ help }}</p>
          <p v-if="mods.inventoryProfileId===profile" class="mt-3 flex flex-wrap gap-2">
            <span v-for="check in checks" :key="check.name" class="state" :class="check.active ? 'text-accent-success' : 'text-accent-warn'">
              {{ check.name }} · {{ check.active ? t('dubs.inList','已在启用列表') : t('dubs.notInList','不在启用列表') }}
            </span>
          </p>
        </div>
      </div>
      <div v-else class="flex min-h-0 flex-1 gap-3">
        <aside class="flex w-[clamp(175px,17vw,252px)] shrink-0 flex-col gap-3 overflow-auto rounded-xl border border-border-base/10 bg-bg-inset/45 p-3">
          <label class="font-semibold text-text-dim">{{ t('dubs.session','游戏场次') }}
            <select class="control mt-2 w-full" data-dubs-session :value="view.session" @change="browse($event.target.value,'')">
              <option v-for="s in view.sessions" :key="s" :value="s">{{ sessionTime(s) }}</option>
            </select>
          </label>
          <div v-for="group in groups" :key="group.id" class="min-w-0">
            <div class="mb-1 flex items-center gap-2 px-1 py-1 font-bold text-text-dim">
              <component :is="group.icon" class="size-4"/>{{ group.name }}
            </div>
            <button v-for="p in group.items" :key="p.id" class="navrow" type="button" data-dubs-page
              :title="p.name" :aria-pressed="p.id===view.page" @click="browse(view.session,p.id)">
              <span class="truncate">{{ p.name }}</span><ChevronRight class="size-3.5 shrink-0" />
            </button>
          </div>
          <div class="mt-auto space-y-2 border-t border-border-base/10 pt-3 leading-relaxed text-text-dim">
            <p class="font-bold text-text-soft">{{ t('dubs.capture','如何采集') }}</p>
            <p>{{ t('dubs.how','在游戏里打开 Dubs 并选择子项。切页会分段保留，关窗或暂停会停止新增数据。') }}</p>
            <p>{{ nextLaunch }}</p>
          </div>
        </aside>
        <main class="flex min-w-0 flex-1 flex-col gap-3 overflow-auto">
          <section class="shrink-0 space-y-3 rounded-xl border border-border-base/10 bg-bg-inset/40 px-4 py-3">
            <div class="flex flex-wrap items-center gap-x-5 gap-y-2">
              <h3 class="mr-auto flex min-w-0 items-center gap-2 truncate text-base font-bold">
                {{ pageName }}<span class="text-xs font-normal text-text-dim">{{ frames.length }} {{ unit }}</span>
              </h3>
              <span class="stat">{{ t('dubs.avg','平均') }} <b>{{ ms(average) }} ms</b></span>
              <button type="button" data-dubs-peak class="stat hover:underline" :disabled="!frames.length" @click="pick(peak)">
                {{ t('dubs.peak','峰值') }} <b class="text-accent-warn">{{ ms(peak?.root) }} ms</b>
              </button>
              <button data-dubs-ai type="button" class="action text-accent-special"
                :disabled="aiBusy || !frames.length" :title="t('dubs.aiHint','手动发送当前采样点与相邻周期的耗时摘要、包名、方法和点击定义，使用已配置的模型。')"
                @click="diagnose">
                <Sparkles class="size-4" :class="{'animate-pulse':aiBusy}"/>
                {{ aiBusy ? t('dubs.aiBusy','分析中…') : selected ? t('dubs.aiPoint','AI 分析此点') : t('dubs.aiPeak','AI 分析尖峰') }}
              </button>
              <select :value="seconds" class="control" :aria-label="t('dubs.range','时间范围')" @change="changeRange(Number($event.target.value))">
                <option v-for="s in [1,5,10,15]" :key="s" :value="s">{{ s }} s</option>
              </select>
            </div>
            <ProfileCurve v-if="frames.length" :frames="frames" :selected="selected" :unit="rootLabel" :target="target" :title="title" :pin="pin" @pick="pick" @pin="pin=$event"/>
            <div v-if="view.timeline.length" class="flex items-center gap-2">
              <span class="shrink-0 text-text-dim">{{ t('dubs.replay','整段回看') }}</span>
              <button class="step" :aria-label="t('dubs.prev','上一段')" :disabled="index<=0" @click="seek(index-1)"><ChevronLeft class="size-4"/></button>
              <div class="flex h-7 flex-1 items-end overflow-hidden rounded-sm border-b border-border-base/10 bg-bg-deep/50"
                data-dubs-history @click="seekAt">
                <button v-for="([at,us,hits],i) in view.timeline" :key="at" tabindex="-1"
                  class="min-w-0 flex-1 cursor-pointer border-r border-bg-deep/35 hover:brightness-150"
                  :class="hits ? 'bg-accent-warn' : view.window.includes(at) ? 'bg-accent-primary' : 'bg-text-dim/40'"
                  :style="{height:Math.max(12,us/historyMax*100)+'%'}" :title="clock(at)+' · '+ms(us)+' ms'"
                  @click.stop="seek(i)"></button>
              </div>
              <button class="step" :aria-label="t('dubs.next','下一段')" :disabled="index>=view.timeline.length-1" @click="seek(index+1)"><ChevronRight class="size-4"/></button>
              <button class="step gap-1 text-accent-warn" data-dubs-history-peak @click="seek(historyPeak)">
                <LocateFixed class="size-3.5"/>{{ t('dubs.max','最大尖峰') }}
              </button>
            </div>
          </section>

          <div v-if="relations.length" class="flex shrink-0 items-center gap-3 rounded-lg border border-border-base/10 bg-bg-inset/45 px-3 py-2 text-text-dim">
            <span class="shrink-0">{{ t('dubs.clues','关联线索，耗时未单独测量') }}</span>
            <div class="flex min-w-0 gap-2 overflow-x-auto">
              <button v-for="item in relations" :key="item.role+item.owner" :title="item.owner"
                class="chip shrink-0 text-text-soft enabled:hover:text-accent-primary"
                :disabled="!installed(item.owner)" @click="mods.revealModReference(item.owner)">
                <b class="text-accent-primary">{{ roleName(item.role) }}</b>
                {{ title(item.owner) }}<Crosshair v-if="installed(item.owner)" class="size-3.5"/>
              </button>
            </div>
          </div>
          <section v-if="insight || aiError" data-dubs-insight class="shrink-0 rounded-xl border border-accent-special/25 bg-accent-special/5 px-4 py-2.5 leading-relaxed">
            <div class="flex items-center gap-2">
              <Sparkles class="size-4 shrink-0 text-accent-special"/>
              <strong class="truncate">{{ aiError || (insight.focus ? title(insight.focus.owner) : t('dubs.uncertain','暂不能归因到具体 Mod')) }}</strong>
              <template v-if="insight?.focus">
                <span class="truncate font-mono text-text-soft">{{ insight.focus.method }}</span>
                <b class="shrink-0 font-mono text-accent-warn">{{ insight.focus.ms }} ms</b>
                <span v-if="insight.focus.baseline_ms!=null" class="shrink-0 text-text-dim">
                  {{ t('dubs.median','附近中位数') }} {{ insight.focus.baseline_ms }} ms
                </span>
                <button class="text-accent-primary" :title="t('dubs.overlay','在曲线中对照此项的自身耗时')" @click="pin={mode:'mod',owner:insight.focus.owner,key:insight.focus.owner}"><ChartLine class="size-4"/></button>
                <button v-if="installed(insight.focus.owner)" data-dubs-ai-locate :title="t('dubs.locate','在 Mod 列表定位')" class="text-accent-primary" @click="mods.revealModReference(insight.focus.owner)"><Crosshair class="size-4"/></button>
              </template>
              <button class="step ml-auto text-text-dim" :aria-label="t('common.action.close','关闭')" @click="clearAI"><X class="size-4"/></button>
            </div>
            <p v-if="insight" class="mt-1 text-text-soft">{{ insight.reason }} <b class="text-accent-primary">{{ t('dubs.verify','建议验证') }}</b> {{ insight.next }}</p>
          </section>
          <section class="flex min-h-[235px] flex-1 flex-col overflow-hidden rounded-xl border border-border-base/10 bg-bg-inset/35">
            <div class="flex flex-wrap items-center gap-2 border-b border-border-base/10 px-3 py-2">
              <div class="flex items-center gap-1 rounded-lg bg-bg-inset p-1">
                <button v-for="g in modes" :key="g.id" type="button" class="mode" :data-dubs-mode="g.id"
                  :aria-pressed="groupBy===g.id" :disabled="g.disabled" :title="g.hint || g.name"
                  @click="changeMode(g.id)">{{ g.name }}</button>
              </div>
              <button v-if="selected" type="button" class="chip text-accent-primary" data-dubs-range @click="selected=null">
                {{ clock(selected.at) }} · #{{ selected.cycle }} <X class="size-3.5"/>
              </button>
              <button v-else-if="!native" class="chip" data-dubs-clicks :aria-pressed="clickOnly" :disabled="!clicks.length && !clickOnly"
                :title="t('dubs.clickHint','只统计点击所在周期及随后 500 毫秒内的样本，点击对象仅供参考。')" @click="clickOnly=!clickOnly">
                <MousePointer2 class="size-3.5"/>{{ t('dubs.near','点击附近') }} {{ clicks.length }}
              </button>
              <button v-if="onlyMod" class="chip max-w-[210px] text-accent-primary" @click="onlyMod=''"><span class="truncate">{{ title(onlyMod) }}</span><X class="size-3.5 shrink-0"/></button>
              <button v-if="pin" class="chip text-accent-special" @click="pin=null"><ChartLine class="size-3.5"/>{{ t('dubs.unpin','取消对照') }}</button>
              <label class="ml-auto flex w-48 items-center gap-1.5 rounded-lg border border-border-base/10 bg-bg-inset px-2.5 py-1.5 text-text-dim">
                <Search class="size-4 shrink-0"/>
                <input v-model.trim="query" type="search" data-dubs-search class="min-w-0 flex-1 bg-transparent text-text-main outline-none"
                  :placeholder="t('dubs.search','搜索 Mod、方法或 Def')">
              </label>
            </div>
            <div class="min-h-0 flex-1 overflow-auto" data-log-position>
              <table class="w-full min-w-[715px] text-left tabular-nums">
                <thead class="sticky top-0 z-10 bg-bg-surface text-text-dim">
                  <tr>
                    <th v-for="col in columns" :key="col.key" :class="col.key==='name' ? 'text-left':'text-right'"
                      :aria-sort="sortKey===col.key ? (desc ? 'descending':'ascending') : 'none'">
                      <button :data-dubs-sort="col.key" :title="col.hint || col.name" @click="sort(col.key)">
                        {{ col.name }}<span v-if="sortKey===col.key" class="ml-1 text-accent-primary">{{ desc?'↓':'↑' }}</span>
                      </button>
                    </th>
                    <th></th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in display" :key="row.key" class="line" :class="{'bg-accent-special/10':pin?.key===row.key}" data-dubs-row>
                    <td>
                      <button type="button" :title="detail(row)" class="block w-full text-left" :disabled="!isMod"
                        @click="drill(row)">
                        <span class="flex min-w-0 items-center gap-1 text-sm font-semibold">
                          <span class="truncate">{{ row.name }}</span>
                          <ChevronRight v-if="isMod" class="size-3.5 shrink-0 text-accent-primary"/>
                        </span>
                        <span class="block truncate text-[11px] text-text-dim">{{ secondary(row) }}</span>
                      </button>
                    </td>
                    <td class="text-right">
                      <div class="relative flex h-6 items-center justify-end overflow-hidden rounded px-1.5">
                        <i class="absolute inset-y-0 left-0 rounded bg-accent-primary/20" :style="{width:Math.min(100,row.percent)+'%'}"></i>
                        <b class="relative text-accent-primary">{{ row.percent.toFixed(2) }}%</b>
                      </div>
                    </td>
                    <td>{{ ms(row.perFrame) }}</td>
                    <td><button :disabled="native" :title="native?'':t('dubs.toPeak','定位该项耗时最高的采样点')" class="font-semibold enabled:hover:underline" :class="row.peak>=5000?'text-accent-warn':''" @click="pickWorst(row)">{{ ms(row.peak) }}</button></td>
                    <td>{{ ms(row.perCall) }}</td>
                    <td>{{ row.callsPerFrame.toFixed(1) }}</td>
                    <td :class="row.spikes?'text-accent-warn':''">{{ row.spikes }}</td>
                    <td>
                      <div class="flex items-center justify-end gap-2">
                        <button v-if="!native" type="button" data-dubs-pin :title="t('dubs.overlay','在曲线中对照此项的自身耗时')" class="text-text-dim hover:text-accent-special" @click="togglePin(row)"><ChartLine class="size-4"/></button>
                        <button v-if="canLocate(row)" data-dubs-locate type="button" :title="t('dubs.locate','在 Mod 列表定位')" class="text-text-dim hover:text-accent-primary" @click="locate(row)"><Crosshair class="size-4"/></button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
              <div v-if="!display.length" class="p-6 text-center text-text-dim">
                {{ native ? t('dubs.noNative','该片段没有 Dubs 原表快照。') : t('dubs.none','该范围内没有匹配的采样项。') }}
              </div>
            </div>
            <footer class="flex shrink-0 items-center gap-2 border-t border-border-base/10 px-3 py-2 text-[11px] leading-relaxed text-text-dim">
              <Info class="size-3.5 shrink-0"/>
              <span class="mr-auto">{{ summary }}</span>
              <span v-if="incomplete" class="text-accent-warn">{{ t('dubs.incomplete','片段不完整') }}</span>
              <template v-if="numPages>1">
                <button class="step" :disabled="pageNum<=1" @click="pageNum--"><ChevronLeft class="size-4"/></button>
                <span>{{ pageNum }}/{{ numPages }}</span>
                <button class="step" :disabled="pageNum>=numPages" @click="pageNum++"><ChevronRight class="size-4"/></button>
              </template>
            </footer>
          </section>
        </main>
      </div>
    </div>
  </CommonModalShell>
</template>

<script setup>
import {computed,ref,shallowRef,watch} from 'vue'
import {
  Activity, ChartLine, ChartNoAxesCombined, ChevronLeft, ChevronRight, Clock3, Cpu,
  Crosshair, Info, Layers, LocateFixed, Monitor, MousePointer2, Pause, Puzzle,
  Radio, Search, Sparkles, ToggleLeft, ToggleRight, X,
} from 'lucide-vue-next'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { t } from '../../shared/i18n.js'
import { useAppStore } from '../../app/stores/appStore'
import { useProfileStore } from '../profiles/profileStore'
import { useModStore } from '../mod/stores/modStore'
import { useTitleStore } from '../mod/stores/titleStore'
import { listModTitle } from '../mod/lib/modTitles.js'
import { clock, ms, sessionTime, frameList, rankProfile, nativeRows, relatedPackages } from './metrics.js'
import { useDubs } from './useDubs.js'
import ProfileCurve from './ProfileCurve.vue'
import StartupProfile from './StartupProfile.vue'

const app=useAppStore(), profiles=useProfileStore(), mods=useModStore(), titles=useTitleStore()
const profile=computed(()=>profiles.activeContext?.profile_id || profiles.currentProfileId)
const visible=computed(()=>app.uiState.showModProfiler)
const startup=computed(()=>app.modProfilerTab==='startup')
const runtimeVisible=computed(()=>visible.value && !startup.value)
function close(){ app.uiState.showModProfiler=false }
const {view,settings,following,error,notice,editing,seconds,configure,read,pause}=useDubs(profile,runtimeVisible)
const insight=shallowRef(null), aiError=ref(''), aiBusy=ref(false)
let aiRevision=0
function clearAI(){
  aiRevision++
  insight.value=null
  aiError.value=''
}
const selected=shallowRef(null), pin=shallowRef(null), onlyMod=ref(''), groupBy=ref('mod'), query=ref('')
const clickOnly=ref(false), pageNum=ref(1), sortKey=ref('percent'), desc=ref(true)
const nextLaunch=computed(()=>t('dubs.nextLaunch','接入开关下次启动游戏生效。'))
const help=computed(()=>t('dubs.help','独立开关，默认关闭。只保存本机近期采样，按容量轮换。无需游戏日志。'))
const steps=computed(()=>[
  t('dubs.step1','先启用 Dubs Performance Analyzer 和 RimCrow 辅助模组，打开右上方的「接入 Dubs」，再启动游戏。'),
  t('dubs.step2','打开游戏内的 Dubs，选择 Tick、动态绘制或界面下的一个子项。保留窗口并重复刚才卡顿的操作。'),
  t('dubs.step3','回到这里点击折线尖峰，查看对应 Mod 和方法。想区分具体物品时，请在支持的 Dubs 页面勾选 By Def。'),
])
const checks=computed(()=>[
  {name:'Dubs',active:mods.isPackageActive('dubwise.dubsperformanceanalyzer.steam')},
  {name:'RimCrow Companion',active:mods.isPackageActive('rimcrow.companion')},
])
const reason=computed(()=>({
  version:t('dubs.version','Dubs 数据接入适用于 RimWorld 1.7。'),
  companion:t('dubs.companion','请先安装 RimCrow 辅助模组。'),
  tools:t('dubs.tools','请先在设置中启用辅助工具模组。'),
  payload:t('dubs.payload','当前程序缺少 Dubs 接入组件。'),
})[settings.value.reason] || '')
const connection=computed(()=>{
  const status=view.value?.live
  if(!status?.at) return ''
  if(!following.value) return 'history'
  if(status.state==='missing' || status.state==='unsupported') return status.state
  return Math.abs(Date.now()-status.at)<11000 ? status.state : ''
})
const live=computed(()=>connection.value==='active' && view.value?.live.session===view.value?.session)
const stateText=computed(()=>({
  ready:t('dubs.waitPlay','等待进入游戏'), closed:t('dubs.closed','请在游戏中打开 Dubs'),
  paused:t('dubs.paused','Dubs 已暂停'), ended:t('dubs.ended','本次游戏已结束'),
  select:t('dubs.select','请在 Dubs 选择采样子项'), waiting:t('dubs.wait','等待 Dubs 数据'),
  missing:t('dubs.missing','未检测到游戏内的 Dubs'),unsupported:t('dubs.unsupported','当前 Dubs 接口不可用'),
  active:live.value ? t('dubs.live','正在跟随') : t('dubs.wait','等待 Dubs 数据'),
  history:t('dubs.history','回看中'),
})[connection.value] || (view.value?.session ? t('dubs.history','回看中') :
  settings.value.enabled ? t('dubs.wait','等待 Dubs 数据') : t('dubs.off','尚未接入')))

const groups=computed(()=>[
  ['tick',t('dubs.ticks','游戏刻 · Tick'),Clock3],
  ['update',t('dubs.update','渲染帧 · Update'),Cpu],
  ['draw',t('dubs.draw','绘制'),Layers],
  ['gui',t('dubs.gui','界面 · GUI'),Monitor],
  ['patch','Patches',Puzzle],
  ['other',t('dubs.other','其他'),Activity],
].map(([id,name,icon])=>({id,name,icon,items:(view.value?.pages||[]).filter(p=>p.id.split('\t')[0]===id)
  .map(p=>({...p,name:p.id.split('\t')[1]}))})).filter(g=>g.items.length))
const pageName=computed(()=>view.value?.page.split('\t')[1] || '')
const tick=computed(()=>view.value?.page.startsWith('tick\t'))
const unit=computed(()=>tick.value?'Tick':t('dubs.frames','帧'))
const rootLabel=computed(()=>tick.value?t('dubs.tickLength','每个 Tick 耗时'):
  view.value?.page.match(/^(gui|patch)\t/)?t('dubs.wall','帧间隔'):t('dubs.updateRoot','Update 耗时'))
const frames=computed(()=>frameList(view.value?.blocks))
const clicks=computed(()=>frames.value.filter(f=>f.pressed))
const average=computed(()=>frames.value.reduce((sum,f)=>sum+f.root,0)/Math.max(1,frames.value.length))
function largest(items){return items.reduce((a,f)=>!a || f.root>a.root?f:a,null)}
const peak=computed(()=>largest(frames.value))
const historyPeak=computed(()=>view.value.timeline.reduce((best,p,i,arr)=>p[1]>arr[best][1]?i:best,0))
const historyMax=computed(()=>Math.max(1,view.value.timeline[historyPeak.value]?.[1] || 0))
const index=computed(()=>view.value.timeline.findIndex(p=>p[0]===view.value.window.at(-1)))
const native=computed(()=>groupBy.value==='native')
const isMod=computed(()=>groupBy.value==='mod')
const modes=computed(()=>[
  {id:'mod',name:t('dubs.byMod','按 Mod')},
  {id:'method',name:t('dubs.method','方法 / 类型')},
  {id:'def',name:'Def',disabled:!view.value?.blocks.some(b=>b.entries.some(e=>e[3])),
    hint:t('dubs.byDef','需在 Dubs 的对应子项开启 By Def。')},
  {id:'native',name:t('dubs.native','Dubs 原表')},
])
const columns=computed(()=>[
  {key:'name',name:isMod.value?t('dubs.owner','代码归属'):t('dubs.name','名称')},
  {key:'percent',name:t('dubs.share','占比')},
  {key:'perFrame',name:tick.value?t('dubs.perTick','每刻均值'):t('dubs.perFrame','每帧均值')},
  {key:'peak',name:t('dubs.peak','峰值')},
  {key:'perCall',name:t('dubs.perCall','单次调用')},
  {key:'callsPerFrame',name:tick.value?t('dubs.callsTick','调用/刻'):t('dubs.callsFrame','调用/帧')},
  {key:'spikes',name:native.value?'Spikes':'≥ 5 ms',hint:native.value?t('dubs.spikes','Dubs 判定的尖峰次数'):
    t('dubs.slow','该项自身耗时达到 5 毫秒的采样周期数')},
])
const baseId='ludeon.rimworld'
function installed(id){
  if(!id || profile.value!==mods.inventoryProfileId)return null
  const mod=mods.allModsMap.get(id.toLowerCase())
  return mod?.path && !mod.isMissing ? mod : null
}
function title(id){
  if(!id || id==='@unknown') return t('dubs.unknown','无法归属')
  if(id.toLowerCase()===baseId) return t('dubs.core','原版 / 公共入口')
  const mod=installed(id)
  return mod && listModTitle(mod,titles.chinese) || id
}
function target(tag){
  if(!tag)return ''
  const [kind,def,source]=tag.split(':')
  const name=({thing:t('perf.thing','物品'),tab:t('perf.tab','菜单'),research:t('perf.research','研究'),build:t('perf.build','建造')})[kind]
  if(!name || !def)return t('dubs.clickMark','点击')
  return [name,def,source && title(source)].filter(Boolean).join(' · ')
}

function roleName(role) {
  return ({def:t('dubs.provider','定义来源'),type:t('dubs.typeOwner','类型来源'),patch:t('dubs.patch','补丁')})[role]
}
const relations=computed(()=>{
  if(!selected.value)return []
  const f=selected.value
  const top=rankProfile([f])[0]
  const owner=onlyMod.value || pin.value?.owner || top?.owner
  return owner===undefined ? [] : relatedPackages([f],owner==='@unknown'?'':owner)
})
const rawRows=computed(()=>native.value ? nativeRows(view.value?.blocks.at(-1)) :
  rankProfile(selected.value?[selected.value]:frames.value,groupBy.value,clickOnly.value?'click':'',onlyMod.value))
const rows=computed(()=>{
  const term=query.value.toLowerCase()
  return rawRows.value.map(r=>({...r,name:isMod.value ? title(r.owner) : r.title || '—'}))
    .filter(r=>!term || [r.name,r.method,r.owner,r.label,r.type,r.def,r.source,title(r.owner),...r.methods||[]]
      .some(text=>text?.toLowerCase().includes(term)))
    .sort((a,b)=>(desc.value?-1:1)*(sortKey.value==='name'?a.name.localeCompare(b.name):a[sortKey.value]-b[sortKey.value]))
})
const numPages=computed(()=>Math.max(1,Math.ceil(rows.value.length/80)))
const display=computed(()=>rows.value.slice((pageNum.value-1)*80,pageNum.value*80))
watch(numPages,n=>{pageNum.value=Math.min(n,pageNum.value)})
watch(query,()=>{pageNum.value=1})
watch(()=>[view.value?.session,view.value?.page].join('|'),()=>{ reset();query.value='';changeMode('mod') })
watch(profile,()=>{reset();query.value='';changeMode('mod')})
const incomplete=computed(()=>insight.value?.incomplete || view.value?.limited || view.value?.skipped || view.value?.blocks.some(b=>b.lost||b.omitted))
const summary=computed(()=>{
  if(native.value)return t('dubs.originalNote','Dubs 滚动快照，含子调用，时间单位为 ms。Spikes 沿用 Dubs 判定。')+
    (rawRows.value.length?' · '+rawRows.value[0].cycles+' '+unit.value:'')
  return t('dubs.note','时间单位为 ms，按自身耗时统计。占比分母为本页采样周期耗时。公共入口可能包含其他 Mod 的补丁。')
})
function secondary(row){
  if(isMod.value)return [row.owner,row.methods.length===1?row.methods[0]:t('dubs.nMethods','{n} 个采样项',{n:row.methods.length})].filter(Boolean).join(' · ')
  if(groupBy.value==='def')return t('dubs.provider','定义来源')+' '+title(row.source)+' · '+t('dubs.owner','代码归属')+' '+title(row.owner)
  return [title(row.owner),row.method!==row.name && row.method].filter(Boolean).join(' · ')
}
function detail(row){
  return [row.name,secondary(row),...(isMod.value?row.methods.slice(0,12):[row.type])].filter(Boolean).join('\n')
}
const locateId=row=>groupBy.value==='def' && row.source ? row.source : row.owner
function canLocate(row){return Boolean(installed(locateId(row)))}
function locate(row){pause();mods.revealModReference(locateId(row))}
function sort(key){desc.value=key===sortKey.value?!desc.value:key!=='name';sortKey.value=key;pageNum.value=1}
function changeMode(mode){
  groupBy.value=mode;pageNum.value=1;onlyMod.value=''
  if(mode==='native'){selected.value=null;clickOnly.value=false;pin.value=null}
}
function drill(row){
  changeMode('method')
  onlyMod.value=row.owner || '@unknown'
  pin.value={...row,mode:'mod'}
  query.value=''
}
function togglePin(row){
  pin.value=pin.value?.mode===groupBy.value && pin.value?.key===row.key?null:{...row,mode:groupBy.value}
}
// The quick desk temporarily hides this panel while a mod is located.
watch([selected,profile],clearAI,{flush:'sync'})
async function diagnose(){
  if(aiBusy.value)return
  const point=selected.value || (clickOnly.value ? largest(frames.value.filter(f=>f.click)) : peak.value)
  if(!point)return
  pick(point)
  clearAI()
  const snapshot=view.value
  const block=snapshot.blocks.find(b=>b.frames.some(f=>f[0]===point.at && f[2]===point.cycle))
  if(!block)return
  const request=aiRevision
  aiBusy.value=true
  try{
    const result=await window.pywebview.api.mod_profiler_analyze(profile.value,snapshot.session,snapshot.page,
      point.at,point.cycle,block.frames.at(-1)[0])
    if(request!==aiRevision)return
    if(result?.status==='success') insight.value=result.data
    else aiError.value=result?.message || t('dubs.aiError','AI 分析失败，请检查当前模型设置。')
  }catch{
    if(request===aiRevision)aiError.value=t('dubs.aiError','AI 分析失败，请检查当前模型设置。')
  }finally{aiBusy.value=false}
}
function pick(frame){
  if(!frame)return
  pause()
  if(native.value)changeMode('mod')
  clickOnly.value=false
  selected.value=frame
  pageNum.value=1
}
function pickWorst(row){
  pick(frames.value.find(f=>f.at===row.worst && f.cycle===row.worstCycle))
}
function reset(){selected.value=null;pin.value=null;onlyMod.value='';clickOnly.value=false;pageNum.value=1}
function follow(){reset();read('','',0,true)}
function browse(session,page){reset();read(session,page)}
function changeRange(n){
  seconds.value=n
  selected.value=null
  if(following.value) read('','',0,true)
  else read(view.value.session,view.value.page,view.value.window.at(-1)||0)
}
function seekAt(event){
  const rect=event.currentTarget.getBoundingClientRect()
  seek(Math.min(view.value.timeline.length-1, Math.floor((event.clientX-rect.left)*view.value.timeline.length/rect.width)))
}
async function seek(i){
  const end=view.value.timeline[i]?.[0]
  if(!end)return
  selected.value=null
  const v=await read(view.value.session,view.value.page,end)
  if(!v)return
  const block=v.blocks.find(b=>b.frames.at(-1)[0]===end)
  if(block)pick(largest(frameList([block])))
}
</script>

<style scoped>
@reference "../../app/styles/style.css";
.action,.mode,.chip,.step,.state,.control,.navrow{ @apply inline-flex items-center rounded-lg text-xs font-semibold; }
.action,.control{ @apply gap-2 border border-border-base/15 bg-bg-inset/70 px-3 py-2 text-text-soft; }
.action:hover,.mode:hover,.chip:hover,.step:hover,.navrow:hover{ @apply bg-bg-overlay/10 text-text-main; }
.control{ @apply min-w-0 px-2; }
.state{ @apply gap-1.5 border border-current/20 bg-current/5 px-2 py-0.5; }
.navrow{ @apply w-full justify-between gap-2 px-2 py-2 text-left text-text-soft; }
.mode,.chip{ @apply gap-1.5 px-2.5 py-1.5; }
.chip{ @apply border border-border-base/15; }
.mode:not([aria-pressed=true]){ @apply text-text-dim; }
.navrow[aria-pressed=true],.mode[aria-pressed=true],.chip[aria-pressed=true]{ @apply bg-accent-primary/15 text-accent-primary; }
.step{ @apply shrink-0 justify-center p-1.5; }
.stat{ @apply whitespace-nowrap text-text-dim; }
.stat b{ @apply ml-1 font-mono text-sm; }
.stat b:not(.text-accent-warn){ @apply text-text-main; }
.action:disabled,.mode:disabled,.chip:disabled,.step:disabled{ @apply cursor-default opacity-45; }
table{table-layout:fixed}
th,td{padding:9px 10px;white-space:nowrap}
th:first-child{width:34%}
th:last-child{width:66px}
th button:hover{color:var(--color-text-main)}
.line{ @apply border-t border-border-base/5 hover:bg-bg-overlay/5; }
.line td:not(:first-child){ @apply text-right font-mono; }
.line td:first-child button:enabled:hover{ @apply text-accent-primary; }
@media (max-width:1200px){ th,td{padding:7px 5px} th:first-child{width:29%} }
</style>
