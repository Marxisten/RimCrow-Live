import { onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { defineStore } from 'pinia'
import { useStorage } from '@vueuse/core'
import { matchStartupMark } from './startup.js'

export const useStartupMarks = defineStore('startupMarks', () => {
  const shown = useStorage('rimcrow.showStartupMarks', true)
  const results = shallowRef(new Map())
  const profile = ref('')
  const measured = shallowRef(null)
  const target = shallowRef(null)
  let request = 0

  function clear(nextProfile) {
    ++request
    results.value = new Map()
    measured.value = null
    target.value = null
    profile.value = nextProfile
  }

  async function refresh(id) {
    if (profile.value !== id) clear(id)
    if (!id) return
    const key = ++request
    try {
      const reply = await window.pywebview?.api?.startup_profiler_marks?.(id, measured.value?.stamp || '')
      if (request !== key || reply?.data?.unchanged) return
      if (reply?.status !== 'success' || !Array.isArray(reply.data?.rows)) return clear(id)
      const { rows, ...info } = reply.data
      results.value = new Map(rows.map(row => [row.owner, row]))
      measured.value = info
    } catch {
      if (key === request) clear(id)
    }
  }

  function find(mod) { return matchStartupMark(mod, results.value) }

  function inspect(mark, app) {
    target.value = mark ? { profile: profile.value, session: measured.value.session, owner: mark.owner } : null
    app.modProfilerTab = 'startup'
    app.uiState.showModProfiler = true
  }

  return { profile, shown, measured, target, clear, refresh, find, inspect }
})

// One refresh for the whole list, never one query per virtual row.
export function bindStartupMarks(app, mods) {
  const marks = useStartupMarks()
  let timer, generation = 0
  function stop() { clearTimeout(timer); ++generation }
  watch(() => [mods.inventoryProfileId, app.isSuspended, app.isGameRunning, app.uiState.showModProfiler],
    ([profile, sleeping, running]) => {
      stop()
      if (sleeping || !profile) return marks.clear('')
      const active = generation
      async function update() {
        await marks.refresh(profile)
        if (running && generation === active) timer = setTimeout(update, 8000)
      }
      update()
    }, { immediate: true })
  onBeforeUnmount(() => { stop(); marks.clear('') })
}
