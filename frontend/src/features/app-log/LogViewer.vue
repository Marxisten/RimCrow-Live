<template>
  <CommonModalShell persistent :show="appStore.uiState.showLogDrawer" :show-header="false" size="full" :z-index="100" accent="primary" frameless
    panel-class="bg-transparent" content-class="h-full"
    @close="appStore.uiState.showLogDrawer = false" >
    <div class="flex h-full w-full gap-4 overflow-hidden p-5" :class="{'graph-wide':graphOpen && wide}" @click.self="appStore.uiState.showLogDrawer = false">
      <!-- ================= 左侧：日志主体区 ================= -->
      <div data-tour="log-viewer-panel" class="min-w-0 flex-1 flex flex-col h-full bg-bg-surface/40 backdrop-blur-md rounded-2xl border border-border-base/10 shadow-2xl relative group overflow-hidden transition-all duration-300">
        
        <!-- 1. 顶部控制台 (Header & Toolbar) -->
        <div class="toolbar-surface z-20 shrink-0 backdrop-blur-xl">
          <div v-if="!graphOpen" class="flex items-center justify-between px-4 h-12 overflow-x-auto whitespace-nowrap">
            
            <!-- 模式切换 Tabs -->
            <div data-tour="log-viewer-tabs" class="flex rounded-lg border border-border-base/10 bg-bg-inset/70 p-1">
              <button v-for="tab in tabs" :key="tab.id" @click="currentTab = tab.id" :data-tour="`log-tab-${tab.id}`"
                class="px-4 py-1 rounded-md text-sm font-bold transition-all duration-300 flex items-center gap-2 relative overflow-hidden"
                :class="currentTab === tab.id ? 'text-text-main shadow-lg bg-bg-overlay/10' : 'text-text-dim hover:text-text-main hover:bg-bg-overlay/5'">
                <div v-if="currentTab === tab.id" class="absolute bottom-0 left-0 w-full h-0.5 bg-accent-primary shadow-[0_0_8px_var(--color-accent-primary)]"></div>
                <component :is="tab.icon" class="w-3.5 h-3.5" />
                {{ tab.label }}
              </button>
            </div>

            <!-- 右侧区域：统计看板 + AI 侧边栏开关 -->
            <div class="flex items-center gap-4 text-xs font-mono select-none">
              <button v-if="graphMessage" class="flex shrink-0 items-center gap-1 text-accent-primary"
                data-log-return-graph @click="graphOpen=true"><Workflow class="size-4"/>{{ t('graph.title','排查图谱') }}</button>
              <!-- 游戏日志，或（软件日志 + Debug模式）才允许使用 AI -->
              <template v-if="canAnalyze">
                <CommonSwitch v-if="currentTab === 'game'" class="col-span-1" :label="t('dialog.log_viewer.use_tool_mods', '使用辅助工具模组')" v-model="enable_tool_mods" mini :description="t('dialog.log_viewer.use_tool_mods_desc', '开启后，将在保存或自动排序时自动启用辅助工具模组，为软件提供更加详细的游戏日志获取功能。')" />
                <button v-if="currentTab === 'game'" data-tour="log-conflict-center" :disabled="!activeFilename"
                  @click="appStore.openModConflicts(activeFilename)" :title="t('ui.mod_conflicts.logs', '日志线索')"
                  :aria-label="t('ui.mod_conflicts.logs', '日志线索')"
                  class="flex items-center gap-1.5 border border-border-base/10 rounded-lg px-2 py-1.5 text-accent-primary hover:bg-accent-primary/10 disabled:opacity-40">
                  <ShieldAlert class="size-4" />
                  <span class="hidden 2xl:inline font-bold">{{ t('ui.mod_conflicts.logs', '日志线索') }}</span>
                </button>
                <button v-if="currentTab==='game'" data-open-diagnosis class="flex items-center gap-1.5 rounded-lg bg-accent-primary/10 px-2 py-1.5 text-accent-primary hover:bg-accent-primary/20"
                  :title="t('diag.title','诊断建议')" @click="appStore.uiState.diagnosisPane={filename:activeFilename}">
                  <ListChecks class="size-4"/><span class="hidden xl:inline">{{ t('diag.title','诊断建议') }}</span>
                </button>
                <button v-if="currentTab==='game'" data-log-comparison class="hidden 2xl:inline text-xs text-accent-primary" @click="appStore.uiState.trialPane='log'">{{ t('lab.delta','比较两次启动') }}</button>
                <!-- 一键分析 -->
                <button data-tour="log-viewer-auto-analyze" :disabled="isGlobalScanning || !activeFilename" @click="autoAnalyzeGlobalErrors" class="px-3 py-1.5 rounded-lg flex items-center gap-2 transition-all border bg-accent-danger/10 border-accent-danger/30 text-accent-danger hover:bg-accent-danger hover:text-on-accent-danger shadow-[0_0_10px_rgba(var(--rgb-accent-danger),0.1)]">
                  <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 10V3L4 14h7v7l9-11h-7z" /></svg>
                  <span class="font-bold">{{ t('dialog.log_viewer.auto_analyze', '一键分析') }}</span>
                </button>
                
                <!-- 手动开关 AI 侧边栏按钮 -->
                <button data-tour="log-viewer-ai-toggle" @click="showAiSidebar = !showAiSidebar" class="px-3 py-1.5 rounded-lg flex items-center gap-2 transition-all border"
                        :class="showAiSidebar ? 'bg-accent-special/20 border-accent-special/50 text-accent-special shadow-[0_0_10px_rgba(var(--rgb-accent-special),0.2)]' : 'bg-bg-overlay/5 border-border-base/10 text-text-dim hover:text-accent-special'">
                  <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z" /></svg>
                  <span class="font-bold">{{ showAiSidebar ? t('dialog.log_viewer.hide_ai_assistant', '隐藏 AI 助手') : t('dialog.log_viewer.open_ai_assistant', '打开 AI 助手') }}</span>
                </button>

              </template>
              <span v-else class="text-text-dim" data-log-debug-required>
                {{ t('ai.session.app_debug', '系统日志 AI 分析需要开启 Debug 模式。') }}
              </span>
            </div>

          </div>
          <div v-else class="flex h-12 items-center gap-2 px-3 text-xs font-semibold">
            <button data-graph-original class="flex shrink-0 items-center gap-1 rounded-md px-2 py-1.5 text-text-soft hover:bg-bg-overlay/10" @click="graphOpen=false;wide=false">
              <FileText class="size-4"/>{{ t('graph.original','日志原文') }}
            </button>
            <span class="flex shrink-0 items-center gap-1 rounded-md bg-accent-primary/10 px-2 py-1.5 text-accent-primary"><Workflow class="size-4"/>{{ t('graph.title','排查图谱') }}</span>
            <span class="min-w-0 flex-1 truncate text-text-dim" :title="activeFilename">{{ activeFilename }}</span>
            <button data-graph-wide class="flex shrink-0 items-center gap-1 text-text-soft hover:text-accent-primary" @click="wide=!wide">
              <component :is="wide?Minimize2:Maximize2" class="size-4"/>{{ wide?t('graph.restore','返回会话'):t('graph.wide','放大') }}
            </button>
          </div>
        </div>

        <!-- 2. 日志内容区 (Log Stream) -->
        <div v-show="!graphOpen" data-tour="log-viewer-stream" class="content-surface relative min-h-0 flex-1 font-mono text-sm">
          <KeepAlive>
            <UnifiedLogPanel :key="currentTab" :source-type="currentTab" ref="logPanelRef" @selection-change="handleSelectedLogsUpdate" />
          </KeepAlive>

          <!-- 悬浮操作条 (Floating Action Bar) -->
          <!-- 当用户在左侧勾选了日志，且 AI 侧边栏未打开时，在底部弹出提示 -->
          <transition name="fade-up">
            <div v-if="selectedLogs.length > 0 && !showAiSidebar && canAnalyze"
                class="absolute bottom-6 left-1/2 -translate-x-1/2 bg-glass-heavy border border-accent-primary/30 shadow-[0_10px_30px_var(--shadow-color)] backdrop-blur-xl rounded-full px-5 py-2.5 flex items-center gap-4 z-30">
              
              <div class="flex items-center gap-2 text-sm">
                <span class="w-2.5 h-2.5 rounded-full bg-accent-primary animate-pulse"></span>
	                <span class="text-text-main">{{ t('dialog.log_viewer.selected_count_prefix', '已选') }} <strong class="text-accent-primary">{{ selectedLogs.length }}</strong> {{ t('dialog.log_viewer.selected_count_suffix', '条') }}</span>
              </div>
              
              <!-- 即时 Token 状态显示 -->
              <div v-if="tokenInfo.isLoading" class="flex items-center gap-1 text-text-dim text-xs">
                <svg class="w-3 h-3 animate-spin" viewBox="0 0 24 24" fill="none" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"/></svg>
	                <span>{{ t('dialog.log_viewer.estimating', '估算中...') }}</span>
              </div>
              <div v-else class="flex items-center gap-1.5 text-xs font-bold" :class="getTokenColor(tokenInfo.estimated, tokenInfo.limit)">
                <svg class="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M13 10V3L4 14h7v7l9-11h-7z" /></svg>
                <span>{{ tokenInfo.estimated }} / {{ tokenInfo.limit }} TK</span>
              </div>
              <div class="w-px h-4 bg-bg-overlay/10"></div>
              
              <button @click="showAiSidebar = true" :disabled="tokenInfo.isLoading"
                class="text-sm font-bold text-accent-special hover:text-text-inverse transition-colors flex items-center gap-1 disabled:opacity-50">
	                {{ t('dialog.log_viewer.ai_analyze', 'AI 分析') }}
                <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M14 5l7 7m0 0l-7 7m7-7H3" /></svg>
              </button>
              <!-- 复制内容 -->
	              <button @click="triggerCopy" class="ml-2 rounded-full bg-bg-overlay/5 p-1.5 text-text-dim hover:text-text-main" v-tooltip="t('dialog.log_viewer.copy_selection', '复制选中内容')">
                <Copy class="w-4 h-4" />
              </button>
              
	              <button @click="clearLogSelection" class="rounded-full bg-bg-overlay/5 p-1.5 text-text-dim hover:text-accent-danger" v-tooltip="t('common.action.clear_selection', '取消选择')">
                <svg class="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" /></svg>
              </button>
            </div>
          </transition>
        </div>
        <DiagnosisGraph v-if="graphMessage" v-show="graphOpen" :key="graphKey"
          :report="graphMessage.diagnosisReport" :focus="graphFocus" can-quote
          @quote="quoteNode" @located="appStore.uiState.showLogDrawer=false" @changed="recordGraphChange"/>

      </div>

      <!-- ================= 右侧：AI 诊断侧边栏 ================= -->
      <!-- 使用我们新创建的组件，并通过 v-model 控制显隐 -->
      <AiDiagnosticSidebar v-if="canAnalyze" ref="sidebar" @graph="openGraph" v-model="showAiSidebar" :assistant-id="currentAssistantId"
        :auto-start-request="autoDiagnosisRequest" :source-type="currentTab" :filename="activeFilename">
      </AiDiagnosticSidebar>

    </div>
  </CommonModalShell>
