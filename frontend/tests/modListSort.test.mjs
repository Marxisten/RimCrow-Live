import assert from 'node:assert/strict'
import test from 'node:test'
import { effectScope, reactive } from 'vue'
import { useModListQuery } from '../src/features/mod/list/useModListQuery.js'

const setup = (t, listId = 'active') => {
  const mods = reactive({
    z: { name: 'Zulu', alias_name: 'Alpha', display_name: '000' },
    a: { name: 'Alpha', alias_name: 'Zulu' },
    m: { name: 'Middle', alias_name: '' },
    b: { name: 'Bravo' },
  })
  const props = reactive({ listId, modelValue: ['z', 'a', 'm', 'b'] })
  const scope = effectScope()
  t.after(() => scope.stop())
  const query = scope.run(() => useModListQuery({
    props, appStore: { settings: { ui: {} }, scalePx: value => value },
    modStore: { takeModById: id => mods[id] }, searchStore: {}, toast: {},
    normalizeTokenId: value => value, normalizeCanonicalId: value => value,
  }))
  return { mods, props, query }
}

test('only the inactive list starts in series order and uses numeric names', t => {
  for (const listId of ['active', 'temp', 'inactive']) {
    const { mods, props, query } = setup(t, listId)
    mods.z = { name: '[FSF] Mod 10' }
    mods.a = { name: 'fsf-Mod ０２' }
    mods.m = { name: '12 Chairs' }
    mods.b = { name: 'Arrow' }
    const original = [...props.modelValue]
    assert.equal(query.sortMode.value, listId === 'inactive' ? 'series' : 'default')
    assert.equal(query.SORT_MENU_GROUPS.value[0].items.includes('series'), listId === 'inactive')
    if (listId !== 'inactive') assert.deepEqual(query.displayList.value, original)
    else assert.deepEqual(query.displayList.value, ['m', 'b', 'a', 'z'])
    query.sortMode.value = 'name'
    const upstream = [...original].sort((a,b) => mods[a].name.localeCompare(mods[b].name))
    assert.deepEqual(query.displayList.value, listId === 'inactive' ? ['m', 'b', 'a', 'z'] : upstream)
    assert.deepEqual(props.modelValue, original)
  }
})

test('inactive series follow same-initial bases without grouping by shared frameworks', t => {
  const { mods, props, query } = setup(t, 'inactive')
  mods.z = { name: 'Azure translation', is_language_pack: true, language_pack_owner_result: {
    summary_confidence: 'high', owners: [{ package_id: 'a' }],
  } }
  mods.b = { name: 'Beta' }
  mods.m = { name: 'Addon', rules: { dependencies: [{ target_id: 'a' }, { target_id: 'shared.framework' }] } }
  mods.a = { name: 'Alpha', dependencies_mods: [{ package_id: 'shared.framework' }] }
  mods['shared.framework'] = { name: 'Shared framework' }
  props.modelValue.push('shared.framework')
  assert.deepEqual(query.displayList.value, ['a','z','m','b','shared.framework'])
  query.isSortAsc.value = false
  assert.deepEqual(query.displayList.value, ['shared.framework','b','a','z','m'])
  query.isSortAsc.value = true
  query.sortMode.value = 'name'
  assert.deepEqual(query.displayList.value, ['m','a','z','b','shared.framework'])
  query.sortMode.value = 'series'
  props.modelValue = ['z','m','b']
  assert.deepEqual(query.displayList.value, ['m','z','b'])
  query.clearSort()
  assert.deepEqual(query.displayList.value, ['z','m','b'])
})

test('inactive expansions sharing an explicit series.core package stay below the base', t => {
  const { mods, props, query } = setup(t, 'inactive')
  mods['author.series.core'] = { name: 'Series Core' }
  mods['author.series.biome'] = { name: 'S Biome', rules: { load_after: [{ target_id: 'author.series.core' }] } }
  mods['author.other'] = { name: 'Badges', rules: { load_after: [{ target_id: 'author.series.core' }] } }
  props.modelValue = ['author.series.biome', 'author.series.core', 'author.other']
  assert.deepEqual(query.displayList.value, ['author.other', 'author.series.core', 'author.series.biome'])
})

