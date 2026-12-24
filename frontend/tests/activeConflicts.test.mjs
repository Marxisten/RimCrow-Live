import assert from 'node:assert/strict'
import test from 'node:test'
import { createPinia, setActivePinia } from 'pinia'
import { effectScope, nextTick, reactive } from 'vue'
import { useAppStore } from '../src/app/stores/appStore.js'
import { useModStore } from '../src/features/mod/stores/modStore.js'
import { useProfileStore } from '../src/features/profiles/profileStore.js'
import { useModListQuery } from '../src/features/mod/list/useModListQuery.js'
import { normalizePackageId, normalizePackageToken } from '../src/features/mod/lib/modIdentity.js'

const mod = (package_id, extra = {}) => ({
  package_id, name: package_id.toUpperCase(), path: 'Mods/' + package_id,
  path_hash: package_id, store: 'self', supported_versions: ['1.7'], ...extra,
})
const rule = (target_id, extra = {}) => ({target_id, source: { name: 'community' }, ...extra})
const rules = (...incompatible) => ({incompatible})
function setup(t, items, active = items.map(m => m.package_id)) {
  setActivePinia(createPinia())
  globalThis.document = { documentElement: {style:{setProperty() {}},dataset:{},classList:{toggle() {}}} }
  const api = { get_workshop_details_by_package_ids: async () => ({status:'success', data:{}}) }
  globalThis.window = { pywebview:{api}, setTimeout, clearTimeout, addEventListener() {}, removeEventListener() {} }
  const appStore = useAppStore()
  appStore.settings.check_language_support = false
  useProfileStore().activeContext = {profile_id:'test',game_version:'1.7.5041 rev1065'}
  const mods = useModStore()
  mods.setMods({all_mods:items, active_load_order:active})
  const scope = effectScope()
  t.after(() => scope.stop())
  const query = scope.run(() => useModListQuery({
    props:reactive({listId:'active',get modelValue() { return mods.activeIds }}),
    appStore, modStore:mods, searchStore:{}, toast:{},
    normalizeTokenId:normalizePackageToken, normalizeCanonicalId:normalizePackageId,
  }))
  const opponents = id => (mods.modIssues.get(id) || []).filter(i => i.type === 'incompatible').map(i => i.targetId)
  return {mods, query, opponents}
}

test('one declaration marks both active copies and reciprocal declarations do not double-count', t => {
  const { mods, opponents } = setup(t, [
    mod('a',{rules:rules(rule('B'),rule('c'))}),
    mod('b',{rules:rules(rule('a'))}), mod('c'), mod('d'),
  ])
  assert.deepEqual(opponents('a'), ['b','c'])
  assert.deepEqual(opponents('b'), ['a'])
  assert.deepEqual(opponents('c'), ['a'])
  assert.match(mods.modIssues.get('c')[0].message, /community.*A/)
  const summary = mods.getListIssues('active')
  assert.deepEqual([...summary.conflictIds], ['a','b','c'])
  assert.equal(summary.count, 0)
  assert.deepEqual(summary.stats, {})
})

test('both endpoints name the actual About.xml owner even when neither description mentions the pair', t => {
  const framework = 'v1024.ebframework', optimizer = 'taranchuk.performanceoptimizer'
  const { mods, opponents } = setup(t, [
    mod(framework,{name:'Elite Bionics Framework',incompatible_mods:[{package_id:optimizer}],ai_brief:{state:'ready',conflicts:[]}}),
    mod(optimizer,{name:'Performance Optimizer',ai_brief:{state:'ready',conflicts:[]}}),
  ])
  for (const pid of [framework, optimizer]) {
    const issue = mods.modIssues.get(pid).find(row => row.type === 'incompatible')
    assert.match(issue.message,/Elite Bionics Framework.*About\.xml/)
    assert.doesNotMatch(issue.message,/Performance Optimizer 的 About\.xml/)
  }
  mods.activeIds = [optimizer]
  assert.deepEqual(opponents(optimizer), [])
})

test('warning and conflict filters switch directly, keep other filters and never change active order', async t => {
  const { mods, query } = setup(t, [
    mod('a',{rules:rules(rule('b')),supported_versions:['1.6']}), mod('b'),
    mod('c',{supported_versions:['1.5']}), mod('d'),
  ])
  const summary = mods.getListIssues('active')
  assert.equal(summary.count, 2)
  assert.equal(summary.warnCount, 2)
  assert.equal(summary.errorCount, 0)
  assert.deepEqual(summary.stats.version_mismatch, ['a','c'])
  query.toggleIssueFilter()
  assert.deepEqual(query.displayList.value, ['a','c'])
  query.toggleIssueTypeFilter('incompatible')
  assert.deepEqual(query.displayList.value, ['a','b'])
  query.toggleIssueFilter()
  assert.deepEqual(query.displayList.value, ['a','c'])
  query.toggleIssueTypeFilter('incompatible')
  query.toggleIssueTypeFilter('incompatible')
  assert.equal(query.isFiltered.value, false)
  assert.deepEqual(mods.activeIds, ['a','b','c','d'])
  query.filterByLine.value = ['a','c']
  query.toggleIssueTypeFilter('incompatible')
  assert.deepEqual(query.displayList.value, ['a'])
  await nextTick()
  mods.activeIds = ['a','c','d']
  await nextTick()
  assert.equal(query.isFilterByIssue.value, false)
  assert.deepEqual(query.displayList.value, ['a','c'])
  assert.equal(mods.getListIssues('active').conflictIds.size, 0)
})

