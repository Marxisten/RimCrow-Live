<template>
  <CommonModalShell show size="page" :z-index="118" accent="primary" :title="t('diag.title','诊断建议')" @close="close">
    <template #title-extra>
      <span class="rounded-md bg-accent-primary/10 px-2 py-1 text-xs text-accent-primary">{{ profileId }}</span>
    </template>
    <template #header-actions>
      <button v-if="report?.graph?.problems.length" data-diag-graph type="button" class="tool primary" :disabled="busy"
        @click="tab=tab==='graph'?'evidence':'graph'">
        <Workflow/>{{ tab==='graph'?t('diag.issueTitle','问题证据'):t('graph.title','排查图谱') }}
      </button>
      <input ref="file" data-diag-file hidden type="file" accept=".json,application/json" @change="importFile"/>
      <button data-diag-import class="tool" :disabled="busy" @click="file.click()"><FileInput/>{{ t('diag.import','导入报告') }}</button>
      <button data-diag-export class="tool" :disabled="busy || !report" :title="t('diag.exportTip','保存本地 JSON 报告，含证据节选与相关 Mod，交给 Agent 前请检查内容。')" @click="save">
        <FileOutput/>{{ t('diag.export','导出给 Agent') }}
      </button>
      <button data-diag-refresh class="tool" :disabled="busy" :aria-label="t('lab.refresh','刷新')" :title="t('lab.refresh','刷新')" @click="refresh(report?.id)">
        <RefreshCw :class="busy && 'animate-spin'"/>
      </button>
    </template>
    <div class="diagnosis" data-diag-root>
      <div class="topline">
        <label class="source"><FileText/><span>{{ t('diag.input','日志') }}</span>
          <select v-model="filename" :disabled="busy" :title="filename">
            <option v-if="excerptOnly" value="">{{ t('runtimeIssues.excerpt','原日志已轮换 · 仅报告节选') }}</option>
            <option v-else-if="!index.logs.length" value="">{{ t('diag.noFiles','暂无游戏日志') }}</option>
            <option v-for="f in index.logs" :key="f.name" :value="f.name">{{ logLabel(f) }}</option>
          </select>
        </label>
        <button data-diag-local class="tool solid" :disabled="busy || !filename" :title="t('diag.localTip','在本机提取日志线索，无需模型或网络')" @click="analyze">
          <ScanSearch/>{{ t('diag.local','本地分析') }}
        </button>
        <label class="source"><History/><span>{{ t('diag.history','报告历史') }}</span>
          <select :value="report?.id||''" :disabled="busy || !index.history.length" @change="refresh($event.target.value)">
            <option v-if="!report" value="">{{ t('diag.selectReport','选择报告') }}</option>
            <option v-for="h in index.history" :key="h.id" :value="h.id">{{ date(h.created) }} · {{ sources[h.source] }} · {{ shortName(h.filename) }}</option>
          </select>
        </label>
      </div>
      <div v-if="busy || error || notice" role="status" class="notice" :class="error?'text-accent-warn':'text-accent-primary'">
        <LoaderCircle v-if="busy" class="size-4 animate-spin"/>{{ busy || error || notice }}
      </div>
      <div v-if="!report && !busy" class="flex min-h-0 flex-1 flex-col items-center justify-center gap-4 overflow-auto text-center">
        <ListChecks class="size-12 text-accent-primary"/>
        <h3 class="text-xl font-bold">{{ t('diag.start','从一次游戏日志开始') }}</h3>
        <p class="max-w-xl leading-6 text-text-soft">{{ t('diag.how','选择当前或归档日志，点击「本地分析」。也可以导入 Agent 返回的 JSON，或在游戏日志的 AI 回答中打开建议。') }}</p>
        <p class="text-xs text-text-dim">{{ t('diag.safe','仅读取本机文件。试跑清单单独保存，启动由你确认。') }}</p>
      </div>
      <DiagnosisGraph v-else-if="report?.graph && tab==='graph'" :key="report.id" :report="report"
        :focus="report.id===opening.id && selected===opening.line ? 'i:'+selected : ''"
        class="rounded-xl border border-border-base/10" @changed="record" @located="reveal" @saved="savedTrial=true"/>
      <div v-else-if="report" class="layout">
        <aside class="issues">
          <div class="px-3 pb-2.5 pt-3">
            <div class="mb-3 flex items-center justify-between gap-3">
              <div class="flex min-w-0 items-center gap-2 font-semibold">
                <span class="truncate" :title="report.filename">{{ shortName(report.filename) }}</span>
                <span class="shrink-0 rounded bg-bg-overlay/5 px-2 py-1 text-xs font-medium text-text-soft">{{ sources[report.source] }}</span>
              </div>
              <span class="shrink-0 text-xs text-text-dim">{{ date(report.created) }}</span>
            </div>
            <div class="flex items-center gap-2 rounded-lg border border-border-base/10 bg-bg-inset/80 px-2.5">
              <Search class="size-4 shrink-0 text-text-dim"/>
              <input v-model="search" data-diag-search type="search" class="w-full min-w-0 bg-transparent py-2 text-sm outline-none"
                :placeholder="t('diag.search','搜索 Mod、行号、Ref 或原文')"/>
            </div>
            <div class="mt-2.5 flex flex-wrap gap-1">
              <button v-for="f in filters" :key="f.key" class="pill" :aria-pressed="filter===f.key" :class="f.color" @click="filter=f.key">
                {{ f.title }} {{ f.n }}
              </button>
            </div>
          </div>
          <div class="divide-y divide-border-base/5 overflow-y-auto p-1.5" ref="list">
            <p v-if="!filtered.length" class="p-5 text-center text-text-dim">{{ t('diag.noMatch','未找到匹配的问题') }}</p>
            <button v-for="item in filtered" data-diag-issue :key="item.target_line" :aria-current="current===item" class="problem" @click="choose(item)">
              <div class="flex items-center gap-2 text-xs">
                <span class="level" :class="tone(item)"><component :is="item.level==='ERROR'?CircleAlert:TriangleAlert" class="size-3.5"/>{{ confidence[item.confidence] }}</span>
                <span class="font-mono text-text-dim">{{ evidenceLabel(item) }}</span>
                <span v-if="item.child_count" class="ml-auto truncate text-text-dim">{{ t('diag.followN','后续 {n} 组',{n:item.child_count}) }}</span>
                <span v-if="item.repeat_count>1" class="ml-auto font-mono text-text-soft">×{{ count(item.repeat_count) }}</span>
              </div>
              <div class="mt-1.5 line-clamp-2 font-semibold leading-5 [overflow-wrap:anywhere]">{{ item.title }}</div>
              <div v-if="item.mods?.length" class="mt-1 truncate text-xs text-text-dim">{{ item.mods.map(m=>m.name || m.package_id).join(' · ') }}</div>
            </button>
          </div>
          <details class="foot">
            <summary>{{ t('diag.summary','展示 {n} 项 · 共 {times} 次',{n:report.issues.length,times:count(report.totals.repeats)}) }}</summary>
            <p class="mt-2">{{ t('diag.skipped','已识别 {all} 组。本报告范围以外或因篇幅省略 {groups} 组、{times} 次。可在日志中按行选取后分析。',{all:count(report.totals.groups),groups:count(report.totals.omitted),times:count(report.totals.omitted_repeats)}) }}</p>
          </details>
        </aside>
        <main class="work">
          <div class="tabs">
            <button v-for="p in tabs" :key="p.key" :data-diag-tab-evidence="p.key==='evidence'?true:null"
              :data-diag-tab-trial="p.key==='trial'?true:null" :data-diag-tab-results="p.key==='results'?true:null"
              :aria-pressed="tab===p.key" @click="tab=p.key">
              <component :is="p.icon" class="size-4"/>{{ p.name }}<span v-if="p.count" class="font-mono text-xs">{{ p.count }}</span>
            </button>
          </div>
          <div v-if="tab==='evidence' && current" class="body" :key="current.target_line">
            <div class="flex flex-wrap items-center gap-2 text-xs text-text-soft">
              <span class="badge" :class="tone(current)">{{ confidence[current.confidence] }}</span>
              <span>{{ reasonLabels[current.basis] }}</span>
            </div>
            <LogIssueCards :issues="[current]" :filename="report.filename" :report-id="report.id" @located="reveal" @changed="record"/>
            <p v-if="current.assessment" class="my-3 rounded-md bg-bg-overlay/5 px-3 py-2 text-sm text-text-soft">
              <strong>{{ sources[report.source] }} · </strong>{{ current.assessment }}
            </p>
            <div v-if="current.assembly" class="my-3 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 rounded-lg bg-bg-overlay/5 p-3 text-xs">
              <span class="text-text-dim">{{ t('diag.dll','加载失败的程序集') }}</span><code>{{ current.assembly.consumer }}</code>
              <span class="text-text-dim">{{ t('diag.refDll','引用的程序集') }}</span><code>{{ current.assembly.dependencies.join(' · ') }}</code>
              <span class="text-text-dim">{{ t('diag.types','缺失类型示例') }}</span><code>{{ current.assembly.examples.join(' · ') }}</code>
            </div>
            <div class="my-3 flex flex-wrap items-center gap-2" v-if="current.trial?.length || latest?.outcomes?.[current.target_line]">
              <button class="tool primary" v-if="current.trial?.length" @click="tab='trial'">
                <FlaskConical/>{{ t('diag.reviewTrial','查看试跑候选') }}
              </button>
              <button class="tool" v-if="latest?.outcomes?.[current.target_line]" @click="tab='results'">
                {{ statuses[latest.outcomes[current.target_line].status] }} · {{ latest.outcomes[current.target_line].old }} → {{ latest.outcomes[current.target_line].new }}
              </button>
            </div>
            <h4>{{ t('diag.excerpt','证据节选') }}</h4>
            <pre class="excerpt">{{ [current.evidence,current.stack].filter(Boolean).join('\n') }}</pre>
            <p v-if="current.cited_line" class="mt-1 select-text font-mono text-xs text-text-dim">#{{ current.cited_line }} · {{ current.cited_text }}</p>
            <details v-if="current.child_count" class="mt-4" :open="!!search || current.event==='mods_reset'">
              <summary class="font-semibold text-accent-primary">{{ t('diag.children','可能关联的后续报错 · {n} 组 / {times} 次',{n:current.child_count,times:count(current.child_repeats)}) }}</summary>
              <p class="mb-1 mt-2 text-xs text-text-dim">{{ t('diag.childrenHint','按缺失类型或重置时间归组，仅表示可能有关。显示 {n} 组代表记录。',{n:current.children.length}) }}</p>
              <div v-for="child in current.children" :key="child.target_line" class="mt-2 rounded-lg border border-border-base/10 p-2.5 text-xs">
                <LogExcerpt :filename="report.filename" :report-id="report.id" :line="child.target_line" :reference="child.ref"/>
                <span :class="tone(child)">×{{ count(child.repeat_count) }} </span>{{ child.title || child.evidence }}
                <div class="mt-1 font-mono text-text-dim" v-if="child.stack">{{ child.stack }}</div>
              </div>
            </details>
          </div>
          <div v-else-if="tab==='evidence'" class="body text-text-dim">{{ t('diag.noMatch','未找到匹配的问题') }}</div>
          <div v-else-if="tab==='trial'" class="body">
            <h3>{{ t('diag.trialTitle','单独保存试跑清单') }}</h3>
            <p class="mb-4 mt-2 text-text-soft">{{ t('diag.trialHint','以下勾选项仅在本次试跑时临时停用。建议先单独验证一个问题，避免多个改动互相影响。') }}</p>
            <div class="mb-3 flex flex-wrap items-center gap-2 text-xs">
              <span class="badge text-accent-primary">{{ t('diag.saved','正式清单 {n} 项',{n:report.base.length}) }}</span>
              <ArrowRight class="size-3.5 text-text-dim"/>
              <span class="badge text-accent-success">{{ t('diag.planned','试跑 {n} 项',{n:plan.ids.length}) }}</span>
              <button v-if="candidates.length>1" class="ml-auto text-accent-primary" @click="picked=[]">{{ t('diag.unpick','取消全选') }}</button>
            </div>
            <p v-if="!candidates.length" class="py-4 text-text-dim">{{ t('diag.noTrial','暂无可试停的明确候选。仅关联、未知或顺序问题不会自动选入。') }}</p>
            <label v-for="token in candidates" :key="token" class="candidate">
              <input data-diag-candidate type="checkbox" :value="token" v-model="picked" :disabled="locked"/>
              <div class="min-w-0 flex-1">
                <div class="font-bold" :class="tone(byToken(token))">{{ modName(token) }}</div>
                <div class="mt-1 truncate text-xs text-text-dim">{{ token }} · {{ evidenceLabel(byToken(token)) }}</div>
              </div>
              <span v-if="plan.protectedIds.has(token)" class="text-xs text-accent-warn">{{ protection(token) }}</span>
              <button type="button" class="text-xs text-accent-primary" @click.prevent="selectToken(token)">{{ t('diag.evidence','证据') }}</button>
            </label>
            <p v-if="locked" class="my-3 text-accent-warn">{{ t('diag.locked','请先处理未保存修改，并等待游戏和列表操作结束。若正式清单已变化，请重新分析。') }}</p>
            <div class="mt-5 flex flex-wrap items-center gap-2">
              <button data-diag-trial class="tool solid" @click="makeTrial" :disabled="locked || !plan.remove.length">
                <Save/>{{ t('lab.save','保存独立试跑清单') }}
              </button>
              <button data-diag-review v-if="savedTrial" class="tool primary" @click="openLab('test')">{{ t('diag.review','前往排错页确认启动') }}<ArrowRight/></button>
            </div>
          </div>
          <div v-else class="body">
            <div class="flex flex-wrap items-center gap-2">
              <h3 class="mr-auto">{{ t('diag.verify','验证记录') }}</h3>
              <button data-diag-track class="tool" :class="report.tracking && 'primary'" :disabled="!!busy || mods.activeLocked" @click="track">
                <Radar/>{{ report.tracking ? t('diag.stopTracking','取消下次对比') : t('diag.track','下次正常启动后对比') }}
              </button>
              <button class="tool" @click="openLab('runs')">{{ t('diag.allRuns','启动记录') }}<ArrowRight/></button>
            </div>
            <p class="my-3 text-xs text-text-soft">{{ t('diag.resultsHint','关联的试跑结束后自动比较同类日志。未出现只表示这份日志没有记录，需复现相同操作后再判断。') }}</p>
            <p v-if="!report.checks.length" class="my-4 rounded-lg bg-bg-overlay/5 p-4 text-text-dim">{{ t('diag.noResults','暂时没有可比较的运行记录。游戏退出并完成归档后，点击右上角刷新。') }}</p>
            <details v-for="(check,i) in report.checks" :key="check.run" :open="!i" class="mb-3 rounded-xl border border-border-base/10 p-3">
              <summary class="font-semibold">{{ date(check.date) }} · {{ check.trial?t('diag.testRun','独立试跑'):t('diag.normal','正常启动') }} · {{ verdicts[check.verdict] }}</summary>
              <div class="my-3 grid grid-cols-3 gap-2">
                <div v-for="(title,k) in statuses" :key="k" class="rounded-lg bg-bg-inset/70 p-3 text-xs text-text-soft">
                  {{ title }}<div class="mt-1 text-xl font-bold" :class="k==='new'?'text-red-400':k==='persistent'?'text-amber-300':'text-text-main'">{{ count(check.counts[k]) }}</div>
                </div>
              </div>
              <p v-if="check.removed?.length" class="py-1">{{ t('diag.disabled','停用') }} · {{ check.removed.map(modName).join('、') }}</p>
              <p v-if="check.added?.length" class="py-1">{{ t('diag.enabled','启用') }} · {{ check.added.map(modName).join('、') }}</p>
              <p v-if="check.reordered">{{ t('diag.reordered','保留项顺序有变化') }}</p>
              <details v-if="check.new_items?.length" open class="mt-3">
                <summary class="mb-2 font-bold">{{ t('diag.newItems','新增问题节选') }}</summary>
                <div v-for="item in check.new_items" :key="item.line" class="py-1.5 text-xs"><span :class="tone(item)">#{{ item.line }} ×{{ item.count }} </span>{{ item.message }}</div>
              </details>
              <details class="mt-3" open>
                <summary class="mb-2 font-bold">{{ t('diag.recheck','原报告逐项对比') }}</summary>
                <button v-for="row in report.issues" :key="row.target_line" class="outcome" @click="showIssue(row)">
                  <span class="max-w-full flex-1 truncate text-left">{{ row.title }}</span>
                  <span class="text-xs text-text-dim" v-if="check.outcomes[row.target_line]">{{ statuses[check.outcomes[row.target_line].status] }} · {{ check.outcomes[row.target_line].old }} → {{ check.outcomes[row.target_line].new }}</span>
                  <span v-else class="text-xs text-text-dim">{{ t('diag.unmatched','无法核对') }}</span>
                </button>
              </details>
            </details>
            <h4>{{ t('diag.actions','操作记录') }}</h4>
            <p v-if="!report.actions.length" class="text-text-dim">{{ t('diag.noActions','本报告暂时没有操作。') }}</p>
            <p class="my-2" v-for="a in report.actions" :key="a.date">
              <span class="mr-2 text-xs text-text-dim">{{ date(a.date) }}</span>{{ actionNames[a.kind] }} · {{ a.ids.map(modName).join('、') }}
            </p>
          </div>
        </main>
      </div>
    </div>
  </CommonModalShell>
