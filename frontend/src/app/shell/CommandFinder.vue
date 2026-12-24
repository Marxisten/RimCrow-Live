<template>
  <CommonModalShell :show="true" :title="t('ui.finder.title','搜索设置、工具和快捷键')" size="md" :z-index="245" @close="close">
    <div class="p-4 flex flex-col gap-3">
      <input ref="input" v-model="query" type="search" class="w-full bg-black/25 border border-border-base/20 rounded-lg px-3 py-2 outline-none focus:border-accent-primary" :placeholder="t('ui.finder.input','代理、红字、备份、调试、汉化或快捷键…')" @keydown="handleKey"/>
      <div class="overflow-auto max-h-[50vh] space-y-1" ref="list">
        <div v-for="(row,i) in results" :key="row.id" class="flex items-center rounded-lg" :class="i === selected ? 'bg-accent-primary/15' : 'hover:bg-glow'">
          <button class="flex items-center gap-3 min-w-0 flex-1 text-left px-3 py-2" :data-destination="row.id" @click="navigate(row)">
            <span class="min-w-0 flex-1"><b class="block truncate text-sm">{{ row.title }}</b><span class="block text-xs text-text-dim truncate">{{ row.hint }}</span></span>
            <span class="text-xs text-accent-primary">{{ row.status }}</span>
            <kbd v-if="row.keys" class="text-xs text-text-dim">{{ row.keys }}</kbd>
          </button>
          <button class="p-2" :aria-pressed="pinned.includes(row.id)" :aria-label="t('ui.finder.pin','固定或取消固定')" @click="togglePin(row.id)"><Star class="size-4" :class="pinned.includes(row.id) ? 'text-amber-400 fill-current' : 'text-text-disabled'"/></button>
        </div>
        <p v-if="!results.length" class="text-sm text-text-dim p-3">{{ t('ui.finder.empty','当前范围没有匹配项。可在快捷键页查看全部命令。') }}</p>
      </div>
      <p class="text-xs text-text-dim">{{ app.uiState.showSettingsPanel ? t('ui.finder.inside','编辑设置时仅跳转设置和快捷键。工具入口在主界面搜索。') : t('ui.finder.safety','↑ ↓ 选择，回车只打开页面或定位快捷键，不执行命令。') }}</p>
    </div>
  </CommonModalShell>
</template>

<script setup>
import { ref, computed, nextTick, onMounted, watch } from 'vue'
import { Star } from 'lucide-vue-next'
import { useAppStore } from '../stores/appStore'
import { useModStore } from '../../features/mod/stores/modStore'
import { useProfileStore } from '../../features/profiles/profileStore'
import { useOrderStore } from '../../features/load-order/orderStore'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { getAllCommands } from '../../shared/commands/commandRegistry'
import { getCommandDisplayKeys } from '../../shared/commands/keybindingConflicts'
import { formatKeybindingLabel } from '../../shared/commands/keybindingParser'
import { t } from '../../shared/i18n.js'

