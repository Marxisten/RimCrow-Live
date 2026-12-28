import { computed, ref } from 'vue'

const LIST_HISTORY_LIMIT = 100

export const useModListHistory = ({
  activeLocked,
  activeIds,
  inactiveIds,
  tempIds,
  savedActiveIds,
  activeLoadModifyTime,
  activeLoadVersionToken,
  dataVersion,
  normalizeHistoryModIds,
  normalizeCanonicalId,
  resolveStoredMod,
  beforeUndoListHistory,
  restoreSourceChanges,
} = {}) => {
  // 列表历史（仅当前会话内存态）
  const listHistoryUndoStack = ref([])
  const listHistoryRedoStack = ref([])
  const isApplyingListHistory = ref(false)

  const listHistoryTotal = computed(() => listHistoryUndoStack.value.length + listHistoryRedoStack.value.length)
  const listHistoryPosition = computed(() => listHistoryUndoStack.value.length)
  const canUndoListHistory = computed(() => !activeLocked?.value && listHistoryUndoStack.value.length > 0)
  const canRedoListHistory = computed(() => !activeLocked?.value && listHistoryRedoStack.value.length > 0)

  // 创建模组时间快照
  const createModTimeSnapshot = (ids = []) => {
    const snapshot = {}
    normalizeHistoryModIds(ids).forEach(id => {
      const mod = resolveStoredMod(id)
      if (!mod) return
      snapshot[id] = {
        last_active_time: mod.last_active_time || 0,
        last_moved_time: mod.last_moved_time || 0
      }
    })
    return snapshot
  }

  // 创建列表历史记录快照
  const createListHistorySnapshot = (trackedModIds = []) => ({
    activeIds: [...activeIds.value],
    inactiveIds: [...inactiveIds.value],
    tempIds: [...tempIds.value],
    savedActiveIds: [...savedActiveIds.value],
    activeLoadModifyTime: activeLoadModifyTime.value || 0,
    activeLoadVersionToken: { ...(activeLoadVersionToken.value || {}) },
    modTimes: createModTimeSnapshot(trackedModIds)
  })

  // 捕获列表历史记录快照
  const captureListHistorySnapshot = (trackedModIds = []) => createListHistorySnapshot(trackedModIds)

  // 恢复模组时间字段，配合列表撤销/重做还原最近启用和移动时间。
  const restoreModTimeSnapshot = (modTimes = {}) => {
    Object.entries(modTimes || {}).forEach(([id, times]) => {
      const mod = resolveStoredMod(id)
      if (!mod) return
      mod.last_active_time = times?.last_active_time || 0
      mod.last_moved_time = times?.last_moved_time || 0
    })
  }

  // 清空当前会话的列表历史
  const clearListHistory = () => {
    listHistoryUndoStack.value = []
    listHistoryRedoStack.value = []
  }

  const isSameArray = (left = [], right = []) => {
    if (left.length !== right.length) return false
    return left.every((item, index) => item === right[index])
  }

  // 检查列表历史记录快照是否发生变化
  const didListHistorySnapshotChange = (before, after) => {
    if (!before || !after) return false
    if (!isSameArray(before.activeIds, after.activeIds)) return true
    if (!isSameArray(before.inactiveIds, after.inactiveIds)) return true
    if (!isSameArray(before.tempIds, after.tempIds)) return true
    if (!isSameArray(before.savedActiveIds, after.savedActiveIds)) return true
    if (JSON.stringify(before.activeLoadVersionToken || {}) !== JSON.stringify(after.activeLoadVersionToken || {})) return true
    return (before.activeLoadModifyTime || 0) !== (after.activeLoadModifyTime || 0)
  }

  // 推送列表历史记录条目
  const pushListHistoryEntry = (entry) => {
    listHistoryUndoStack.value.push(entry)
    if (listHistoryUndoStack.value.length > LIST_HISTORY_LIMIT) {
      listHistoryUndoStack.value.shift()
    }
    listHistoryRedoStack.value = []
  }

  // 记录列表历史记录
  const recordListHistory = ({ before, trackedModIds = [], type = 'list-edit', label = '', undoNotice = null } = {}) => {
    if (isApplyingListHistory.value || !before) return false
    const at = Date.now()
    // 按操作前后的包名差集记录。刷新、重排和同包切换来源不算启用。
    const previous = new Set(before.activeIds.map(normalizeCanonicalId))
    const added = type === 'refresh-data' ? [] : activeIds.value.filter(id => !previous.has(normalizeCanonicalId(id)))
    if (added.length) {
      // 导入、恢复和批量操作可能没有预先列出所有新增项。给撤销保留原时间。
      const missing = added.filter(id => !Object.hasOwn(before.modTimes, id))
      Object.assign(before.modTimes, createModTimeSnapshot(missing))
      for (const id of added) {
        const mod = resolveStoredMod(id)
        if (mod && !mod.isMissing && !mod.disabled) {
          mod.last_active_time = at
          mod.last_moved_time = at
        }
      }
    }
    const after = createListHistorySnapshot([...trackedModIds, ...added])
    if (!didListHistorySnapshotChange(before, after)) return false
    pushListHistoryEntry({
      type,
      label,
      undoNotice,
      at,
      before,
      after
    })
    return true
  }

  // 运行列表历史记录事务
  const runListHistoryTransaction = async (meta = {}, handler) => {
    if (typeof handler !== 'function') return false
    if (isApplyingListHistory.value) {
      return await handler()
    }
    const trackedModIds = normalizeHistoryModIds(meta.trackedModIds || [])
    const before = createListHistorySnapshot(trackedModIds)
    const result = await handler()
    recordListHistory({ ...meta, before, trackedModIds })
    return result
  }

  // 恢复列表历史记录
  const restoreListHistorySnapshot = (snapshot) => {
    if (!snapshot) return false
    activeIds.value = [...(snapshot.activeIds || [])]
    inactiveIds.value = [...(snapshot.inactiveIds || [])]
    tempIds.value = [...(snapshot.tempIds || [])]
    savedActiveIds.value = [...(snapshot.savedActiveIds || [])]
    activeLoadModifyTime.value = snapshot.activeLoadModifyTime || 0
    activeLoadVersionToken.value = { ...(snapshot.activeLoadVersionToken || {}) }
    restoreModTimeSnapshot(snapshot.modTimes)
    dataVersion.value++
    return true
  }

  // 撤销列表历史记录
  const undoListHistory = async () => {
    if (!canUndoListHistory.value) return false
    const entry = listHistoryUndoStack.value[listHistoryUndoStack.value.length - 1]
    if (!entry) return false
    if (typeof beforeUndoListHistory === 'function') {
      const canContinue = await beforeUndoListHistory(entry)
      if (!canContinue) return false
    }
    if (!canUndoListHistory.value) return false
    listHistoryUndoStack.value.pop()
    isApplyingListHistory.value = true
    try {
      if (restoreSourceChanges && entry.type.startsWith('coexist-source-')) restoreSourceChanges(entry.after, entry.before)
      else restoreListHistorySnapshot(entry.before)
      listHistoryRedoStack.value.push(entry)
      return true
    } finally {
      isApplyingListHistory.value = false
    }
  }

  // 重做列表历史记录
  const redoListHistory = () => {
    if (!canRedoListHistory.value) return false
    const entry = listHistoryRedoStack.value.pop()
    if (!entry) return false
    isApplyingListHistory.value = true
    try {
      if (restoreSourceChanges && entry.type.startsWith('coexist-source-')) restoreSourceChanges(entry.before, entry.after)
      else restoreListHistorySnapshot(entry.after)
      listHistoryUndoStack.value.push(entry)
      return true
    } finally {
      isApplyingListHistory.value = false
    }
  }

  return {
    listHistoryUndoStack,
    listHistoryRedoStack,
    isApplyingListHistory,
    listHistoryTotal,
    listHistoryPosition,
    canUndoListHistory,
    canRedoListHistory,
    captureListHistorySnapshot,
    clearListHistory,
    runListHistoryTransaction,
    recordListHistory,
    undoListHistory,
    redoListHistory,
  }
}
