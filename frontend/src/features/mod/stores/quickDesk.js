import { defineStore } from 'pinia'
import { nextTick, ref, shallowRef } from 'vue'
import { stripPackageTokenSuffix as pid } from '../lib/modIdentity.js'

export const useQuickDesk = defineStore('quickDesk', () => {
  const dialog = shallowRef(null)
  const origin = shallowRef(null)
  const views = new Map()
  const suppressed = ref('')
  const register = (name, view) => {
    views.set(name, view)
    return () => { if (views.get(name) === view) views.delete(name) }
  }
  const remember = (mods, app) => {
    const panel = app.uiState.showModProfiler ? 'showModProfiler' :
      app.uiState.showModConflicts ? 'showModConflicts' : app.uiState.showLogDrawer ? 'showLogDrawer' : ''
    if (!origin.value || panel) {
      const els = typeof document === 'undefined' ? [] : [...document.querySelectorAll('[data-log-position], [data-tour="log-viewer-panel"] *, [data-details-scroll], [data-ai-scroll]')]
      origin.value = {
        profile: mods.inventoryProfileId, selected: [...mods.selectedIds], source: mods.inactiveSource,
        showCopies: mods.showInactiveCopies,
        tab: app.activeSidebarTab, panel, offsets: els.filter(el=>el.scrollTop>0).map(el=>[el,el.scrollTop]),
        views: [...views].map(([key, view]) => [key, view.snapshot()]),
      }
    }
    if (panel) {
      suppressed.value = panel
      app.uiState[panel] = false
    }
  }
  function clear() { origin.value = null; suppressed.value = '' }
  async function back(mods, app) {
    const saved = origin.value
    if (!saved || saved.profile !== mods.inventoryProfileId) return clear()
    mods.currentTargetId = ''
    mods.setInactiveSource(saved.source)
    mods.setShowInactiveCopies?.(saved.showCopies)
    app.setSidebarTab(saved.tab)
    if (saved.selected.length) mods.selectMods(saved.selected.filter(id=>mods.takeModById(id)))
    else mods.clearSelection()
    if (saved.panel) app.uiState[saved.panel] = true
    clear()
    await nextTick()
    for (const [key, state] of saved.views) views.get(key)?.restore(state)
    await nextTick()
    requestAnimationFrame(()=>{ for (const [el, pos] of saved.offsets) if (el.isConnected) el.scrollTop = pos })
  }
  return { register, origin, suppressed, dialog, remember, back, clear }
})

// Move whole linked blocks in their existing relative order. A target inside
// another block means its outside edge, never the middle of that block.
export function planMove(ids, selected, anchor, after, chain) {
  const moving = new Set(selected.map(pid))
  const group = id => [pid(id), ...(chain(id)||[]).map(pid)]
  for (const id of ids) if (moving.has(pid(id))) group(id).forEach(i=>moving.add(i))
  const targets = new Set(group(anchor))
  const block = ids.filter(id => moving.has(pid(id)))
  const rest = ids.filter(id => !moving.has(pid(id)))
  if (!ids.includes(anchor) || !block.length || block.some(id=>targets.has(pid(id)))) return null
  const positions = rest.flatMap((token,i)=>targets.has(pid(token)) ? [i] : [])
  const index = after ? positions.at(-1)+1 : positions[0]
  const result = [...rest.slice(0,index), ...block, ...rest.slice(index)]
  return { result, block, changed: result.some((id,i)=>ids[i]!==id), index }
}