test('inactive, missing, ignored, disabled, self, obsolete and AI-only references stay out of red conflicts', t => {
  const { mods, opponents } = setup(t, [
    mod('a',{rules:rules(rule('a'), rule('gone'),rule('off'),rule('hidden'),rule('ignored'),
      rule('b',{effective:false}),rule('c',{version_requirement:['1.6']})),
      ai_brief:{conflicts:[{name:'B',relation:'conflict'}]}}),
    mod('b'),mod('c'),mod('off'),mod('hidden',{disabled:true}),mod('ignored',{ignored_issues:['incompatible']}),
  ],['a','b','c','gone','hidden','ignored'])
  assert.deepEqual(opponents('a'), [])
  assert.equal(mods.getListIssues('active').conflictIds.size, 0)
  assert.ok(mods.getListIssues('active').stats.missing_file.includes('gone'))
})

test('only the active source contributes conflicts, including version-specific native rules', t => {
  const variant = mod('a',{path:'Workshop/a',path_hash:'steam',store:'workshop',
    incompatible_mods:[{package_id:'b',version_requirement:['1.7']}]})
  const {mods, opponents} = setup(t, [mod('a',{coexist_workshop_variant:variant}),mod('b')],['a_steam','b'])
  assert.deepEqual(opponents('b'), ['a_steam'])
  assert.deepEqual(opponents('a'), [])
  assert.deepEqual(opponents('a_steam'), ['b'])
  mods.activeIds = ['a','b']
  assert.equal(mods.getListIssues('active').conflictIds.size, 0)
  assert.deepEqual(opponents('b'), [])
})

test('downgrade and restore a pair from either endpoint while other conflicts and warnings remain', async t => {
  const { mods, opponents, query } = setup(t, [
    mod('a',{rules:rules(rule('b'),rule('c')),supported_versions:['1.6']}),
    mod('b',{rules:rules(rule('a'))}),mod('c'),
  ])
  const app = useAppStore()
  const writes = []
  window.pywebview.api.save_setting = async (key, value) => {
    writes.push([key, JSON.parse(JSON.stringify(value))])
    return {status:'success'}
  }
  const original = [...mods.activeIds]
  assert.equal(await mods.setConflictWarning('b', 'a', true), true)
  assert.equal(writes[0][0], 'conflict_warning_pairs')
  assert.equal(writes[0][1].test.length, 1)
  assert.deepEqual(opponents('a'), ['c'])
  assert.deepEqual(opponents('b'), [])
  assert.deepEqual(opponents('c'), ['a'])
  assert.equal(mods.getModIssueState('b'), 'warn')
  assert.match(mods.modIssues.get('b')[0].message, /已忽略.*A/)
  assert.deepEqual(mods.getListIssues('active').stats.version_mismatch, ['a'])
  query.toggleIssueFilter()
  assert.deepEqual(query.displayList.value, ['a','b'])
  query.toggleIssueTypeFilter('incompatible')
  assert.deepEqual(query.displayList.value, ['a','c'])
  useProfileStore().activeContext.profile_id = 'other'
  assert.deepEqual(opponents('b'), ['a'])
  useProfileStore().activeContext.profile_id = 'test'
  mods.activeIds = ['b','a','c']
  assert.deepEqual(opponents('b'), [])
  mods.activeIds = original
  assert.equal(await mods.setConflictWarning('a','b',false), true)
  assert.deepEqual(opponents('b'), ['a'])
  assert.deepEqual(opponents('a'), ['b','c'])
  assert.equal(mods.getListIssues('active').count, 1)
  assert.deepEqual(mods.activeIds, original)
  assert.equal(mods.isDirty, false)
  assert.equal(writes.length, 2)
  assert.equal(app.settings.conflict_warning_pairs.test?.length || 0, 0)
})

test('failed settings writes and stale context menus do not mask a conflict', async t => {
  const {mods, opponents} = setup(t, [mod('a',{rules:rules(rule('b'))}),mod('b')])
  let writes = 0
  useAppStore().saveSetting = async () => { writes++; return false }
  assert.equal(await mods.setConflictWarning('a','b',true), false)
  assert.deepEqual(opponents('a'), ['b'])
  mods.activeIds = ['a']
  assert.equal(await mods.setConflictWarning('a','b',true), false)
  assert.equal(writes, 1)
})
