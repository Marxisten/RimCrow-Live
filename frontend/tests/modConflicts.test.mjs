import test from 'node:test'
import assert from 'node:assert/strict'
import { buildModConflicts, buildLogConflicts, filterConflicts, canDeactivate } from '../src/features/mod/lib/modConflicts.js'

const mod = (pid, extra = {}) => ({
  package_id: pid, path: 'Mods/' + pid, path_hash: pid, store: 'local', name: pid, ...extra,
})
const scan = (instances, activeIds = instances.map(m => m.package_id), options = {}) =>
  buildModConflicts({ instances, activeIds, version: '1.7.1234', ...options })

test('a reciprocal conflict appears once, with both declarations and any supporting brief', () => {
  const a = mod('a.one', {
    incompatible_mods: ['B.TWO', 'a.one'],
    rules: { incompatible: [{ target_id: 'b.two', source: { type: 'native' } }] },
    ai_brief: { state: 'ready', conflicts: [{ name: 'B.Two', evidence: 'Do not use with B.Two.' }] },
  })
  const b = mod('b.two', { incompatible_mods: [{ package_id: 'A.One' }] })
  const { rows } = scan([a, b])
  assert.equal(rows.length, 1)
  assert.equal(rows[0].category, 'declared')
  assert.deepEqual(rows[0].evidence.map(e => e.owner.name).sort(), ['a.one', 'a.one', 'b.two'])
  assert.ok(rows[0].evidence.some(e => e.text === 'Do not use with B.Two.'))
  assert.equal(scan([a, b], ['a.one']).rows[0].category, 'avoided')
})

test('the active source alone contributes current issues, with separate physical brief text and workshop identity', () => {
  const a = mod('a', { incompatible_mods: ['b'] })
  const workshop = mod('a', { active_package_token: 'a_steam', store: 'workshop', path_hash: 'steam' })
  const b = mod('b', { name: 'B Title', workshop_id: '123456789' })
  const brief = {
    state: 'ready', source: 'steam', source_text: 'Intro\nIncompatible with B Title.\nOutro',
    conflicts: [{ name: 'Old name', workshop_id: '123456789' }, { name: 'B Title' }],
  }
  const { rows, activeCount, availableCount } = scan([a, workshop, b], ['A_STEAM', 'b'], {
    lookup: m => m.path_hash === 'steam' ? brief : {},
  })
  assert.deepEqual([activeCount, availableCount], [2, 3])
  assert.deepEqual(rows.map(r => r.category), ['potential', 'avoided'])
  const [potential, avoided] = rows
  assert.equal(potential.mods[0].token, 'a_steam')
  assert.equal(potential.mods[0].status, 'active')
  assert.equal(avoided.mods[0].status, 'inactive')
  assert.ok(potential.evidence.some(e => e.text.includes('Incompatible with B Title.')))
  assert.equal(potential.mods[1].workshopId, '123456789')
})

test('unknown or ambiguous mentions stay unresolved, never promoted through a partial or conflicting name match', () => {
  const a = mod('a', {
    ai_brief: {
      state: 'ready', source_text: 'Incompatible with Same Title, Spec, Unique, A or Other.',
      conflicts: [
        { name: 'Same Title' }, { name: 'Spec' }, { name: 'Unique', workshop_id: '98765432' },
        { name: 'A', package_id: 'a' }, { name: 'Other', package_id: 'missing' },
      ],
      related: [{ name: 'Unique' }],
    },
  })
  const { rows } = scan([a, mod('b', { name: 'Same Title' }), mod('c', { name: 'Same Title' }), mod('d', { name: 'Unique' })])
  assert.equal(rows.length, 4)
  assert.ok(rows.every(r => r.category === 'unresolved' && !r.mods[1].token))
  assert.equal(rows.find(r => r.mods[1].name === 'Unique').mods[1].workshopId, '98765432')
})

test('a workshop link identifies the named physical copy even with a different active fork of the same package', () => {
  const source = mod('a', { ai_brief: { state: 'ready', conflicts: [
    { name: 'Original', workshop_id: '11223344', evidence: 'Incompatible with Original' },
  ] } })
  const fork = mod('b', { name: 'Fork', workshop_id: '44332211' })
  const original = mod('b', {
    name: 'Original', alias_name: 'Translated', store: 'workshop', active_package_token: 'b_steam',
    workshop_id: '11223344', path_hash: 'b-workshop',
  })
  const { rows } = scan([source, fork, original], ['a', 'b'])
  assert.equal(rows[0].category, 'avoided')
  assert.equal(rows[0].mods[1].token, 'b_steam')
  assert.equal(rows[0].mods[1].workshopId, '11223344')
  assert.equal(scan([source, fork, original], ['a', 'b_steam']).rows[0].category, 'potential')
})

test('unmatched names cannot attach to a declaration by accident and incomplete brief fields are ignored', () => {
  const source = mod('a', { incompatible_mods: ['b'], ai_brief: {
    state: 'partial', steps: { conflicts: true }, conflicts: [{ name: 'b' }],
  } })
  const target = mod('b', { name: 'Test Library', alias_name: 'Translated', ai_brief: {
    state: 'partial', steps: { conflicts: false }, conflicts: [{ name: 'Other' }],
  } })
  const { rows } = scan([source, target])
  assert.deepEqual(rows.map(r => r.category), ['declared', 'unresolved'])
  assert.equal(rows[0].evidence.length, 1)
  assert.equal(rows[1].mods[1].name, 'b')
  assert.deepEqual(filterConflicts(rows, { query: 'test library' }), [rows[0]])
})

