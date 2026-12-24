import { computed, ref, shallowRef } from 'vue'
import { defineStore } from 'pinia'
import { buildImpact } from '../lib/dependencyImpact.js'

export const useImpactStore = defineStore('dependencyImpact', () => {
  const request = shallowRef(null)
  const selected = ref([])
  const visible = computed(() => !!request.value)
  let resolve
  function evaluate(chosen) {
    if (!request.value) return []
    const {ids, active, getMod, version} = request.value
    return buildImpact(active, [...ids, ...chosen], getMod, version)
  }
  const remaining = computed(() => evaluate(selected.value))
  const rows = computed(() => {
    if (!visible.value) return []
    const shown = new Map()
    const picked = []
    for (const group of request.value.layers) {
      const eligible = evaluate(picked)
      for (const row of eligible) shown.set(row.token, row)
      for (const row of group) {
        if (shown.has(row.token) && selected.value.includes(row.token)) picked.push(row.token)
      }
      if (picked.length === selected.value.length) break
    }
    for (const row of remaining.value) shown.set(row.token,row)
    return [...shown.values()]
  })
  function choose(token, on) {
    if (!request.value) return
    const want = new Set(selected.value)
    if (on) want.add(token)
    else want.delete(token)
    // Unchecking a parent also unchecks descendants that no longer lose a requirement.
    const chosen = []
    for (;;) {
      const more = evaluate(chosen).filter(r=>!r.protected && want.has(r.token))
      if (!more.length) break
      chosen.push(...more.map(r=>r.token))
    }
    selected.value = chosen
  }
  function selectAll() {
    if (request.value) selected.value = request.value.layers.flat().map(r=>r.token)
  }
  function finish(ok) {
    const done = resolve
    resolve = undefined
    const extra = ok ? [...selected.value] : null
    request.value = null
    selected.value = []
    done?.(extra)
  }
  function ask(info) {
    if (visible.value) return null
    const {ids, active, getMod, version} = info
    const first = buildImpact(active, ids, getMod, version)
    if (!first.length) return []
    const layers = []
    const remove = [...ids]
    let next = first
    while (next.some(r=>!r.protected)) {
      const layer = next.filter(r=>!r.protected)
      layers.push(layer)
      remove.push(...layer.map(r=>r.token))
      next = buildImpact(active, remove, getMod, version)
    }
    request.value = {...info, layers}
    return new Promise(done=>{resolve=done})
  }
  return {request, visible, rows, selected, remaining, ask, choose, selectAll, finish}
})
