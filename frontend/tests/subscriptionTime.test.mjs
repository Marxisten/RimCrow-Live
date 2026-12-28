import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { effectScope, nextTick, reactive } from 'vue'
import { useModStore } from '../src/features/mod/stores/modStore.js'
import { useModListQuery } from '../src/features/mod/list/useModListQuery.js'
import { subscriptionTime, compareTimes } from '../src/features/mod/lib/subscriptionTime.js'
import { getMatrixItemState } from '../src/features/workspace/lib/matrixItemState.js'

const item = (id, sub, modified, extra={}) => ({
  name:id, package_id:id, path:'Mods/'+id, path_hash:id, store:'workshop',
  last_active_time:modified, last_moved_time:modified, time_subscribed:sub,
  file_create_time:modified, file_modify_time:modified, ...extra,
})
const inventory = () => [
  item('updated',1000,9000), item('unknown',0,12000,{store:'self'}),
  item('new',3000,4000), item('same',3000,5000), item('none',null,8500),
  item('copy',2000,9500,{store:'self',coexist_workshop_variant:item('copy',2000,9700,{path_hash:'pair'})}),
]

test('recopying a workshop item marks a file change, only a new subscription is new in the matrix',()=>{
  const before=1700000000000, reference=before+1000, after=reference+1000
  const state=mod=>getMatrixItemState(mod,reference,{},0)
  const mod=item('copied',before,after,{store:'local',workshop_id:'128'})
  assert.equal(state(mod).isNew,false)
  assert.equal(state(mod).isChange,true)
  assert.equal(state({...mod,time_subscribed:0}).isNew,false)
  assert.equal(state({...mod,time_subscribed:after,file_create_time:before}).isNew,true)
  assert.equal(state(item('local',undefined,after,{store:'local'})).isNew,true)
})
function setup(t,active=[],saved=[]) {
  const memory = new Map()
  globalThis.localStorage = {getItem:key=>memory.get(key),setItem:(key,value)=>memory.set(key,value)}
  t.after(()=>{delete globalThis.localStorage})
  globalThis.document = {documentElement:{dataset:{},style:{setProperty(){}},classList:{toggle(){}}}}
  globalThis.window = {pywebview:{api:{}},setTimeout,clearTimeout,addEventListener(){},removeEventListener(){}}
  setActivePinia(createPinia())
  const mods=useModStore()
  mods.setMods({all_mods:inventory(),active_load_order:active,inactive_load_order:saved})
  const query = (listId, ids) => {
    const scope=effectScope()
    t.after(()=>scope.stop())
    return scope.run(()=>useModListQuery({
      props:reactive({listId,modelValue:ids}),appStore:{settings:{ui:{}},scalePx:x=>x},
      modStore:mods, searchStore:{}, toast:{},
      normalizeTokenId:x=>x, normalizeCanonicalId:x=>x.replace(/_steam$/,''),
    }))
  }
  return { mods, query }
}

test('subscription view separates updates from subscriptions, preserves batches, tokens and load order', t=>{
  const original=['updated','unknown','new','same','none','copy_steam']
  const {mods,query}=setup(t,original)
  const q=query('active',mods.activeIds)
  assert.ok(q.SORT_MENU_GROUPS.value.find(g=>g.key==='time').items.includes('time_subscribed'))
  q.sortMode.value='time_subscribed'
  assert.equal(q.subscriptionView.value,true)
  assert.equal(q.isSortAsc.value,false)
  assert.deepEqual(q.displayList.value,['new','same','copy_steam','updated','unknown','none'])
  assert.equal(q.allowSort.value,false)
  q.isSortAsc.value=true
  assert.deepEqual(q.displayList.value,['updated','copy_steam','new','same','unknown','none'])
  q.sortMode.value='file_modify_time'
  assert.deepEqual(q.displayList.value,['new','same','none','updated','copy_steam','unknown'])
  q.sortMode.value='last_active_time'
  assert.equal(q.activationView.value,true)
  assert.equal(q.subscriptionView.value,false)
  q.sortMode.value='default'
  assert.deepEqual(q.displayList.value,original)
  assert.deepEqual(mods.activeIds,original)
  assert.equal(mods.isDirty,false)
})

test('new inactive entries use subscriptions, saved order survives and the view preference is restored', async t=>{
  const {mods,query}=setup(t,[],['same','updated'])
  const manual=['new','copy','unknown','none','same','updated']
  assert.deepEqual(mods.inactiveIds,manual)
  const q=query('inactive',mods.inactiveIds)
  q.sortMode.value='time_subscribed'
  await nextTick()
  assert.equal(q.isSortAsc.value,false)
  const restored=query('inactive',mods.inactiveIds)
  assert.equal(restored.sortMode.value,'time_subscribed')
  assert.deepEqual(restored.displayList.value,['new','same','copy','updated','unknown','none'])
  restored.isSortAsc.value=true
  await nextTick()
  assert.deepEqual(query('inactive',mods.inactiveIds).displayList.value,['updated','copy','new','same','unknown','none'])
  assert.deepEqual(mods.inactiveIds,manual)
})

test('missing and invalid dates never inherit file times, matrix fallback uses Steam metadata only',()=>{
  for (const date of [undefined,null,'invalid',NaN,-1,Infinity,9e15]) {
    assert.equal(subscriptionTime(item('x',date,500)),0)
  }
  assert.equal(subscriptionTime({steam_status:{time_subscribed:'100'}}),100)
  assert.equal(subscriptionTime({time_subscribed:0,steam_status:{time_subscribed:100}}),0)
  for(const ascending of [false,true]) {
    assert.ok(compareTimes(0,100,ascending)>0)
    assert.equal(compareTimes(0,0,ascending),0)
    assert.equal(compareTimes(10,10,ascending),0)
  }
})
