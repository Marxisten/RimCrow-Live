import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createPinia, setActivePinia} from 'pinia'
import {effectScope, reactive} from 'vue'
import {useModStore} from '../src/features/mod/stores/modStore.js'
import {useModListQuery} from '../src/features/mod/list/useModListQuery.js'
import {useOrderStore} from '../src/features/load-order/orderStore.js'
import {useSavePrecheckStore} from '../src/features/supplement/savePrecheckStore.js'

const ok = (data={}) => ({status:'success',data})
const asset = (id, time, moved=time, extra={}) => ({
  name:id, package_id:id, path:'Mods/'+id, path_hash:id, store:'workshop',
  last_active_time:time, last_moved_time:moved, ...extra,
})
function inventory(){
  return {
    active_load_modify_time: 9999,
    active_load_order:['old','new','new2','unknown','legacy','pair_steam'],
    all_mods:[
      asset('old',100,720), asset('new',300), asset('new2',300),
      asset('unknown',0), asset('legacy',9999,0),
      asset('pair',200,250,{store:'self',coexist_workshop_variant:asset('pair',0,0,{path_hash:'workshop-pair'})}),
      asset('other',0), asset('third',0),
    ],
  }
}
function setup() {
  const api = {
    smart_insert_mod_in_actives: async (ids, existing) => ok([...existing,...ids]),
    load_order_save_with_token: async ids => ok({active_ids:ids,modify_time:14000}),
    load_order_inactive_save: async () => ok(), backups_get_all: async () => ok(),
    mod_time_update: async () => ok(),
  }
  globalThis.document = {documentElement:{dataset:{},style:{setProperty(){}},classList:{toggle(){}}}}
  globalThis.window = {pywebview:{api},setTimeout,clearTimeout,addEventListener(){},removeEventListener(){}}
  setActivePinia(createPinia())
  const mods=useModStore()
  mods.setMods(inventory())
  return {mods,api}
}
function setupQuery(t,mods, listId='active') {
  const props=reactive({listId,modelValue:[...mods.activeIds]})
  const scope=effectScope()
  t.after(()=>scope.stop())
  const query=scope.run(()=>useModListQuery({
    props, appStore:{settings:{ui:{}},scalePx:value=>value},modStore:mods,searchStore:{},toast:{},
    normalizeTokenId:x=>x,normalizeCanonicalId:x=>x.replace(/_steam$/,''),
  }))
  return {query, props}
}

test('recently enabled opens newest first, tied batches stay in load order, unknown dates stay last',t=>{
  const {mods}=setup()
  const {query,props}=setupQuery(t,mods)
  const order=[...props.modelValue]
  query.sortMode.value='last_active_time'
  assert.equal(query.isSortAsc.value,false)
  assert.deepEqual(query.displayList.value,['new','new2','pair_steam','old','unknown','legacy'])
  query.isSortAsc.value=true
  assert.deepEqual(query.displayList.value,['old','pair_steam','new','new2','unknown','legacy'])
  query.isSortAsc.value=false
  query.sortMode.value='default'
  assert.deepEqual(query.displayList.value,order)
  assert.equal(query.allowSort.value,true)
  assert.deepEqual(props.modelValue,order)
  assert.deepEqual(mods.activeIds,order)
  assert.equal(mods.isDirty,false)
  const temp=setupQuery(t,mods,'temp').query
  temp.sortMode.value='last_active_time'
  assert.equal(temp.isSortAsc.value,true)
})

test('initial scan and list mtime are not activations, rescans preserve unsaved true activation times', async()=>{
  const {mods}=setup()
  assert.equal(mods.takeModById('unknown').last_active_time,0)
  assert.equal(mods.takeModById('legacy').last_active_time,0)
  await mods.changeModsActive(['other'],true)
  const when=mods.takeModById('other').last_active_time
  assert.ok(when>10000)
  mods.setMods(inventory(),{preserveListState:true})
  assert.equal(mods.takeModById('other').last_active_time,when)
  assert.equal(mods.takeModById('old').last_active_time,100)
})

test('disable, reorder and selecting an already enabled item never renew its activation', async()=>{
  const {mods}=setup()
  await mods.changeModsActive(['old'],false)
  assert.equal(mods.takeModById('old').last_active_time,100)
  await mods.undoListHistory()
  await mods.changeModsActive(['old','other'],true)
  assert.equal(mods.takeModById('old').last_active_time,100)
  assert.ok(mods.takeModById('other').last_active_time>300)
  await mods.moveListItems({ids:['old'],targetListId:'active',targetIds:[...mods.activeIds.slice(1),'old']})
  assert.equal(mods.takeModById('old').last_active_time,100)
})

test('a re-enable records one activation per batch and restores times exactly on undo and redo',async()=>{
  const {mods}=setup()
  await mods.changeModsActive('old',false)
  await mods.changeModsActive(['old','other','third'],true)
  const stamp=mods.takeModById('old').last_active_time
  assert.ok(stamp>9999)
  assert.equal(mods.takeModById('third').last_active_time,stamp)
  assert.equal(mods.takeModById('other').last_active_time,stamp)
  await mods.undoListHistory()
  assert.equal(mods.takeModById('old').last_active_time,100)
  assert.equal(mods.takeModById('third').last_active_time,0)
  mods.redoListHistory()
  assert.equal(mods.takeModById('old').last_active_time,stamp)
})

test('package time follows the active instance when switching between Steam and local copies',async()=>{
  const {mods}=setup()
  assert.equal(mods.takeModById('pair_steam').last_active_time,200)
  await mods.switchCoexistenceSource(['pair_steam'],'local')
  assert.equal(mods.takeModById('pair').last_active_time,200)
  await mods.changeModsActive('pair',false)
  await mods.changeModsActive('pair_steam',true)
  const stamp=mods.takeModById('pair_steam').last_active_time
  assert.ok(stamp>9999)
  assert.equal(mods.takeModById('pair').last_active_time,stamp)
})

test('restoring an order records only newly added packages, including untracked edits, not a disk refresh',async()=>{
  const {mods}=setup()
  await mods.runListHistoryTransaction({type:'apply-backup'},()=>mods.setListIds('active',['other','new','old']))
  const added=mods.takeModById('other').last_active_time
  assert.ok(added>9999)
  assert.equal(mods.takeModById('new').last_active_time,300)
  await mods.undoListHistory()
  assert.equal(mods.takeModById('other').last_active_time,0)
  mods.redoListHistory()
  assert.equal(mods.takeModById('other').last_active_time,added)
  const before=mods.captureListHistorySnapshot()
  mods.setMods(inventory())
  mods.recordListHistory({type:'refresh-data',before})
  assert.equal(mods.takeModById('new2').last_active_time,300)
})

test('saving waits for time persistence and returns the same recent order after reload',async()=>{
  const {mods,api}=setup()
  const orders=useOrderStore()
  useSavePrecheckStore().ensure=async()=>true
  await mods.changeModsActive('other',true)
  const when=mods.takeModById('other').last_active_time
  let persisted
  api.mod_time_update=async rows=>{
    await new Promise(resolve=>setTimeout(resolve,12))
    persisted=rows
    return ok()
  }
  assert.equal(await orders.saveLoadOrder(),true)
  assert.ok(persisted,'save must await the metadata write')
  const data=inventory()
  for(const mod of data.all_mods) Object.assign(mod,persisted.find(r=>r.path_hash===mod.path_hash))
  data.active_load_order=[...mods.activeIds]
  mods.setMods(data)
  assert.equal(mods.takeModById('other').last_active_time,when)
})