</template>

<script setup>
import { evidenceLabel } from './logGraph'
import { computed, ref, onMounted, onBeforeUnmount, watch, shallowRef } from 'vue'
import { ArrowRight, CircleAlert, FileInput, FileOutput, FileText, FlaskConical, History, ListChecks, LoaderCircle, Radar, RefreshCw, Save, ScanSearch, Search, TriangleAlert } from 'lucide-vue-next'
import { t } from '../../shared/i18n'
import { useAppStore } from '../../app/stores/appStore'
import { useModStore } from '../mod/stores/modStore'
import { useProfileStore } from '../profiles/profileStore'
import { useConfirmStore } from '../../shared/components/modal/confirmStore'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import LogIssueCards from '../ai/LogIssueCards.vue'
import LogExcerpt from '../app-log/LogExcerpt.vue'
import { normalizePackageId } from '../mod/lib/modIdentity'
import { trialPlan } from '../load-order/trialPlan'
import { filterIssues, trialCandidates } from './diagnosis'
import { Workflow } from 'lucide-vue-next'
import DiagnosisGraph from './DiagnosisGraph.vue'

const app=useAppStore(), mods=useModStore(), profile=useProfileStore(), confirm=useConfirmStore()
const profileId=profile.currentProfileId, opening=app.uiState.diagnosisPane || {}
const index=shallowRef({history:[],logs:[]}), report=shallowRef(null)
const filename=ref(opening.filename||''), tab=ref('evidence'), search=ref(''), filter=ref('all')
const excerptOnly=computed(()=>!filename.value && report.value?.verified_log==='')
const file=ref(null), list=ref(null), selected=ref(null), picked=ref([]), savedTrial=ref(false)
const busy=ref(false), notice=ref(''), error=ref('')
const sources={local:t('diag.local','本地分析'),agent:'Agent',assistant:t('diag.assistant','内置 AI')}
const statuses={new:t('lab.new','新增'),persistent:t('lab.same','持续'),gone:t('lab.gone','本次未出现')}
const verdicts={passed:t('diag.passed','验证通过'),failed:t('diag.failed','仍有问题'),unknown:t('diag.pending','待验证')}
const actionNames={unavailable:t('diag.noArchive','本次未取得有效的同类日志，无法对比'),disable:t('diag.editDisable','编辑区停用'),order:t('diag.editOrder','编辑区局部排序'),trial:t('diag.saveTrial','试跑清单暂时停用')}
const confidence={confirmed:t('diag.confirmed','已确认'),suspected:t('diag.suspected','疑似'),related:t('diag.related','关联'),unknown:t('diag.unknown','未知')}
const reasonLabels={
  native_crash:t('graph.nativePair','崩溃文件和相邻调用归属同一个 Mod，需单独复测'),
  recipe:t('graph.recipePair','扩展配方与未启用的父定义来源已核对，因果关系待复测'),
  incompatibility:t('diag.rule','已核实不兼容规则，仍需验证是否导致本次报错'),
  order:t('diag.order','已核实顺序倒置，调整后仍需复测'),
  corrected:t('diag.corrected','历史顺序与当前不同，无需重复调整'),
  assembly:t('diag.assembly','程序集加载失败，需核对主体及前置'),
  initialization:t('graph.initialization','初始化异常与首次调用对应同一程序集'),
  definition:t('diag.def','已找到定义所在的 Mod'),
  message:t('diag.message','日志提到冲突，尚无明确规则'),
  trace:t('diag.trace','仅确认出现在日志或堆栈中'),
  assessment:t('diag.assess','分析建议，尚需验证'),
  unknown:t('diag.unknownCause','证据不足，暂不建议改动'),
}
const tabs=computed(()=>[
  {key:'evidence',icon:ListChecks,name:t('diag.issueTitle','问题证据')},
  {key:'trial',icon:FlaskConical,name:t('diag.trial','独立试跑'),count:candidates.value.length},
  {key:'results',icon:History,name:t('diag.verify','验证记录'),count:report.value?.checks.length},
])
const date=n=>new Date(n*1000).toLocaleString(undefined,{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})
const tone=r=>r?.level==='ERROR'?'text-red-400':'text-yellow-300'
const shortName=s=>s?.replace(/^History_[\w-]+?_(?=Player|RimCrow)/,'')
const logLabel=f=>(f.archived?t('diag.archive','归档')+' · ':'')+shortName(f.name)+(f.mtime?'  '+f.mtime:'')
const count=n=>Number(n||0).toLocaleString()
const modName=id=>mods.displayModName(id)||id
const rows=computed(()=>report.value?.issues||[])
const latest=computed(()=>report.value?.checks[0])
const filters=computed(()=>[
  {key:'all',title:t('diag.all','全部')},
  {key:'ERROR',title:t('ui.log_issue.error','错误'),color:'text-red-400'},
  {key:'WARNING',title:t('ui.log_issue.warning','警告'),color:'text-yellow-300'},
  {key:'confirmed',title:confidence.confirmed},
  {key:'suspected',title:confidence.suspected},
  {key:'related',title:confidence.related},
  {key:'unknown',title:confidence.unknown},
].map(f=>({...f,n:filterIssues(rows.value,f.key,'').length})).filter(f=>f.n>0))
const filtered=computed(()=>filterIssues(rows.value,filter.value,search.value))
const current=computed(()=>filtered.value.find(i=>i.target_line===selected.value)||filtered.value[0])
const base=computed(()=>report.value?.base||[])
const candidates=computed(()=>trialCandidates(rows.value,base.value))
const byToken=token=>rows.value.find(row=>row.trial?.includes(normalizePackageId(token)))
const plan=computed(()=>trialPlan(base.value,picked.value,mods.takeModById,mods.getModInterlockChain,profile.activeContext?.game_version))
const locked=computed(()=>!!busy.value || mods.activeLocked || mods.isDirty || app.isLoading || app.isScanRunning ||
  !live() || JSON.stringify(base.value)!==JSON.stringify(mods.savedActiveIds))