test('a Big and Small translation stays under B even when Oops is its last visible target', t => {
  const { mods, props, query } = setup(t, 'inactive')
  mods.b = { name: 'Big and Small - Genes' }
  mods.z = { name: 'Big and Small 大与小系列基因与异种简中汉化包', is_language_pack: true,
    language_pack_owner_result: { summary_confidence: 'medium', owners: [{ package_id: 'b' }, { package_id: 'm' }] } }
  mods.a = { name: 'Birds' }
  mods.m = { name: 'Oops all BUGPARTS 2' }
  mods.outfit = { name: 'Outfit Stands Plus' }
  props.modelValue.push('outfit')
  assert.deepEqual(query.displayList.value, ['b', 'z', 'a', 'm', 'outfit'])
  query.isSortAsc.value = false
  assert.deepEqual(query.displayList.value, ['outfit', 'm', 'a', 'b', 'z'])
  // With the B target filtered out, the remaining O target cannot capture the translation.
  props.modelValue = ['z', 'm', 'a']
  assert.deepEqual(query.displayList.value, ['m', 'a', 'z'])
  query.isSortAsc.value = true
  assert.deepEqual(query.displayList.value, ['z', 'a', 'm'])
  assert.deepEqual(props.modelValue, ['z', 'm', 'a'])
})

test('aliases, dependency chains and core packages cannot move rows across initials or leading numbers', t => {
  const { mods, props, query } = setup(t, 'inactive')
  mods['x.series.core'] = { name: 'Omega' }
  mods['x.series.mine'] = { name: 'Zulu', alias_name: '[Ｂ] Mine' }
  mods.a = { name: 'Apple', dependencies_mods: [{ package_id: 'x.series.mine' }] }
  mods.b = { name: 'Berries' }
  mods.m = { name: '１０ Lives', rules: { dependencies: [{ target_id: 'z' }] } }
  mods.z = { name: '2 Birds' }
  mods.other = { name: '3 Dogs' }
  props.modelValue = ['x.series.core', 'a', 'm', 'b', 'x.series.mine', 'z', 'other']
  const expected = ['z', 'other', 'm', 'a', 'b', 'x.series.mine', 'x.series.core']
  assert.deepEqual(query.displayList.value, expected)
  query.isSortAsc.value = false
  assert.deepEqual(query.displayList.value, expected.toReversed())
})

test('inactive refresh, source tokens and cyclic dependencies never drop or duplicate rows', t => {
  const { mods, props, query } = setup(t, 'inactive')
  mods.m = { name: 'Bee', rules: { dependencies: [{ target_id: 'b' }] } }
  mods.b = { name: 'B', rules: { dependencies: [{ target_id: 'm' }] } }
  mods.z_steam = { name: 'Z', dependencies_mods: [{ package_id: 'missing' }] }
  props.modelValue = ['z_steam','b','m']
  assert.deepEqual(query.displayList.value, ['b', 'm', 'z_steam'])
  props.modelValue = ['z_steam','m']
  mods.c = { name: 'C' }
  props.modelValue.push('c')
  assert.deepEqual(query.displayList.value, ['m', 'c', 'z_steam'])
})

test('name ordering prefers aliases in active, inactive and temporary lists', t => {
  for (const listId of ['active', 'inactive', 'temp']) {
    const { props, query } = setup(t, listId)
    query.sortMode.value = 'name'
    assert.deepEqual(query.displayList.value, ['z', 'b', 'm', 'a'])
    query.isSortAsc.value = false
    assert.deepEqual(query.displayList.value, ['a', 'm', 'b', 'z'])
    assert.deepEqual(props.modelValue, ['z', 'a', 'm', 'b'])
    assert.equal(query.allowSort.value, false)
    query.clearSort()
    assert.deepEqual(query.displayList.value, props.modelValue)
    assert.equal(query.allowSort.value, true)
  }
})

test('original name ordering ignores aliases and display names in both directions', t => {
  const { mods, query } = setup(t)
  query.sortMode.value = 'original_name'
  assert.deepEqual(query.displayList.value, ['a', 'b', 'm', 'z'])
  mods.a.alias_name = '000'
  mods.z.alias_name = 'zzz'
  assert.deepEqual(query.displayList.value, ['a', 'b', 'm', 'z'])
  query.isSortAsc.value = false
  assert.deepEqual(query.displayList.value, ['z', 'm', 'b', 'a'])
  assert.ok(query.SORT_MENU_GROUPS.value[0].items.includes('original_name'))
  assert.equal(query.SORT_MODE_MAP.value.original_name, '原名')
})

test('editing or clearing an alias immediately updates name ordering', t => {
  const { mods, query } = setup(t)
  query.sortMode.value = 'name'
  assert.equal(query.displayList.value[0], 'z')
  mods.z.alias_name = 'Zzzz'
  assert.equal(query.displayList.value.at(-1), 'z')
  mods.a.alias_name = ''
  assert.equal(query.displayList.value[0], 'a')
})

test('both name modes fall back to the list token for missing names or mods', t => {
  const { mods, props, query } = setup(t)
  mods.b.name = ''
  props.modelValue = ['d', 'b']
  for (const mode of ['name', 'original_name']) {
    query.sortMode.value = mode
    assert.deepEqual(query.displayList.value, ['b', 'd'])
  }
})
