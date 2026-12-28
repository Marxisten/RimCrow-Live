import test from 'node:test'
import assert from 'node:assert/strict'
import { planCoexistence } from '../src/features/mod/lib/coexistPlan.js'

const online = (id, version = '') => ({ store:'workshop', package_id:id, path:'steam/' + id, path_hash:'w-' + id, version, name:id })
const paired = (id, version = '', remote = '') => ({ ...online(id, version), store:'local', path:'mods/' + id, path_hash:'l-' + id, coexist_workshop_variant:online(id, remote) })

test('full selection only fills missing Steam packages, independent of selected source', () => {
  const local = paired('one','1','2')
  const locked = { ...paired('two'), version_lock:{} }
  const same = paired('same','2','2')
  const missing = paired('no.version')
  const recent = online('new')
  const all = [local, locked, same, missing, recent, online('ludeon.rimworld'), { ...online('conflict'), has_package_conflict:true }]
  const map = new Map(all.map(mod => [mod.package_id,mod]))
  const selection = [online('one_steam'), ...all, online('new'), { ...online('skip'), is_coexistence:true }]
  const plan = planCoexistence(selection,map)
  assert.deepEqual(plan.pathHashes,['w-new'])
  assert.deepEqual(plan.updateHashes,['w-one','w-no.version'])
  assert.equal(plan.lockedCount,1)
  assert.equal(plan.sameCount,1)
  assert.equal(plan.existingCount,4)
  assert.equal(plan.skippedCount,selection.length - 1)
  assert.equal(locked.version_lock.missing,undefined)
})

test('disabled twins, stale projections, missing mods and local-only copies stay untouched', () => {
  const selection = [online('x'), { ...online('y'),disabled:true }, { ...online('z'),isMissing:true },
    { ...online('alone'),store:'local' },{ ...online('marked'),is_coexistence:true }]
  const map = new Map(selection.map(mod => [mod.package_id,mod]))
  const plan = planCoexistence(selection, map, new Map([['x_local', {}]]))
  assert.deepEqual(plan.pathHashes,[])
  assert.deepEqual(plan.updateHashes,[])
})

test('a self library is only an explicit copy source, never a Steam update target', () => {
  const row = { ...online('lib'),store:'self' }
  const map = new Map([['lib',row]])
  assert.deepEqual(planCoexistence([row],map).pathHashes,[])
  assert.deepEqual(planCoexistence([row],map,new Map(),'self').pathHashes,['w-lib'])
})