function protection(token) {
  const owner=plan.value.protectedIds.get(token)
  if(owner==='protected')return t('diag.protected','受保护或不可用')
  if(owner==='linked')return t('diag.linked','联动组需要保留')
  return t('diag.required','需保留，{name} 依赖此项',{name:modName(owner)})
}
let disposed=false
const live=()=>!disposed && profileId===profile.currentProfileId
const close=()=>{app.uiState.diagnosisPane=null}
const reveal=()=>{close();app.uiState.trialPane='';app.uiState.showLogDrawer=false}
function choose(item){selected.value=item.target_line;tab.value='evidence'}
function showIssue(row){search.value='';filter.value='all';choose(row)}
function selectToken(token){showIssue(byToken(token))}
function openLab(section){
  if (!live()) return
  app.uiState.trialPane=''
  close()
  // Remount the trial list so an already-open lab reloads the saved token.
  Promise.resolve().then(()=>{if(profile.currentProfileId===profileId)app.uiState.trialPane=section})
}
async function call(action,data={}){
  if(!live())throw Error(t('diag.changed','环境已切换，请重新打开诊断建议。'))
  const res=await window.pywebview.api.diagnosis_reports(profileId,action,data)
  if(!live() || res?.status!=='success')throw Error(res?.user_message||res?.message||t('diag.readError','无法读取诊断建议'))
  return res.data
}
async function work(task,label=t('lab.working','正在核对本地文件…')) {
  if(busy.value || !live())return
  busy.value=label;notice.value='';error.value=''
  try{await task()}catch(e){error.value=e.message||t('diag.readError','无法读取诊断建议')}
  finally{busy.value=false}
}
function display(value) {
  report.value=value
  filter.value='all'; search.value=''; selected.value=null; tab.value='evidence'
  savedTrial.value=false
  picked.value=[...candidates.value]
}
async function readIndex() {
  index.value=await call('index')
  if(!index.value.logs.some(f=>f.name===filename.value))filename.value=index.value.logs[0]?.name||''
}
function refresh(id) {
  return work(async()=>{
    await readIndex()
    const key=id || index.value.history[0]?.id
    const runtime=Number.isInteger(opening.line) && opening.id===key
    const value=key?await call('read',{id:key,...(runtime?{runtime:true}:{})}):null
    if (runtime) filename.value=value?.verified_log||''
    if(value && report.value?.id===value.id)report.value=value
    else display(value)
  })
}
function analyze(){
  return work(async()=>{
    display(await call('local',{filename:filename.value}))
    await readIndex()
  },t('diag.scanning','正在本地核对日志、程序集与清单。大文件需要一些时间…'))
}
function importFile(event){
  const pickedFile=event.target.files?.[0]
  event.target.value=''
  if(!pickedFile)return
  return work(async()=>{
    if(pickedFile.size>2097152)throw Error(t('diag.size','报告超过 2 MB，请拆分后再导入。'))
    display(await call('import',{text:await pickedFile.text()}))
    await readIndex()
    notice.value=t('diag.imported','报告已与本地日志核对，未改动清单。')
  })
}
function save(){
  return work(async()=>{
    if((await call('save',{id:report.value.id})).saved)
      notice.value=t('diag.exported','已保存报告。请先检查证据节选，再交给 Agent。保留文件摘要和行号即可回传。')
  })
}
function track(){
  return work(async()=>{
    if(!report.value.tracking && index.value.history.some(i=>i.tracking && i.id!==report.value.id)) {
      if(!await confirm.confirmAction(t('diag.switch','切换对比报告'),t('diag.replaceTracking','一次正常启动只能对比一份报告，改用当前报告吗？')))return
    }
    report.value=await call('track',{id:report.value.id})
    await readIndex()
  })
}
async function record(kind,ids) {
  const id=report.value.id
  try {
    const value=await call('record',{id,kind,ids})
    if(report.value?.id===id)report.value=value
    notice.value=t('diag.edited','已修改编辑区，正式清单尚未改变。')
  }catch(e){error.value=e.message}
}
async function makeTrial(){
  if(locked.value || !plan.value.remove.length)return
  const snapshot=JSON.stringify([report.value.id,plan.value.ids,mods.dataVersion])
  const response=await window.pywebview.api.diagnostics_lab(profileId,'inspect',{}).catch(()=>null)
  if(!live())return
  if(response?.status!=='success'){error.value=t('diag.readTrial','无法读取现有试跑清单');return}
  const previous=response.data?.draft?.token
  if(previous && !await confirm.confirmAction(t('diag.replace','替换试跑清单'),t('diag.existing','已有独立试跑清单，确认替换？正式清单保持不变。')))return
  if(locked.value || snapshot!==JSON.stringify([report.value.id,plan.value.ids,mods.dataVersion]))return
  return work(async()=>{
    await call('trial',{id:report.value.id,base:base.value,ids:plan.value.ids,previous})
    report.value=await call('read',{id:report.value.id})
    savedTrial.value=true
    notice.value=t('diag.savedTest','已保存独立试跑清单。正式清单未改变，游戏尚未启动。')
  })
}
watch([filter,search],()=>{if(list.value)list.value.scrollTop=0})
watch(picked,()=>{savedTrial.value=false},{deep:true})
watch(()=>profile.currentProfileId,close)
onBeforeUnmount(()=>{disposed=true})
onMounted(async()=>{
  await refresh(opening.id)
  if (live() && report.value?.id===opening.id && Number.isInteger(opening.line) &&
      report.value?.graph?.problems.some(item=>item.line===opening.line)) {
    selected.value=opening.line
    tab.value='graph'
  }
})
</script>