const app = useAppStore(), mods = useModStore(), profiles = useProfileStore(), orders = useOrderStore()
const input = ref(), list = ref(), query = ref(''), selected = ref(0), pinned = ref([])
const pinKey = computed(() => 'rimcrow.finder.' + (profiles.currentProfileId || 'default'))
watch(pinKey, key => {
  try {
    const stored = JSON.parse(localStorage.getItem(key) || '[]')
    pinned.value = Array.isArray(stored) ? stored : []
  } catch { pinned.value = [] }
}, { immediate: true })
const togglePin = id => {
  pinned.value = pinned.value.includes(id) ? pinned.value.filter(x => x !== id) : [...pinned.value, id]
  try { localStorage.setItem(pinKey.value, JSON.stringify(pinned.value)) } catch { /* 当前会话仍可使用 */ }
}
const stateLabel = flag => flag ? t('ui.finder.on','已开启') : t('ui.finder.off','已关闭')
const destinations = computed(() => {
  const pages = [
    ['paths', t('ui.settings.panel.tab.paths','路径配置'), '游戏 Steam 工坊 路径 文件夹'],
    ['general', t('ui.settings.panel.tab.general','界面设置'), '主题 外观 语言 字体'],
    ['features', t('ui.settings.features.title','功能设置'), '自动 备份 保存 预检 扫描'],
    ['keybindings', t('ui.settings.panel.tab.keybindings','快捷键'), '按键 keyboard shortcut'],
    ['community', t('ui.settings.external.title','外部依赖'), 'SteamCMD Steam API 社区 数据源'],
    ['network', t('ui.settings.panel.tab.network','网络连接'), '代理 proxy 网络 下载 GitHub 令牌 token 镜像 hosts', stateLabel(app.settings.network?.proxy?.enabled)],
    ['ai', t('ui.settings.panel.tab.ai','AI 集成'), '模型 并发 认证 简介 翻译 汉化 日志'],
    ['data', t('ui.settings.data.title','数据管理'), '缓存 清理 数据库 备份'],
    ['dev', t('ui.settings.panel.tab.dev','开发调试'), '调试 日志 debug', stateLabel(app.settings.debug_mode)],
    ['about', t('ui.settings.about.title','关于项目'), '版本 更新 校验 Live', app.appVersion],
  ]
  const commands = getAllCommands()
  const keys = cmd => cmd ? getCommandDisplayKeys(cmd, app.settings.ui?.keybindings).map(k => formatKeybindingLabel(k)).join(' / ') : ''
  const items = pages.map(([tab, title, alias, status]) => ({id:'page.'+tab, tab, title, alias, status, hint:t('ui.finder.settingsTab','系统设置')}))
  if (!app.uiState.showSettingsPanel) {
    const tools = [
      ['showLogDrawer', t('ui.finder.logs','游戏与系统日志'), '红字 异常 排查 分析 debug 归档 对比', 'app.openLogs'],
      ['showModConflicts', t('ui.finder.conflicts','冲突管理'), '不兼容 忽略 恢复 警告'],
      ['showWorkspace', t('ui.header.workspace_hub','库存枢纽'), '订阅 合集 GitHub Steam 工坊 下载', 'app.openWorkspace'],
      ['transferOptions', t('transfer.target','备份、分享和迁移'), '导入 导出 打包 分享码'],
      ['trialPane', t('ui.finder.trial','试运行'), '稳定 排查 问题 对比'],
      ['diagnosisPane', t('diag.title','诊断建议'), '日志 证据 排错 报告 试跑 Agent Ref'],
      ['showRuleDrawer', t('ui.finder.rules','规则管理'), '排序 依赖 前置 建议排序', 'app.openRules'],
      ['showModSettingsManager', t('ui.finder.modSettings','模组设置'), '残留 卸载 配置 清理 白名单', 'app.openModSettingsManager'],
      ['showTextureOptModal', t('ui.finder.textures','贴图优化'), '纹理 显存 DDS', 'app.openTextureOpt'],
      ['showFileSearchWorkbench', t('ui.finder.files','文件内容搜索'), '检索 XML', 'app.openFileSearch'],
      ['showModAliasReviewModal', t('ui.finder.alias','模组别名'), '汉化 标题 翻译'],
      ['showTranslationManager', t('ui.finder.translation','界面翻译管理'), '汉化 语言'],
      ['showProfileDrawer', t('ui.finder.profiles','环境管理'), '切换 复制 空间'],
    ]
    for (const [tool, title, alias, command] of tools) {
      items.push({id:'tool.'+tool, tool, title, alias, keys:keys(commands.find(c=>c.id===command)), hint:t('ui.finder.tool','打开工具')})
    }
  }
  for (const command of commands) {
    if (command.scope === 'mod-list' && command.id.startsWith('mods.')) {
      if (!mods.selectedIds?.length || !command.enabled({appStore:app, modStore:mods, orderStore:orders}, {})) continue
      if (/Interlock$/.test(command.id) && mods.selectedIds.length < 2) continue
    }
    items.push({id:'key.'+command.id, title:command.title, alias:command.description, keys:keys(command), tab:'keybindings', focus:command.id, hint:t('ui.finder.shortcut','定位快捷键') + ' · ' + command.category})
  }
  return items
})
const results = computed(() => {
  const words = query.value.toLowerCase().trim().split(/\s+/)
  const rank = row => (pinned.value.includes(row.id) ? 4 : 0) + (row.title.toLowerCase().includes(words[0]) ? 1 : 0)
  return destinations.value.filter(row => {
    const text = [row.id,row.title,row.alias,row.keys,row.hint].join(' ').toLowerCase()
    return words.every(w => text.includes(w))
  }).sort((a,b) => rank(b)-rank(a))
})
const close = () => { app.uiState.showFinder = false }
const navigate = row => {
  if (!row) return
  close()
  if (row.tab) {
    app.uiState.commandFocus = row.focus || ''
    app.openSettingsPanel(row.tab)
  } else if (row.tool === 'showModConflicts') app.openModConflicts()
  else if (row.tool === 'trialPane') app.uiState.trialPane = 'test'
  else if (row.tool === 'diagnosisPane') app.uiState.diagnosisPane = {}
  else if (row.tool) app.uiState[row.tool] = true
}
const handleKey = e => {
  if (e.isComposing || !['ArrowUp','ArrowDown','Enter'].includes(e.key)) return
  e.preventDefault()
  e.stopPropagation()
  if (e.key === 'Enter') return navigate(results.value[selected.value])
  const count = results.value.length || 1
  selected.value = (selected.value + count + (e.key === 'ArrowUp' ? -1 : 1)) % count
  list.value?.children[selected.value]?.scrollIntoView({block:'nearest'})
}
watch(results, () => { selected.value = 0; if (list.value) list.value.scrollTop = 0 })
onMounted(() => nextTick(() => input.value?.focus()))
</script>
