import assert from 'node:assert/strict'
import test from 'node:test'
import { planLogOrder } from '../src/features/ai/logIssueOrder.js'

const core = 'ludeon.rimworld'
const dlc = core + '.odyssey'
const issue = (...pairs) => ({
  cause: 'order', mods: pairs.map(([package_id]) => ({package_id})),
  moves: pairs.map(([package_id, after]) => ({package_id, after})),
})
const asset = token => ({name: token, path: 'Mods/' + token})
const active = Object.freeze(['a_steam', 'x', core, dlc, 'b_local', 'z'])

test('only moves the named active package, keeping the Core + DLC block and source tokens', () => {
  const result = planLogOrder(active, issue(['A', core]), asset)
  assert.deepEqual(result.ids, ['x', core, dlc, 'a_steam', 'b_local', 'z'])
  assert.deepEqual(result.changes, [{token: 'a_steam', name: 'a_steam', from: 1, to: 4}])
  assert.equal(planLogOrder(result.ids, issue(['a', core]), asset).error, 'done')
})

test('chained, shared and multiple anchors retain unaffected order', () => {
  const result = planLogOrder(active, issue(['a', 'x'], ['a', 'b'], ['x', 'b']), asset)
  assert.deepEqual(result.ids, [core, dlc, 'b_local', 'x', 'a_steam', 'z'])
  assert.deepEqual(planLogOrder(active, issue(['a', 'b'], ['x', 'b']), asset).ids,
    [core, dlc, 'b_local', 'a_steam', 'x', 'z'])
})

test('rejects unsupported or stale plans atomically', () => {
  for (const invalid of [
    {...issue(['a','b']), cause: 'conflict'}, {...issue(['a','b']), mods: [{package_id:'x'}]},
    issue(['inactive', 'b']), issue(['a', 'inactive']), issue(['a','a']), issue(['a','x'], ['x','a']),
    issue(['a','b'], [core, 'b']), issue([dlc, 'b']), issue([{}, 'x']), issue(),
  ]) assert.ok(planLogOrder(active, invalid, asset).error)
  assert.ok(planLogOrder([...active, 'a_local'], issue(['a','b']), asset).error)
})

test('missing, disabled and protected assets cannot be moved and missing anchors cannot be used', () => {
  for (const flags of [{isMissing:true}, {disabled:true}, {path:''}, {locked:true}, {section:true}, {source:'dlc'}]) {
    const resolve = token => token === 'a_steam' ? {...asset(token), ...flags} : asset(token)
    assert.ok(planLogOrder(active, issue(['a','b']), resolve).error)
  }
  assert.ok(planLogOrder(active, issue(['a','b']), token => token === 'b_local' ? null : asset(token)).error)
})
