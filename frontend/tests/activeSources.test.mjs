import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { useModStore } from '../src/features/mod/stores/modStore.js'
import { useAppStore } from '../src/app/stores/appStore.js'

const asset = (id, store, more={}) => ({
  name:id, package_id:id, path:store+'/'+id, path_hash:store+'-'+id, store, ...more,
})
const pair = (id, store='self') => asset(id, store, {coexist_workshop_variant:asset(id, 'workshop')})
const baseline = ['a_steam','ludeon.rimworld','b','online','c_steam','local']
function prepare(data={}) {
  globalThis.document = {documentElement:{dataset:{},style:{setProperty(){}},classList:{toggle(){}}}}
  globalThis.window = {pywebview:{api:{}}, setTimeout, clearTimeout, addEventListener(){}, removeEventListener(){}}
  setActivePinia(createPinia())
  const mods=useModStore()
  mods.setMods({
    all_mods:[pair('a'),pair('b','local'),pair('c'),pair('inactive'),pair('ludeon.rimworld'),
      asset('online','workshop'),asset('local','self')],
    active_load_order:[...baseline],...data,
  })
  return mods
}

test('inactive views hide both directions by default and showing copies is a view-only change',()=>{
  const mods=prepare()
  const before=JSON.stringify([mods.activeIds,mods.savedActiveIds,mods.inactiveIds,mods.savedInactiveIds,mods.tempIds])
  for (const [source,ordinary,extra] of [
    ['local','inactive',['a','c']], ['online','inactive_steam',['b_steam']], ['all','inactive',['a','b_steam','c']],
  ]) {
    mods.setInactiveSource(source)
    assert.deepEqual(mods.inactiveViewIds,[ordinary])
    assert.equal(mods.inactiveCopies.count,extra.length)
    mods.setShowInactiveCopies(true)
    assert.deepEqual(mods.inactiveViewIds,[ordinary,...extra])
    mods.selectMods(extra,extra[0])
    mods.currentTargetId=extra[0]
    mods.setShowInactiveCopies(false)
    assert.deepEqual(mods.selectedIds,[])
    assert.equal(mods.currentTargetId,'')
    assert.deepEqual(mods.inactiveViewIds,[ordinary])
  }
  assert.equal(JSON.stringify([mods.activeIds,mods.savedActiveIds,mods.inactiveIds,mods.savedInactiveIds,mods.tempIds]),before)
  assert.equal(mods.listHistoryTotal,0)
  assert.equal(mods.isDirty,false)
})

test('same names stay visible, locks stay read-only, and a released pair returns on deactivation',async()=>{
  const a=pair('first'), second=pair('second'), pinned=pair('pinned'), absent=pair('absent')
  for(const mod of [a,second,pinned,absent]) mod.name=mod.display_name='相同名称'
  pinned.version_lock={digest:'abc'}
  absent.coexist_workshop_variant.isMissing=true
  const mods=prepare({all_mods:[a,second,pinned,absent],active_load_order:['FIRST_STEAM','pinned','absent']})
  assert.deepEqual(mods.inactiveViewIds,['second'])
  assert.deepEqual(mods.inactiveCopies.locked,['pinned'])
  mods.setShowInactiveCopies(true)
  assert.deepEqual(mods.inactiveViewIds,['second','first'])
  mods.selectMods(['first_steam'])
  mods.setShowInactiveCopies(false)
  assert.deepEqual(mods.selectedIds,['first_steam'])
  assert.equal(await mods.changeModsActive(['first_steam'],false),true)
  assert.deepEqual(mods.inactiveViewIds,['first_steam','second'])
  mods.setInactiveSource('local')
  assert.deepEqual(mods.inactiveViewIds,['first','second'])
  await mods.undoListHistory()
  assert.deepEqual(mods.inactiveViewIds,['second'])
  assert.equal(await mods.switchActiveSources('local'),true)
  mods.setInactiveSource('online')
  assert.deepEqual(mods.inactiveViewIds,['second_steam'])
  mods.setShowInactiveCopies(true)
  assert.deepEqual(mods.inactiveViewIds,['second_steam','first_steam'])
})

