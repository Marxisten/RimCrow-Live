import { test } from 'node:test'
import assert from 'node:assert/strict'
import { planCollection, applyCollectionPlan } from '../src/features/workspace/lib/collectionPlan.js'
import { groupChanges } from '../src/features/mod/lib/groupChanges.js'

const active = ['h', 'ludeon.rimworld', 'ludeon.rimworld.royalty', 'b_steam', 'zh', 'a']
const available = ['a_steam', 'c', 'b']
const report = { package_ids: available, skipped: [{ workshop_id: '81', reason:'trash' }, { workshop_id:'84', reason:'invalid' }] }
const build = (mode, data = report) => planCollection(active, data, mode, () => true)
test('intersection preserves non-member positions, local and Steam selections; no uninstalled addition', () => {
  const p = build()
  assert.deepEqual(p.next, ['h', 'ludeon.rimworld', 'ludeon.rimworld.royalty', 'a', 'zh', 'b_steam'])
  assert.equal(p.moved.length, 2)
  assert.equal(p.kept.length, 4)
  assert.deepEqual(p.skipped.map(x => x.reason), ['trash','invalid','inactive'])
  assert.deepEqual(available, ['a_steam', 'c', 'b'])
})
test('merge fills collection slots then appends overflow without changing existing source', () => {
  const p = build('merge')
  assert.deepEqual(p.next, ['h', 'ludeon.rimworld', 'ludeon.rimworld.royalty', 'a', 'zh', 'c', 'b_steam'])
  assert.deepEqual(p.added.map(x => x.token), ['c'])
  assert.equal(p.switched.length + p.removed.length, 0)
})
test('full replacement discloses source changes and removals; active DLC retained', () => {
  const p = build('replace')
  assert.deepEqual(p.next, ['ludeon.rimworld', 'ludeon.rimworld.royalty', 'a_steam', 'c', 'b'])
  assert.deepEqual(p.switched.map(x => [x.oldToken, x.token]), [['a','a_steam'],['b_steam','b']])
  assert.deepEqual(p.removed.map(x => x.token), ['h','zh'])
})
test('guard empty, repeated, disabled or invalid rows, blocked sources and ghosts', () => {
  assert.deepEqual(build('replace',{ package_ids:[] }).next, active)
  assert.deepEqual(build('intersection',{ package_ids:['other'] }).next, active)
  const p = planCollection(active, {package_ids:['a','a_steam','b','blocked','ludeon.rimworld']}, 'replace', x=>x!=='blocked')
  assert.deepEqual(p.next,['ludeon.rimworld','ludeon.rimworld.royalty','a','b'])
  assert.equal(p.skipped.length,3)
  const stale = planCollection(active, report, 'merge', x=>x!=='b_steam')
  assert.deepEqual(stale.next, [...active,'c'])
  assert.ok(stale.skipped.some(x=>x.reason==='unavailable'))
})
test('apply uses one history transaction, preserves untouched temporary and inactive order, rejects stale previews and locks', async () => {
  let writes=0
  const mods={activeIds:[...active],inactiveIds:['extra','c','manual'],tempIds:['pending'],allowActiveEdit:()=>true,hasRealModById:()=>true,
    setListIds:(name,list)=>{mods[name+'Ids']=list},runListHistoryTransaction:async(meta,apply)=>{writes++;return apply()}}
  const plan=build('replace')
  assert.equal(await applyCollectionPlan(mods,plan,'test'),true)
  assert.equal(writes,1)
  assert.deepEqual(mods.activeIds,plan.next)
  assert.deepEqual(mods.tempIds,['pending'])
  assert.deepEqual(mods.inactiveIds,['h','zh','extra','manual'])
  assert.equal(await applyCollectionPlan(mods,plan,'test'),false)
  mods.activeIds=[...active]
  mods.allowActiveEdit=()=>false
  assert.equal(await applyCollectionPlan(mods,plan,'test'),false)
  assert.equal(writes,1)
})
test('group enable keeps active sources, skips temp and blocked items and uses the actual inactive token',()=>{
  const mods={activeIds:['existing_steam','other'],inactiveIds:['b_steam','blocked','a'],tempIds:['pending'],hasRealModById:x=>x!=='blocked'}
  const result=groupChanges(mods,['a','a_steam','existing','b','pending','missing','blocked'])
  assert.deepEqual(result.enable,['a','b_steam'])
  assert.deepEqual(result.disable,['existing_steam'])
  assert.equal(result.unavailable,2)
  assert.equal(result.temporary,1)
  assert.deepEqual(groupChanges(mods,['existing']).enable,[])
  assert.deepEqual(groupChanges(mods,['pending','b']).disable,[])
})