<style scoped>
@reference "../../app/styles/style.css";
.diagnosis { @apply flex h-full min-h-0 flex-col gap-3 px-5 pb-5 text-sm; }
.tool { @apply inline-flex shrink-0 items-center justify-center gap-2 rounded-lg border border-border-base/10 bg-bg-overlay/5 px-3 py-2 text-xs font-semibold text-text-main transition hover:bg-bg-overlay/10 disabled:cursor-not-allowed disabled:opacity-40; }
.tool :deep(svg),.source :deep(svg) { @apply size-4 shrink-0; }
.solid { @apply border-transparent bg-accent-primary text-on-accent-primary hover:brightness-110; }
.primary { @apply border-accent-primary/20 bg-accent-primary/10 text-accent-primary hover:bg-accent-primary/20; }
.topline { @apply flex min-w-0 items-center gap-3; }
.source { @apply flex min-w-0 flex-1 items-center gap-2 text-xs text-text-soft; }
.source span { @apply shrink-0; }
.source select { @apply min-w-0 flex-1 truncate rounded-lg border border-border-base/10 bg-bg-inset px-3 py-2 text-text-main; }
.layout { @apply grid min-h-0 flex-1 gap-3; grid-template-columns: minmax(19rem,36%) minmax(0,1fr); }
.issues,.work { @apply flex min-h-0 min-w-0 flex-col overflow-hidden rounded-xl border border-border-base/10 bg-bg-inset/35; }
.pill { @apply rounded-md px-2 py-1 text-xs hover:bg-bg-overlay/5; }
.pill[aria-pressed=true] { @apply bg-bg-overlay/10 text-text-main; }
.problem { @apply block w-full min-w-0 rounded-lg border-l-2 border-l-transparent px-3 py-3 text-left transition hover:bg-bg-overlay/5; }
.problem[aria-current=true] { @apply border-l-accent-primary bg-accent-primary/10; }
.level { @apply inline-flex items-center gap-1 font-bold; }
.tabs { @apply flex shrink-0 flex-wrap items-center gap-2 border-b border-border-base/10 px-3 pt-1; }
.tabs button { @apply flex items-center gap-2 border-b-2 border-transparent px-3 py-3 text-sm font-semibold text-text-dim hover:text-text-main; }
.tabs button[aria-pressed=true] { @apply border-accent-primary text-accent-primary; }
.badge { @apply inline-flex rounded-md bg-bg-overlay/5 px-2 py-1 text-xs font-semibold; }
.body { @apply min-h-0 flex-1 overflow-auto p-4 leading-relaxed; overflow-wrap:anywhere; }
.body :deep([data-log-issue]) { @apply p-3 text-sm; }
.body :deep([data-log-mod]) { @apply gap-2 px-3 py-2; }
.body :deep([data-log-mod] > span:first-child) { @apply text-xs; }
.body :deep([data-log-original]) { @apply w-full; }
h3 { @apply text-base font-bold; }
h4 { @apply mb-2 mt-4 font-semibold text-text-soft; }
.excerpt { @apply select-text whitespace-pre-wrap break-all rounded-lg bg-bg-inset px-3 py-3 font-mono text-xs leading-5 text-text-soft; }
summary { @apply cursor-pointer; }
.foot { @apply mt-auto shrink-0 border-t border-border-base/10 px-3 py-2.5 text-xs leading-5 text-text-dim; }
.notice { @apply flex items-center gap-2 text-xs; }
.candidate,.outcome { @apply my-1.5 flex w-full min-w-0 items-center gap-3 rounded-lg bg-bg-overlay/5 px-3 py-2 hover:bg-bg-overlay/10; }
.candidate { @apply cursor-pointer; }
.candidate input { @apply size-4 shrink-0 accent-accent-primary; }
button:focus-visible,summary:focus-visible,select:focus-visible { @apply outline-2 outline-accent-primary; }
@media(max-width:1100px) {
  .diagnosis { @apply gap-2 px-3 pb-3; }
  .source span { display:none; }
  .tabs button { @apply gap-1 px-1.5 text-xs; }
  .body { @apply p-3; }
  .layout { grid-template-columns:minmax(16rem,35%) minmax(0,1fr); }
}
@media(max-width:760px) {
  .layout {grid-template-columns:100%; grid-template-rows:minmax(12rem,34%) minmax(0,1fr);}
  .source svg,.tool svg:not(:only-child),.foot { display:none; }
  .tool { @apply px-2; }
}
</style>