test('an exact counterpart jump can reveal it without rewriting the enabled source',async()=>{
  const mods=prepare()
  document.querySelectorAll=()=>[]
  await mods.revealModReference('a')
  assert.equal(mods.currentTargetId,'a_steam')
  assert.equal(mods.showInactiveCopies,false)
  await mods.revealModReference('a',{exact:true})
  assert.equal(mods.showInactiveCopies,true)
  assert.equal(mods.currentTargetId,'a')
  assert.ok(mods.inactiveViewIds.includes('a'))
  assert.deepEqual(mods.activeIds,baseline)
  assert.equal(mods.isDirty,false)
})

test('the source index is shared across tabs and resets with the inventory',()=>{
  const mods=prepare()
  mods.setShowInactiveCopies(true)
  const index=mods.inactiveCopies
  mods.setInactiveSource('online')
  mods.selectMods(['a_steam'])
  mods.setInactiveSource('all')
  assert.strictEqual(mods.inactiveCopies,index)
  mods.reset()
  assert.equal(mods.showInactiveCopies,false)
  assert.equal(mods.inactiveCopies.count,0)
})

test('mixed multi-select swaps each current source, updates selection and undoes in one step',async()=>{
  const mods=prepare()
  mods.selectMods(['a_steam','b','online'],'a_steam')
  mods.currentTargetId='b'
  await mods.toggleSelectedCoexistenceSource()
  assert.deepEqual(mods.activeIds,['a','ludeon.rimworld','b_steam','online','c_steam','local'])
  assert.deepEqual(mods.selectedIds,['a','b_steam','online'])
  assert.equal(mods.currentTargetId,'b_steam')
  assert.equal(mods.lastSelectedMod.store,'self')
  assert.equal(mods.listHistoryTotal,1)
  assert.equal(mods.isDirty,true)
  assert.deepEqual(mods.savedActiveIds,baseline)
  assert.equal(await mods.undoListHistory(),true)
  assert.deepEqual(mods.activeIds,baseline)
  assert.deepEqual(mods.selectedIds,['a_steam','b','online'])
  assert.equal(mods.lastSelectedMod.store,'workshop')
  assert.equal(mods.currentTargetId,'b')
  assert.equal(mods.isDirty,false)
  assert.equal(mods.redoListHistory(),true)
  assert.deepEqual(mods.selectedIds,['a','b_steam','online'])
  assert.equal(mods.currentTargetId,'b_steam')
})

test('all enabled is independent of filters, inactive/temp rows and the saved baseline',async()=>{
  const mods=prepare()
  mods.setInactiveSource('local')
  mods.savedInactiveIds=['a_steam','inactive','b']
  mods.savedTempIds=['b','c_steam']
  mods.selectMods(['b','inactive'])
  const plan=mods.activeSourcePlan
  assert.deepEqual(plan.toLocal,['a_steam','c_steam'])
  assert.deepEqual(plan.toSteam,['b'])
  assert.deepEqual(plan.swap,['a_steam','b','c_steam'])
  assert.equal(plan.onlineOnly,1)
  assert.equal(plan.localOnly,1)
  assert.equal(plan.skipped,1)
  assert.deepEqual(mods.selectedActiveSourcePlan.swap,['b'])
  assert.equal(await mods.switchActiveSources('local'),true)
  assert.deepEqual(mods.activeIds,['a','ludeon.rimworld','b','online','c','local'])
  assert.deepEqual(mods.savedInactiveIds,['a_steam','inactive','b'])
  assert.deepEqual(mods.savedTempIds,['b','c_steam'])
  assert.deepEqual(mods.inactiveIds,['inactive'])
  assert.deepEqual(mods.inactiveViewIds,['inactive'])
  assert.equal(await mods.switchActiveSources('local'),false)
  assert.equal(await mods.switchActiveSources('steam',[]),false)
  assert.equal(await mods.switchActiveSources('invalid'),false)
  assert.equal(mods.listHistoryTotal,1)
  assert.equal(await mods.switchActiveSources('steam'),true)
  assert.deepEqual(mods.activeIds,['a_steam','ludeon.rimworld','b_steam','online','c_steam','local'])
  assert.deepEqual(mods.inactiveViewIds,['inactive'])
  mods.setShowInactiveCopies(true)
  assert.deepEqual(mods.inactiveViewIds,['inactive','a','b','c'])
  assert.deepEqual(mods.savedActiveIds,baseline)
  assert.equal(await mods.switchActiveSources('swap', ['b_steam','b_steam','inactive','a']),true)
  assert.deepEqual(mods.activeIds,baseline)
  assert.equal(mods.isDirty,false)
  assert.equal(mods.listHistoryTotal,3)
})

