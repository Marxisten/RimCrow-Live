import assert from 'node:assert/strict'
import test from 'node:test'
import { createPinia, setActivePinia } from 'pinia'
import { useAppStore } from '../src/app/stores/appStore.js'
import { useModStore } from '../src/features/mod/stores/modStore.js'
import { useOrderStore } from '../src/features/load-order/orderStore.js'
import { useSavePrecheckStore } from '../src/features/supplement/savePrecheckStore.js'
const ok = (data = {}) => ({ status: 'success', data })
const inventory = {
  all_mods: ['core', 'addon', 'extra'].map(package_id => ({package_id, name:package_id, path_hash:package_id, path:'Mods/' + package_id})),
  active_load_order: ['core'],
  active_load_version_token: {mtime: 10},
}
function setup() {
  setActivePinia(createPinia())
  const calls = []
  const api = {
    load_order_save_with_token: async (ids, dirty, token) => {
      calls.push(['save', [...ids], dirty, {...token}])
      return ok({ active_ids: [...ids], modify_time: 20, version_token: {mtime: 20} })
    },
    game_launch: async profile => { calls.push(['launch',profile]); return ok() },
    load_order_inactive_save: async () => ok(),
    backups_get_all: async () => ok(),
    mod_time_update: async () => ok(),
    get_mod_list_core: async () => ok(inventory),
    get_mod_list_enrichment: async () => ok(),
  }
  globalThis.document = {documentElement: {style: {setProperty() {}}, dataset: {}, classList: {toggle() {}}}}
  globalThis.window = {pywebview:{api}, setTimeout, clearTimeout, addEventListener() {}, removeEventListener() {}}
  const app = useAppStore()
  const mods = useModStore()
  const orders = useOrderStore()
  mods.setMods(inventory)
  mods.activeIds = ['core', 'addon']
  useSavePrecheckStore().ensure = async () => {calls.push(['precheck']); return true}
  return {app, mods, orders, api, calls}
}

test('save checks the draft and sends its order and original disk token', async () => {
  const {orders, mods, calls} = setup()
  assert.equal(await orders.saveLoadOrder(), true)
  assert.deepEqual(calls, [['precheck'], ['save',['core','addon'],true,{mtime:10}]])
  assert.equal(mods.isDirty, false)
  assert.deepEqual(mods.activeLoadVersionToken, {mtime:20})
})

test('launch current profile saves before starting and aborts when cancelled', async () => {
  const {app, mods, calls} = setup()
  await app.launchGame()
  assert.deepEqual(calls.map(call => call[0]), ['precheck','save','launch'])
  mods.activeIds = ['addon','core']
  useSavePrecheckStore().ensure = async () => false
  await app.launchGame()
  assert.equal(mods.isDirty, true)
  assert.deepEqual(calls.map(call => call[0]), ['precheck','save','launch'])
})

test('running and launching still block saving and launching', async () => {
  const {app, orders, calls} = setup()
  for (const state of ['launching', 'running']) {
    app.runtimeSession = {state}
    assert.equal(await orders.saveLoadOrder(), false)
    await app.launchGame()
  }
  assert.deepEqual(calls, [])
})

test('scan updates inventory without losing unsaved order, including edits during refresh', async () => {
  const {mods, api} = setup()
  const scan = () => mods.scanComplete({status:'success'}, {
    forceCoreRefresh:true, silentSuccess:true, refreshRules:false, refreshBackups:false, refreshWorkspaceLibraries:false,
  })
  const data = {...inventory, active_load_version_token:{mtime:30}}
  api.get_mod_list_core = async () => ok(data)
  await scan()
  assert.deepEqual(mods.activeIds, ['core','addon'])
  assert.deepEqual(mods.activeLoadVersionToken, {mtime:10})
  assert.equal(mods.isDirty,true)
  mods.activeIds = ['core']
  api.get_mod_list_core = async () => { mods.activeIds = ['core','extra']; return ok(data) }
  await scan()
  assert.deepEqual(mods.activeIds, ['core','extra'])
  assert.deepEqual(mods.activeLoadVersionToken, {mtime:10})
  mods.activeIds = ['core']
  api.get_mod_list_core = async () => ok({...data, active_load_order:['extra']})
  await scan()
  assert.deepEqual(mods.activeIds,['extra'])
  assert.deepEqual(mods.activeLoadVersionToken,{mtime:30})
})
