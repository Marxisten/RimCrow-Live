import { computed, ref } from 'vue'
import { checkResult } from '../../../shared/lib/common'
import { t } from '../../../shared/i18n.js'
import { isSteamPackageToken, stripPackageTokenSuffix } from '../lib/modIdentity'

// Archived folders never enter selection, load order, sorting, or drag payloads.
export function useLocalVersionRows({ props, appStore, modStore, internalListProxy, itemHeight, isFiltered }) {
  const expanded = ref(new Set())
  const switching = ref(false)
  const slots = new Map()
  const childHeight = computed(() => appStore.scalePx(36))
  const rows = computed(() => {
    const base = internalListProxy.value
    if (props.listId !== 'inactive' || modStore.inactiveSource === 'online') return base
    const decorate = (row, mod, locked) => {
      const open = expanded.value.has(mod.path_hash)
      return { ...row, locked, open, mod, rowSize: itemHeight.value + (open ? mod.local_versions.length * childHeight.value : 0) }
    }
    const result = base.map((row, index) => {
      const mod = modStore.allModsMap.get(stripPackageTokenSuffix(row.id))
      if (!mod?.local_versions?.length || isSteamPackageToken(row.id)) return row
      slots.set(mod.path_hash, index)
      return decorate(row, mod, false)
    })
    // Keep a dimmed, non-selectable group at its last position while the live copy is active.
    for (const token of modStore.activeIds) {
      if (isSteamPackageToken(token)) continue
      const pid = stripPackageTokenSuffix(token)
      const mod = modStore.allModsMap.get(pid)
      if (!mod?.local_versions?.length || mod.isMissing || mod.disabled) continue
      if (isFiltered.value && !expanded.value.has(mod.path_hash)) continue
      const position = slots.get(mod.path_hash) ?? 0
      result.splice(position, 0, decorate({ id: pid }, mod, true))
    }
    return result
  })
  const toggle = mod => {
    const key = mod.path_hash
    if (expanded.value.has(key)) expanded.value.delete(key)
    else expanded.value.add(key)
  }
  async function enable(row, version) {
    if (row.locked || switching.value || version.disabled || !modStore.allowActiveEdit() || appStore.isScanRunning) return
    const mod = row.mod
    const pid = mod.package_id
    if (modStore.activeIds.some(id => stripPackageTokenSuffix(id) === pid && !isSteamPackageToken(id))) return
    switching.value = true
    try {
      if (!version.current) {
        const label = t('ui.local_versions.switch', '切换本地版本')
        const res = await window.pywebview.api.mod_select_local_version(mod.path_hash, version.id, [...modStore.activeIds])
        if (!checkResult(res, label)) return
        const ok = await appStore.refreshModCoreData(label, { preserveListState: true, refreshRelated: false })
        const current = modStore.allModsMap.get(pid)
        if (!ok || current?.path_hash !== mod.path_hash || current.local_version_id !== version.id) return
      }
      await modStore.changeModsActive([pid], true)
    } finally {
      switching.value = false
    }
  }
  const indexedDrop = (event, update) => {
    const index = rows.value.slice(0, event.index).filter(row => !row.locked).length
    return update({ ...event, index })
  }
  return { rows, childHeight, switching, toggle, enable, indexedDrop }
}