test('a stale, disabled, mismatched, missing, protected or ambiguous copy cannot be chosen',async()=>{
  const rows=[pair('good'),pair('off'),pair('gone'),pair('wrong'),pair('ambiguous'),pair('missing'),pair('empty'),
    pair('rimcrow.companion'),pair('ludeon.rimworld.ideology'),pair('same')]
  rows[1].disabled=true
  rows[2].coexist_workshop_variant.isMissing=true
  rows[3].coexist_workshop_variant.package_id='another'
  rows[4].has_package_conflict=true
  rows[5].coexist_workshop_variant.disabled=true
  rows[6].path=''
  rows[9].coexist_workshop_variant.path=rows[9].path
  const ids=rows.map(m=>m.package_id)
  const mods=prepare({all_mods:rows,active_load_order:ids})
  assert.deepEqual(mods.activeSourcePlan.swap,['good'])
  assert.equal(mods.activeSourcePlan.skipped,9)
  const previous=mods.activeSourcePlan.swap
  mods.allModsMap.get('good').coexist_workshop_variant.disabled=true
  assert.equal(await mods.switchActiveSources('steam',previous),false)
  assert.equal(await mods.switchCoexistenceSource('off','steam'),false)
  assert.deepEqual(mods.activeIds,ids)
  assert.equal(mods.listHistoryTotal,0)
})

test('revealing the local library preserves online sources and the current selection until explicitly switched',async()=>{
  const mods=prepare({all_mods:[asset('a','workshop'),asset('b','workshop')],active_load_order:['a','b']})
  mods.selectMods(['a'],'a')
  mods.currentTargetId='a'
  mods.setMods({all_mods:[pair('a'),pair('b')]},{preserveListState:true})
  assert.deepEqual(mods.activeIds,['a_steam','b_steam'])
  assert.deepEqual(mods.selectedIds,['a_steam'])
  assert.equal(mods.currentTargetId,'a_steam')
  assert.equal(mods.lastSelectedMod.store,'workshop')
  assert.equal(await mods.switchActiveSources('local',mods.selectedIds),true)
  assert.deepEqual(mods.activeIds,['a','b_steam'])
  assert.equal(await mods.undoListHistory(),true)
  assert.deepEqual(mods.activeIds,['a_steam','b_steam'])
})

test('undo after saving and scanning keeps the newer baseline and inventory',async()=>{
  const mods=prepare()
  assert.equal(await mods.switchActiveSources('local'),true)
  const saved=[...mods.activeIds]
  mods.setActiveLoadBaseline(saved,42,{stamp:7})
  mods.setMods({all_mods:[pair('a'),pair('b'),pair('c'),pair('inactive'),asset('new','workshop'),
    asset('online','workshop'),asset('local','self'),asset('ludeon.rimworld','local')]},{preserveListState:true})
  assert.equal(await mods.undoListHistory(),true)
  assert.ok(mods.inactiveIds.includes('new'))
  assert.deepEqual(mods.activeIds,baseline)
  assert.deepEqual(mods.savedActiveIds,saved)
  assert.equal(mods.activeLoadModifyTime,42)
  assert.equal(mods.isDirty,true)
  assert.equal(mods.redoListHistory(),true)
  assert.equal(mods.isDirty,false)
})

test('keyboard swap on enabled rows does not toggle an inactive interlock member',async()=>{
  const mods=prepare()
  mods.selectMods(['b','inactive'])
  assert.equal(await mods.toggleSelectedCoexistenceSource(),true)
  assert.equal(mods.activeIds[2],'b_steam')
  assert.deepEqual(mods.inactiveIds,['inactive'])
  mods.selectMods(['inactive'])
  assert.equal(await mods.toggleSelectedCoexistenceSource(),true)
  assert.deepEqual(mods.inactiveIds,['inactive_steam'])
})

