const hasChinese = value => /[\u3400-\u9fff]/u.test(value || '')

export function modSubtitle(mod) {
  if (!mod?.name || mod.isMissing || hasChinese(mod.name)) return ''
  return mod.title_zh?.trim() || mod.previous_title_zh?.trim() || ''
}

export function listModTitle(mod, chinese) {
  return (chinese && modSubtitle(mod)) || mod?.alias_name || mod?.name || ''
}

export function missingModTitles(mods) {
  const missing = new Map()
  for (const mod of mods) {
    if (!mod?.path_hash || !mod.path || mod.disabled || mod.isMissing || !mod.name?.trim()
      || mod.source === 'core' || mod.source === 'dlc' || hasChinese(mod.name) || mod.title_zh?.trim()) continue
    missing.set(mod.path_hash, mod)
  }
  return [...missing.values()]
}

export function applyModTitles(mods, rows) {
  const results = new Map(rows.map(row => [row.path_hash, row]))
  for (const mod of mods) {
    for (const item of [mod, mod.coexist_workshop_variant]) {
      const row = results.get(item?.path_hash)
      if (row?.title_zh && item.name === row.name) {
        item.title_zh = row.title_zh
        item.previous_title_zh = ''
      }
    }
  }
}
