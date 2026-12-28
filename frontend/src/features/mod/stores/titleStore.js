import { computed, ref, watch } from 'vue'
import { defineStore } from 'pinia'
import { useProfileStore } from '../../profiles/profileStore'
import { useModStore } from './modStore'
import { applyModTitles, missingModTitles } from '../lib/modTitles.js'
import { useConfirmStore } from '../../../shared/components/modal/confirmStore'
import { toast, isSectionHeaderTitle } from '../../../shared/lib/common'
import { t } from '../../../shared/i18n.js'

export const useTitleStore = defineStore('modTitles', () => {
  const mods = useModStore()
  const profiles = useProfileStore()
  const confirm = useConfirmStore()
  const profile = computed(() => profiles.activeContext?.profile_id || profiles.currentProfileId)
  const chinese = ref(false)
  const busy = ref(false)
  const stopping = ref(false)
  const progress = ref('')
  const missing = computed(() => missingModTitles(mods.getAvailableModInstances())
    .filter(m => !isSectionHeaderTitle(m.name) && !isSectionHeaderTitle(m.alias_name)))

  // Keep this display preference separate from game configuration and load-order history.
  let revision = 0
  let writing = Promise.resolve()
  watch([profile, () => mods.allModsMap.size > 0], async ([id, ready], previous) => {
    const current = ++revision
    if (previous?.[0] !== id) {
      chinese.value = false
      if (busy.value) stopping.value = true
    }
    if (!id || !ready || !window.pywebview?.api?.mod_title_display) return
    try {
      await writing
      const result = await window.pywebview.api.mod_title_display(id)
      if (current === revision && result?.status === 'success') chinese.value = result.data === true
    } catch { /* Keep the current session usable without persisted preferences. */ }
  }, { immediate: true })

  function setChinese(value) {
    const id = profile.value
    ++revision
    chinese.value = value
    if (!id || !window.pywebview?.api?.mod_title_display) return
    writing = writing.then(async () => {
      if (id !== profile.value) return
      const res = await window.pywebview.api.mod_title_display(id, value)
      if (res?.status !== 'success') throw new Error()
    }).catch(() => toast.warning(t('ui.titles.unsaved', '本次已切换，下次打开时可能无法保留。')))
  }

  function plan(items) {
    if (busy.value || !window.pywebview?.api?.mod_title_translate) return []
    return missingModTitles(items).filter(m => !isSectionHeaderTitle(m.name) && !isSectionHeaderTitle(m.alias_name))
      .map(({path_hash, name}) => ({path_hash, name}))
  }

  // Both standalone and companion jobs use this isolated state. The brief pool can schedule
  // these batches without writing title failures into a brief or exceeding its worker limit.
  function begin(items) {
    if (busy.value || !items.length) return null
    const id = profile.value
    busy.value = true
    stopping.value = false
    let done = 0, attempted = 0, total = 0, error = '', consecutiveFailures = 0
    const update = () => { progress.value = attempted + '/' + total }
    function split(rows) {
      total += rows.length
      update()
      const batches = []
      for (let i = 0; i < rows.length; i += 32) batches.push({ titles: rows.slice(i, i + 32) })
      return batches
    }
    async function process(rows) {
      // A malformed reply or a single transport error must not discard all following batches.
      if (stopping.value || id !== profile.value || consecutiveFailures >= 2) {
        attempted += rows.length
        return
      }
      try {
        const res = await window.pywebview.api.mod_title_translate(rows, id)
        if (id !== profile.value) return
        if (res?.status !== 'success' || !Array.isArray(res.data)) {
          consecutiveFailures++
          error = res?.user_message || res?.message || t('ui.titles.error', '标题翻译中断，已完成的译名已保留。')
          return
        }
        consecutiveFailures = 0
        applyModTitles(mods.allModsMap.values(), res.data)
        // The selected Workshop variant is a snapshot, separate from the library entry.
        if (mods.lastSelectedMod) applyModTitles([mods.lastSelectedMod], res.data)
        done += res.data.length
      } catch {
        consecutiveFailures++
        error = t('ui.titles.error', '标题翻译中断，已完成的译名已保留。')
      } finally {
        attempted += rows.length
        update()
      }
    }
    function finish() {
      busy.value = false
      stopping.value = false
      progress.value = ''
      if (id !== profile.value) return
      if (error) toast.error(error)
      else if (done < total) toast.warning(t('ui.titles.result', '已取得 {done}/{count} 个中文标题，未完成的部分可再次补译。', {done, count:total}))
      else toast.success(t('ui.titles.completed', '已补译 {count} 个标题', {count:done}))
    }
    return { batches: split(items), split, process, finish, get complete() { return attempted === total } }
  }

  async function translate(single, candidates) {
    const id = profile.value
    const inputs = candidates || (single ? [single] : missing.value)
    const queue = plan(inputs)
    if (!queue.length || !id) return
    const stale = new Set(inputs.filter(m => m.previous_title_zh).map(m => m.path_hash))
    const previous = queue.filter(m => stale.has(m.path_hash)).length
    const accepted = await confirm.confirmAction(t('ui.titles.translate', '翻译标题'),
      t('ui.titles.cost', '将通过已配置的 AI 翻译 {count} 个标题，可能产生费用。仅发送原标题，简介不受影响。', {count: queue.length}) +
      (previous ? '\n' + t('ui.titles.previous', '其中 {n} 个标题已改名，重译成功前保留旧译。', { n: previous }) : ''),
      { type: 'info', confirmText: t('ui.brief.start', '开始翻译') })
    if (!accepted || id !== profile.value) return
    const run = begin(queue)
    if (!run) return
    try {
      for (const batch of run.batches) await run.process(batch.titles)
    } finally {
      run.finish()
    }
  }

  return { chinese, setChinese, busy, translate, missing, progress, stopping, plan, begin }
})