test('single switch and mixed command respect game lock and never touch off-list copies',async()=>{
  const mods=prepare(), app=useAppStore()
  mods.selectMods(['a_steam','b'])
  assert.equal(await mods.toggleCoexistenceSource('b'),true)
  assert.equal(await mods.switchCoexistenceSource('b_steam','steam'),false)
  app.runtimeSession={state:'launching'}
  assert.equal(await mods.switchActiveSources('swap'),false)
  assert.equal(await mods.toggleSelectedCoexistenceSource(),false)
  assert.equal(await mods.undoListHistory(),false)
  assert.equal(mods.listHistoryTotal,1)
  assert.deepEqual(mods.activeIds,['a_steam','ludeon.rimworld','b_steam','online','c_steam','local'])
  assert.deepEqual(mods.inactiveIds,['inactive'])
})

test('new local copy preserves Steam even while locked and updates the saved source without losing drafts', () => {
  for (const locked of [true, false]) {
    const mods = prepare({all_mods:[asset('online','workshop'),asset('edit','self')], active_load_order:['online']})
    mods.activeIds = ['edit','online']
    mods.selectMods(['online'],'online')
    if (locked) useAppStore().runtimeSession = {state:'running'}
    mods.setMods({all_mods:[pair('online','local'),asset('edit','self')],
      active_load_order:['online_steam'],active_load_version_token:{generation:2}}, {preserveListState:true})
    assert.deepEqual(mods.activeIds,['edit','online_steam'])
    assert.deepEqual(mods.savedActiveIds,['online_steam'])
    assert.equal(mods.activeLoadVersionToken.generation,2)
    assert.equal(mods.lastSelectedMod.store,'workshop')
    assert.equal(mods.isDirty,true)
  }
})

test('a delayed core refresh after coexistence cannot replace a deliberate local choice or accept other disk edits', () => {
  const mods = prepare({all_mods:[asset('online','workshop'),pair('local')],active_load_order:['online','local']})
  mods.setMods({all_mods:[pair('online'),pair('local')],active_load_order:['online_steam','local'],
    active_load_version_token:{generation:3}}, {preserveListState:true})
  assert.deepEqual(mods.activeIds,['online_steam','local'])
  assert.equal(mods.isDirty,false)
  mods.setMods({all_mods:[pair('online'),pair('local')],active_load_order:['local_steam','online_steam'],
    active_load_version_token:{generation:4}}, {preserveListState:true})
  assert.deepEqual(mods.activeIds,['online_steam','local'])
  assert.equal(mods.activeLoadVersionToken.generation,3)
})

test('Steam views are reused and always follow physical edits, replacements and new inventories', () => {
  const mods=prepare()
  const view=mods.takeModById('a_steam')
  assert.equal(view, mods.takeModById('a_steam'))
  const root=mods.allModsMap.get('a')
  root.coexist_workshop_variant.name='v2'
  root.last_active_time=123
  const updated=mods.takeModById('a_steam')
  assert.equal(updated.name,'v2')
  assert.equal(updated.last_active_time,123)
  assert.equal(mods.takeModById('a').name,'a')
  root.coexist_workshop_variant = asset('a','workshop',{name:'v3',path_hash:'new'})
  assert.equal(mods.takeModById('a_steam').path_hash,'new')
  assert.equal(mods.takeModById('a_steam').name,'v3')
  mods.setMods({all_mods:[pair('a')], active_load_order:['a_steam']})
  assert.equal(mods.takeModById('a_steam').name,'a')
  assert.equal(mods.includesActivePackage('a'),true)
  assert.equal(mods.includesActivePackage('a_steam'),true)
  assert.equal(mods.includesActivePackage('inactive'),false)
})

test('reselecting a Mod reuses links, while explicit refresh and a replaced brief always work', async () => {
  const mods=prepare()
  const {useBriefStore}=await import('../src/features/mod/stores/briefStore.js')
  const jobs=useBriefStore()
  const steam=mods.takeModById('a_steam')
  const local=mods.takeModById('a')
  let calls=0
  window.pywebview.api.mod_brief_links=async()=> {
    calls++
    return {status:'success',data:{links:{items:[]},links_pending:false}}
  }
  await jobs.fetchLinks(steam)
  const result=jobs.lookup(steam)
  await jobs.fetchLinks(steam)
  assert.equal(calls,1)
  assert.equal(jobs.lookup(steam),result)
  await jobs.fetchLinks(steam,true)
  assert.equal(calls,2)
  await jobs.fetchLinks(local)
  assert.equal(calls,3)
  mods.allModsMap.get('a').coexist_workshop_variant.ai_brief={state:'ready'}
  await jobs.fetchLinks(steam)
  assert.equal(calls,4)
})