</template>

<script setup>
import { ref, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'
import { Terminal, Gamepad2, Copy, ShieldAlert, ListChecks, FileText, Workflow, Maximize2, Minimize2 } from 'lucide-vue-next'
import { useProfileStore } from '../profiles/profileStore'
import { recordLogAction } from '../diagnosis/diagnosis'
import DiagnosisGraph from '../diagnosis/DiagnosisGraph.vue'
import { useAppStore } from '../../app/stores/appStore'
import { useLogStore } from './logStore'
import { useToast } from 'vue-toastification'
import UnifiedLogPanel from './UnifiedLogPanel.vue';
import AiDiagnosticSidebar from '../ai/AiDiagnosticSidebar.vue'
import CommonSwitch from '../../shared/components/input/CommonSwitch.vue';
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { showUserErrorToast } from '../../shared/lib/common'
import { t } from '../../shared/i18n.js'


// -----------------------------------------------------------------
// Store 依赖 (Stores)
// -----------------------------------------------------------------
const appStore = useAppStore()
const logStore = useLogStore()
const toast = useToast()

// -----------------------------------------------------------------
// 状态定义 (State / Refs)
// -----------------------------------------------------------------
const currentTab = ref('game') // 'app' | 'game'
const canAnalyze = computed(() => currentTab.value === 'game' || !!appStore.settings.debug_mode)
const tabs = computed(() => [
  { id: 'game', label: t('dialog.log_viewer.tab.game', '游戏日志'), icon: Gamepad2, assistantId: 'assistant.log_game' },
  { id: 'app', label: t('dialog.log_viewer.tab.app', '系统日志'), icon: Terminal, assistantId: 'assistant.log_app' }
])
const currentAssistantId = computed(() => tabs.value.find(tab => tab.id === currentTab.value)?.assistantId || 'assistant.log_game')

// AI 诊断侧栏和附件状态与当前日志来源强绑定。
const showAiSidebar = computed({
  get: () => canAnalyze.value && logStore.showSidebar,
  set: (value) => {
    logStore.showSidebar = !!value
  }
})
watch(() => appStore.uiState.gameLogTarget, target => {
  if (!target) return
  currentTab.value = 'game'
  showAiSidebar.value = false
}, { immediate: true })
const selectedLogs = computed(() => logStore.selectedLogsBySource[currentTab.value] || [])
const logPanelRef = ref(null)      // 引用当前的 UnifiedLogPanel 组件实例
const autoDiagnosisRequest = ref(null)
const isGlobalScanning = ref(false)
const analyzeDelta=async (data)=>{
  if (!data || data.filename!==activeFilename.value || currentTab.value!=='game') return
  const seq=logStore.beginSelectionRequest('game')
  logStore.replaceSelection({sourceType:'game',filename:data.filename,selectedLogs:data.logs,syncAttachment:false})
  const info=await logStore.estimateSelectionTokenInfo({sourceType:'game',filename:data.filename,logs:data.logs,requestSeq:seq})
  if (!logStore.isCurrentSelectionRequest('game',seq)||activeFilename.value!==data.filename) return
  if (!info?.condensedData?.errors?.length || info.isOverLimit) {
    toast.warning(t('lab.insufficient','未取得有效日志或已超预算，请减少选中行后重试。'))
    return
  }
  showAiSidebar.value=true
  autoDiagnosisRequest.value={nonce:Date.now(),question:data.question}
}
watch(()=>appStore.uiState.deltaAnalysis,data=>{
  if (data) {appStore.uiState.deltaAnalysis=null;void analyzeDelta(data)}
})
const tokenInfo = computed(() => logStore.tokenInfoBySource[currentTab.value] || {
  isLoading: false,
  estimated: 0,
  limit: 32000,
  isOverLimit: false,
  condensedData: null,
})
const activeFilename = computed(() => logStore.getSourceState(currentTab.value)?.selectedFile || '')
const profiles=useProfileStore()
const sidebar=ref(null), graphMessage=ref(null), graphFocus=ref(''), graphOpen=ref(false), wide=ref(false), graphKey=ref(0)
function openGraph(msg,focus='') {
  if(msg && (currentTab.value!=='game' || msg.diagnosisProfile!==profiles.currentProfileId || !msg.diagnosisReport?.graph))return
  graphMessage.value=msg
  graphFocus.value=focus
  graphOpen.value=!!msg
  wide.value=false
  graphKey.value++
}
watch([activeFilename,currentTab,()=>profiles.currentProfileId],()=>openGraph(null))
watch(showAiSidebar,visible=>{if(!visible){wide.value=false;graphOpen.value=false}})
async function quoteNode(value) {
  const id=graphKey.value
  wide.value=false
  showAiSidebar.value=true
  await nextTick()
  if(id===graphKey.value && graphOpen.value)sidebar.value?.quoteLog(value)
}
async function recordGraphChange(kind,ids) {
  const msg=graphMessage.value
  if(!msg?.diagnosisId || msg.diagnosisProfile!==profiles.currentProfileId)return
  try { await recordLogAction(window.pywebview.api,msg,kind,ids) }
  catch { toast.warning(t('diag.noRecord','编辑区已更改，本次操作未能写入诊断记录。')) }
}

const enable_tool_mods = computed({
  get() {
    return appStore.settings.enable_tool_mods ?? true
  },
  set(val) {
    appStore.saveSetting('enable_tool_mods', val)
  }
})

const resetAttachmentState = () => {
  // 切文件、切标签或清空选择时，需要同时重置 token 估算和附件草稿，
  // 否则 AI 会带着旧日志上下文继续对话。
  clearTimeout(debounceTimer)
  logStore.clearSelection(currentTab.value)
  autoDiagnosisRequest.value = null
  logStore.beginSelectionRequest(currentTab.value)
}

// -----------------------------------------------------------------
// 工具方法 (Utils)
// -----------------------------------------------------------------
let debounceTimer = null
const createEmptyTokenInfo = () => ({
  /** 创建日志面板本地使用的默认 token 状态，占位时无需依赖 store 初始化顺序。 */
  isLoading: false,
  estimated: 0,
  limit: 32000,
  isOverLimit: false,
  condensedData: null
})

// -----------------------------------------------------------------
// 业务方法 (Methods)
// -----------------------------------------------------------------
const handleSelectedLogsUpdate = (logs) => {
  if (!canAnalyze.value) return
  clearTimeout(debounceTimer)
  // 全局扫描模式下，底层面板会先触发一次“清空选择”事件；
  // 这里必须忽略它，避免刚生成的全局摘要附件被误删。
  if (isGlobalScanning.value && logs.length === 0) return
  if (logs.length === 0) {
    logStore.clearSelection(currentTab.value)
    logStore.beginSelectionRequest(currentTab.value)
    return
  }

  logStore.replaceSelection({
    sourceType: currentTab.value,
    filename: activeFilename.value,
    selectedLogs: logs,
    syncAttachment: true,
  })
  logStore.setTokenInfo(currentTab.value, {
    ...createEmptyTokenInfo(),
    isLoading: true,
  }, { syncAttachment: true })

  const sourceType = currentTab.value
  const filename = activeFilename.value
  const requestSeq = logStore.beginSelectionRequest(sourceType)
  debounceTimer = setTimeout(async () => {
    if (canAnalyze.value && sourceType === currentTab.value && filename === activeFilename.value) {
      await fetchTokenEstimate(logs, requestSeq)
    }
  }, 500)
}
// 估算结果只用于提示和请求预算判断，不作为后端硬限制依据。
const fetchTokenEstimate = async (logs, requestSeq) => {
  try {
    await logStore.estimateSelectionTokenInfo({
      sourceType: currentTab.value,
      filename: activeFilename.value,
      logs,
      requestSeq,
    })
  } catch (e) {
    console.error('Token calculation failed:', e)
  }
}

const getActiveLogPanel = () => Array.isArray(logPanelRef.value) ? logPanelRef.value[0] : logPanelRef.value

const openSystemLogTarget = async (target = {}) => {
  const errorId = String(target?.errorId || target?.error_id || '').trim()
  logStore.setPendingFocusErrorId('app', errorId)
  appStore.uiState.showLogDrawer = true
  currentTab.value = 'app'
  showAiSidebar.value = false
  await nextTick()
  await nextTick()
  const panel = getActiveLogPanel()
  if (panel?.focusErrorLog) {
    const focused = await panel.focusErrorLog(errorId)
    if (focused || !errorId) logStore.consumePendingFocusErrorId('app')
  }
}

const consumePendingSystemLogTarget = () => {
  const target = window.__RIMCROW_PENDING_LOG_TARGET__
  if (!target) return
  window.__RIMCROW_PENDING_LOG_TARGET__ = null
  void openSystemLogTarget(target)
}

const handleOpenSystemLogTarget = (event) => {
  window.__RIMCROW_PENDING_LOG_TARGET__ = null
  void openSystemLogTarget(event?.detail || {})
}

const getTokenColor = (est, limit) => {
  /** 根据 token 占用比例返回提示色，帮助用户快速判断是否接近模型上限。 */
  if (!limit || limit === 0) return 'text-text-main'
  const ratio = est / limit
  if (ratio > 0.9) return 'text-accent-danger'
  if (ratio > 0.6) return 'text-accent-warn'
  return 'text-accent-success'
}

const triggerCopy = () => {
  /** 把复制动作透传给当前活动日志面板实例。 */
  const panel = Array.isArray(logPanelRef.value) ? logPanelRef.value[0] : logPanelRef.value
  if (panel && typeof panel.copySelection === 'function') {
    panel.copySelection()
  }
}
const clearLogSelection = () => {
  /**
   * 清空当前日志选择，并同步重置附件与侧栏联动状态。
   *
   * 这里既会清理 store，也会驱动子组件清空框选视觉状态。
   */
  isGlobalScanning.value = false
  resetAttachmentState()
  if (logPanelRef.value) {
    // KeepAlive 下组件 ref 可能被包装成数组代理，这里统一取首项兼容。
    const panel = Array.isArray(logPanelRef.value) ? logPanelRef.value[0] : logPanelRef.value;
    if (panel && typeof panel.clearSelection === 'function') {
      panel.clearSelection()
    }
  }
}

// -----------------------------------------------------------------
// 副作用监听 (Watchers)
// -----------------------------------------------------------------
watch([currentTab, activeFilename, canAnalyze], ([, , enabled], [oldTab]) => {
  clearTimeout(debounceTimer)
  logStore.beginSelectionRequest(oldTab)
  if (isGlobalScanning.value) logStore.clearSelection(oldTab)
  isGlobalScanning.value = false
  autoDiagnosisRequest.value = null
  if (!enabled) {
    logStore.clearSelection('app')
    logStore.showSidebar = false
  }
})

onMounted(() => {
  window.addEventListener('rimcrow-open-system-log-target', handleOpenSystemLogTarget)
  consumePendingSystemLogTarget()
})

onUnmounted(() => {
  clearTimeout(debounceTimer)
  logStore.beginSelectionRequest(currentTab.value)
  window.removeEventListener('rimcrow-open-system-log-target', handleOpenSystemLogTarget)
})

const autoAnalyzeGlobalErrors = async () => {
  if (!canAnalyze.value || isGlobalScanning.value) return
  const source = currentTab.value
  /**
   * 发起“全局摘要分析”。
   *
   * 这条链路与普通框选不同：它会先请求后端压缩整份日志，再把压缩摘要
   * 作为一条特殊 diagnosis_context 附件交给 AI 会话自动开聊。
   */
  const panel = Array.isArray(logPanelRef.value) ? logPanelRef.value[0] : logPanelRef.value
  const currentFilename = panel?.selectedFile || ''
  if (!currentFilename || !window.pywebview) {
	    toast.warning(t('toast.log_viewer.no_log_file_selected', '未选中任何日志文件。'))
    return
  }

	  toast.info(t('toast.log_viewer.scanning_all_logs', '正在扫描全部日志，请稍候。'), { timeout: 3000 })
  isGlobalScanning.value = true
  
  resetAttachmentState() 
  if (panel && typeof panel.clearSelection === 'function') {
    panel.clearSelection()
  }
  autoDiagnosisRequest.value = null
  showAiSidebar.value = true
  
  const requestSeq = logStore.beginSelectionRequest(source)
  const stillCurrent = () => canAnalyze.value && source === currentTab.value && activeFilename.value === currentFilename &&
    logStore.isCurrentSelectionRequest(source, requestSeq)

  try {
    const scanResult = await logStore.scanGlobalErrorsSelection({
      sourceType: source,
      filename: currentFilename,
      requestSeq,
    })
    if (!stillCurrent()) return
    if (!scanResult) {
      clearLogSelection()
      return
    }
    const diagnosisContext = scanResult.condensedData || null
    const stats = diagnosisContext?.stats || {}
    const tocCount = diagnosisContext?.errors?.length || stats.output_item_count || 0
    const repeatCount = diagnosisContext?.total_repeat_count || stats.total_repeat_count || 0
    const tokenText = `${(Number(scanResult.tokenInfo?.estimated || 0) / 1000).toFixed(1)}k TK`
	  const notice = scanResult.notice || t('toast.log_viewer.scan_complete_notice', '压缩完成：保留 {tocCount} 条错误摘要，共覆盖 {repeatCount} 次错误，当前占用约 {tokenText}。', { tocCount, repeatCount, tokenText })
	  toast.success(t('toast.log_viewer.starting_ai_analysis', '{notice} 正在启动 AI 分析。', { notice }), { timeout: 5000 })
    autoDiagnosisRequest.value = {
      nonce: Date.now(),
    }
  } catch (e) {
    if (!stillCurrent()) return
    clearLogSelection()
	  showUserErrorToast(e, t('toast.log_viewer.global_scan_failed', '全局日志扫描失败。可能是日志文件暂时不可读、内容过大或 AI 诊断上下文生成失败。'))
  } finally {
    if (stillCurrent()) isGlobalScanning.value = false
  }
}
</script>

<style scoped>
.graph-wide > :not([data-tour="log-viewer-panel"]) {display:none;}
/* 呼吸灯动画 */
@keyframes pulse-slow {
  0%, 100% { opacity: 1; transform: scale(1); box-shadow: 0 0 15px rgba(var(--rgb-accent-special), 0.3); }
  50% { opacity: 0.8; transform: scale(0.98); box-shadow: 0 0 5px rgba(var(--rgb-accent-special), 0.1); }
}
.animate-pulse-slow {
  animation: pulse-slow 3s infinite ease-in-out;
}

</style>