test('unsatisfied dependencies differentiate inactive alternatives, disabled assets, missing files and installed providers', () => {
  const a = mod('a', { dependencies_mods: [
    { package_id: 'b', alternatives: ['c'] },
    { package_id: 'd', alternatives: ['e'] },
    { package_id: 'f', workshop_url: 'steam://url/CommunityFilePage/12345678', display_name: 'Library' },
    { package_id: 'g' },
  ], rules: { dependencies: [{ target_id: 'f' }] } })
  const instances = [a, mod('c'), mod('e'), mod('f', { isMissing: true })]
  const options = { disabledMods: [mod('g', { disabled: true })] }
  const { rows } = scan(instances, ['a', 'c_steam', 'f', 'g'], options)
  // An unavailable Steam token does not turn an inactive local copy into an active provider.
  assert.deepEqual(rows.map(r => r.mods[1].status), ['inactive', 'inactive', 'missing', 'disabled'])
  const enabled = scan(instances, ['a', 'c', 'f', 'g'], options)
  assert.ok(enabled.rows.every(r => r.category === 'dependency'))
  assert.deepEqual(enabled.rows.map(r => r.mods[1].pid), ['e', 'f', 'g'])
  assert.equal(enabled.rows[1].mods[1].name, 'Library')
  assert.equal(enabled.rows[1].mods[1].workshopId, '12345678')
  assert.equal(scan(instances, ['c'], options).rows.length, 0)
})

test('only current game declarations and effective rules count, with source and comment intact', () => {
  const a = mod('a', {
    incompatible_mods: [{ package_id: 'b', version_requirement: ['1.6'] }, { package_id: 'c', version_requirement: ['1.7'] }],
    dependencies_mods: [{ package_id: 'other', version_requirement: ['1.5'] }],
    rules: {
      incompatible: [
        { target_id: 'b', effective: false },
        { target_id: 'd', source: { type: 'community', name: 'Community', detail: { comment: 'Patch clash' } } },
      ],
      dependencies: [{ target_id: 'lib' }],
    },
  })
  const { rows } = scan([a, mod('b'), mod('c'), mod('d')])
  assert.deepEqual(rows.map(r => r.mods[1].pid), ['c', 'd', 'lib'])
  assert.equal(filterConflicts(rows, { category: 'declared', source: 'rule', query: 'commUNITY patch' })[0], rows[1])
  assert.deepEqual(filterConflicts(rows, { category: 'dependency', source: 'rule', query: 'patch' }), [])
})

test('log groups keep original lines, excerpts, counts and match method even when packages are inactive or absent', () => {
  const inventory = scan([mod('a'), mod('b')], ['a'])
  const data = { filename: 'Player-prev.log', rows: [
    { pids: ['A', 'a', 'b', 'gone'], line: 42, kind: 'conflict', message: 'Text with <tag>', count: 7, match: 'stack', detail: 'stack frame' },
    { pids: [], line: 77, kind: 'exception', message: 'No known package', count: 1, match: 'unresolved' },
  ] }
  const rows = buildLogConflicts(data, inventory.byPid)
  assert.deepEqual(rows[0].mods.map(m => m.status), ['active', 'inactive', 'missing'])
  assert.deepEqual(rows.map(r => r.category), ['conflict', 'exception'])
  assert.equal(filterConflicts(rows, { source: 'stack', query: 'prev.log:42 <tag>' })[0], rows[0])
  assert.equal(rows[0].log.count, 7)
  assert.equal(rows[0].log.detail, 'stack frame')
  assert.equal(rows[1].mods.length, 0)
  assert.equal(inventory.rows.length, 0)
})

test('a named conflict is the first clue even when key bindings and unassigned exceptions came first', () => {
  const inventory = scan([mod('a'), mod('b')], ['a', 'b'])
  const data = { filename: 'Player.log', rows: [
    { pids: [], line: 1, kind: 'keybinding', message: 'Key binding conflict: I', count: 1, match: 'unresolved' },
    { pids: [], line: 2, kind: 'exception', message: 'Exception', count: 1, match: 'unresolved' },
    { pids: ['a','b'], line: 50, kind: 'conflict', message: 'Potential conflict', count: 1, match: 'explicit' },
  ] }
  const rows = buildLogConflicts(data, inventory.byPid)
  assert.equal(rows[0].log.line, 50)
  assert.equal(filterConflicts(rows, {category:'conflict'}).length, 1)
  assert.equal(filterConflicts(rows, {category:'keybinding'})[0].log.line, 1)
})

test('deactivation requires the original active physical asset and never permits a locked list or official content', () => {
  const a = mod('a', { incompatible_mods: ['ludeon.rimworld', 'demo.dlc'] })
  const items = [a, mod('ludeon.rimworld'), mod('demo.dlc', { source: 'dlc' })]
  const { byPid } = scan(items)
  const mods = { activeIds: items.map(m => m.package_id), takeModById: pid => items.find(m => m.package_id === pid) }
  const target = byPid.get('a')
  assert.equal(canDeactivate(mods, target), true)
  assert.equal(canDeactivate(mods, byPid.get('ludeon.rimworld')), false)
  assert.equal(canDeactivate(mods, byPid.get('demo.dlc')), false)
  assert.equal(canDeactivate({ ...mods, activeLocked: true }, target), false)
  assert.equal(canDeactivate({ ...mods, activeIds: ['a_steam'] }, target), false)
  a.local_version_id = 'switched-version'
  assert.equal(canDeactivate(mods, target), false)
  delete a.local_version_id
  a.path_hash = 'replacement'
  assert.equal(canDeactivate(mods, target), false)
})
