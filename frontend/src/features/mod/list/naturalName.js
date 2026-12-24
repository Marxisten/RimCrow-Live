import { hasUsableLanguagePackOwnership, isLanguagePackType, normalizePackageId } from '../lib/modIdentity.js'

// 只用于停用栏。忽略括号等标点，保留 [FSF] 中的字母，整段数字按数值比较。
export function naturalNameKey(value) {
  const tokens = String(value ?? '').normalize('NFKC').toLowerCase().match(/[0-9]+|[\p{L}\p{N}]/gu)
  if (!tokens) return [[2, 0, '']]
  return tokens.map(token => {
    if (!/^[0-9]/.test(token)) return [1, token.codePointAt(0), '']
    // 按有效位数和数字串比较，超长数字也不会丢精度。
    const digits = token.replace(/^0+(?=[0-9])/, '')
    return [0, digits.length, digits]
  })
}

function compareNamePart(a, b) {
  return a[0] - b[0] || a[1] - b[1] || (a[2] < b[2] ? -1 : a[2] > b[2] ? 1 : 0)
}

export function compareNameKeys(a, b) {
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    const diff = compareNamePart(a[i], b[i])
    if (diff) return diff
  }
  return a.length - b.length
}

const isFramework = ({ pid, mod }) => (
  pid === 'brrainz.harmony' || pid === 'erdelf.humanoidalienraces' || pid === 'nals.facialanimation'
  || pid === 'ludeon.rimworld' || pid.startsWith('ludeon.rimworld.')
  || /framework|library|\.lib\b|lib$/i.test(pid) || /\b(framework|library)\b/i.test(mod.name)
)

// 停用栏仅使用当前可见的副本，既不查询启用列表，也不向它补入前置。
export function orderInactiveNames(ids, lookup, mode, ascending) {
  const rows = ids.map(id => {
    const mod = lookup(id) || {}
    const name = (mode !== 'original_name' && mod.alias_name) || mod.name || id
    return { id, pid: normalizePackageId(id), mod, key: naturalNameKey(name) }
  })
  rows.sort((a, b) => {
    const diff = compareNameKeys(a.key, b.key) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0)
    return ascending ? diff : -diff
  })
  if (mode !== 'series') return rows.map(row => row.id)

  // 先按显示名的首字或完整数字分段。依赖、循环和多目标汉化都只能在段内移动。
  const result = []
  for (let start = 0; start < rows.length;) {
    let end = start + 1
    while (end < rows.length && compareNamePart(rows[start].key[0], rows[end].key[0]) === 0) end++
    if (end === start + 1) {
      result.push(rows[start].id)
    } else {
      for (const id of orderSeriesGroup(rows.slice(start, end))) result.push(id)
    }
    start = end
  }
  return result
}

function orderSeriesGroup(rows) {
  const visible = new Map(rows.map(row => [row.pid, row]))
  const children = new Map()
  const translations = []
  const hasParent = new Set()
  const attach = (parent, row) => {
    if (!children.has(parent)) children.set(parent, [])
    children.get(parent).push(row)
    hasParent.add(row)
  }
  for (const row of rows) {
    const { mod } = row
    if (isLanguagePackType(mod)) {
      if (hasUsableLanguagePackOwnership(mod)) translations.push(row)
      continue
    }
    if (isFramework(row)) continue
    // 优先根据明确依赖聚拢。兼容性的 loadAfter 和通用库不代表同一系列。
    const parents = new Set()
    for (const dep of mod.rules?.dependencies ?? mod.dependencies_mods ?? []) {
      const parent = visible.get(normalizePackageId(dep.target_id || dep.package_id))
      if (parent && parent !== row && !isFramework(parent) && !isLanguagePackType(parent.mod)) parents.add(parent)
    }
    if (parents.size === 1) {
      attach(parents.values().next().value, row)
      continue
    }
    // 有些扩展仅声明 loadAfter，甚至没有声明。只采用完整的“作者.系列.core”，
    // 避免仅因作者相同或存在兼容性规则，就把两个独立系列合并。
    const parts = row.pid.split('.')
    if (parts.length < 3) continue
    parts[parts.length - 1] = 'core'
    const core = visible.get(parts.join('.'))
    if (core && core !== row && !isFramework(core) && !isLanguagePackType(core.mod)
        && (!parents.size || parents.has(core))) attach(core, row)
  }

  // 同级已按名称排好，倒序时也保持本体在前。循环声明中的每个条目只显示一次。
  const ordered = []
  const seen = new Set()
  const walk = root => {
    const stack = [root]
    while (stack.length) {
      const row = stack.pop()
      if (seen.has(row)) continue
      seen.add(row)
      ordered.push(row)
      const addons = children.get(row) || []
      for (let i = addons.length - 1; i >= 0; i--) stack.push(addons[i])
    }
  }
  for (const row of rows) if (!hasParent.has(row)) walk(row)
  for (const row of rows) if (!seen.has(row)) walk(row)

  // 多目标汉化跟在本段最后一个可见目标之后，没有同段目标时保留自身位置。
  const positions = new Map(ordered.map((row, i) => [row.pid, i]))
  const packs = new Map()
  const attached = new Set()
  for (const row of translations) {
    let last = -1
    for (const owner of row.mod.language_pack_owner_result.owners || []) {
      const index = positions.get(normalizePackageId(owner.package_id))
      if (index != null && index > last && !isLanguagePackType(ordered[index].mod)) last = index
    }
    if (last < 0) continue
    if (!packs.has(last)) packs.set(last, [])
    packs.get(last).push(row.id)
    attached.add(row)
  }
  return ordered.flatMap((row, index) => attached.has(row) ? [] : [row.id, ...(packs.get(index) || [])])
}
