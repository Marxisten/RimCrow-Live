import assert from 'node:assert/strict'
import test from 'node:test'
import {createPinia,setActivePinia} from 'pinia'
import {useAppStore} from '../src/app/stores/appStore.js'
import {useModStore} from '../src/features/mod/stores/modStore.js'
import {useProfileStore} from '../src/features/profiles/profileStore.js'
import {useMissingInstallStore} from '../src/features/supplement/missingInstallStore.js'
import {useWorkspaceStore} from '../src/features/workspace/workspaceStore.js'
import {useOrderStore} from '../src/features/load-order/orderStore.js'

const core='ludeon.rimworld'
const source='https://steamcommunity.com/sharedfiles/filedetails/?id=123456789'
function asset(package_id, deps=[], url=source) {
  return {package_id,name:package_id,path:'mods/'+package_id,path_hash:package_id,store:'local',
    source:package_id===core?'core':'local',supported_versions:['1.7'],
    rules:{dependencies:deps.map(target_id=>({target_id}))},
    dependencies_mods:deps.map(package_id=>({package_id,workshop_url:url,display_name:'Lib'}))}
}
function setup(assets, active) {
  setActivePinia(createPinia())
  globalThis.document={documentElement:{style:{setProperty(){}},dataset:{},classList:{toggle(){}}}}
  const saves=[]
  const ok={status:'success',data:{}}
  globalThis.window={pywebview:{api:{
    load_order_save_with_token:async ids=>{saves.push([...ids]);return ok},
    load_order_inactive_save:async()=>ok,backups_get_all:async()=>ok,mod_time_update:async()=>ok,
  }},setTimeout,clearTimeout,addEventListener(){},removeEventListener(){}}
  const app=useAppStore()
  app.isLoading=false
  app.settings.enable_action_prechecks=true
  const profiles=useProfileStore()
  profiles.activeContext={profile_id:'default',game_version:'1.7'}
  const mods=useModStore()
  mods.fetchAndCacheGhostMods=async()=>{}
  useWorkspaceStore().getInstallSourcesByPackageIdsMap=async()=>({})
  mods.setMods({all_mods:[asset(core),...assets],active_load_order:[core,...active]})
  return {mods,app,profiles,saves}
}

test('saving with a removed framework: selection never revives the conflict at save or launch',async()=>{
  const eb='v1024.ebframework',opt='taranchuk.performanceoptimizer',owner='akarthus.thecosmicodyssey.bionic'
  const frame={...asset(eb),incompatible_mods:[{package_id:opt}]}
  const {mods,saves}=setup([frame,asset(opt),asset(owner,[eb]),asset('rimcrow.companion'),asset('brrainz.harmony')],[eb,opt,owner])
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const {useSupplementStore}=await import('../src/features/supplement/supplementStore.js')
  const check=useSavePrecheckStore(),installed=useSupplementStore()
  await mods.changeModsActive([eb],false)
  const saving=useOrderStore().saveLoadOrder()
  await new Promise(r=>setTimeout(r,20))
  const row=check.required.find(row=>row.packageId===eb)
  assert.deepEqual(installed.guardFor(row),{removed:true,conflicts:[opt]})
  for(const action of [installed.selectAll,installed.selectRequiredOnly]){
    action()
    assert.ok(!installed.collectSelectionPayload().addIds.includes(eb))
  }
  check.skip()
  assert.ok(await saving)
  assert.deepEqual(saves,[[core,opt,owner]])
  mods.keptInactiveIds=[eb]
  const launching=check.ensure({actionLabel:'运行'})
  await new Promise(r=>setTimeout(r,20))
  assert.equal(installed.isRootChecked(row.id),false)
  installed.toggleRoot(row.id,true)
  assert.ok(installed.collectSelectionPayload().addIds.includes(eb))
  check.cancel()
  assert.equal(await launching,false)
})
test('persisted removal guards disabled dependency even when conflicting partner no longer enabled',async()=>{
  const {mods}=setup([asset('frame'),asset('owner',['frame'])],['owner'])
  mods.keptInactiveIds=['frame']
  const {useSupplementStore}=await import('../src/features/supplement/supplementStore.js')
  const s=useSupplementStore()
  s.prepareForSave(true)
  assert.deepEqual(s.collectSelectionPayload().addIds,[])
})
test('missing source choice cannot silently switch a removed package to the other source',async()=>{
  const lib={...asset('lib'),is_coexistence:true,coexist_workshop_variant:{...asset('lib'),store:'workshop',path_hash:'ws'}}
  const {mods}=setup([lib,asset('owner',['lib'])],['owner'])
  mods.keptInactiveIds=['lib']
  const {useSupplementStore}=await import('../src/features/supplement/supplementStore.js')
  const s=useSupplementStore()
  s.prepareForSave(true)
  s.selectAll()
  assert.deepEqual(s.collectSelectionPayload().addIds,[])
})
test('missing dependency uses verified native Steam link only for a matching rule',async()=>{
  setup([asset('owner',['lib.med'])],['owner'])
  const summary=await useMissingInstallStore().getSummaryForActiveList()
  assert.equal(summary.dangerTotal,1)
  assert.equal(summary.unknownTotal,0)
})
test('unrelated URL with an id query is not an install source',async()=>{
  setup([asset('owner',['lib.med'],'https://example.org/file?id=123456789')],['owner'])
  assert.equal((await useMissingInstallStore().getSummaryForActiveList()).unknownTotal,1)
})

test('save pauses on a shared dependency, only applies it once and rechecks its missing child',async()=>{
  const {mods,saves}=setup([asset('a',['lib']),asset('b',['lib']),asset('lib',['child'])],['a','b'])
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const check=useSavePrecheckStore()
  const added=[]
  mods.smartInsertMods=async ids=>{added.push([...ids]);mods.activeIds=[core,...ids,'a','b'];return true}
  const saving=useOrderStore().saveLoadOrder()
  await new Promise(r=>setTimeout(r,10))
  assert.equal(check.isVisible,true)
  assert.deepEqual(check.groups.map(g=>g.pid),['a','b'])
  await check.confirm()
  assert.deepEqual(added,[['lib']])
  assert.deepEqual(saves,[])
  assert.equal(check.isVisible,true)
  assert.deepEqual(check.groups.map(g=>g.pid),['lib'])
  assert.equal(check.groups[0].rows[0].packageId,'child')
  check.cancel()
  assert.equal(await saving,false)
})


test('an active workshop copy keeps its token and only that copy can be disabled',async()=>{
  const owner=asset('addon')
  owner.coexist_workshop_variant={...asset('addon',['lib']),active_package_token:'addon_steam',store:'workshop',path_hash:'workshop',path:'steam/addon'}
  owner.is_coexistence=true
  const {mods,app}=setup([owner,asset('lib')],['addon_steam'])
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const {useConfirmStore}=await import('../src/shared/components/modal/confirmStore.js')
  const check=useSavePrecheckStore()
  const pending=check.ensure()
  await new Promise(r=>setTimeout(r,10))
  const group=check.groups[0]
  assert.equal(group?.token,'addon_steam')
  app.unsubscribeWorkshopIds=()=>assert.fail('never unsubscribe')
  const stop=[]
  mods.changeModsActive=async(ids,activate)=>{stop.push([ids,activate]);return true}
  useConfirmStore().confirmAction=async()=>{mods.activeIds=[core,'addon'];return true}
  await check.disable(group)
  assert.deepEqual(stop,[])
  check.cancel()
  assert.equal(await pending,false)
})

test('one request for each shared workshop source, stays missing until scanned, retry on failure',async()=>{
  const {app,mods}=setup([asset('a',['lib']),asset('b',['lib'])],['a','b'])
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const {useTaskStore}=await import('../src/app/stores/taskStore.js')
  const check=useSavePrecheckStore()
  const pending=check.ensure()
  await new Promise(r=>setTimeout(r,10))
  const row=check.groups[0].rows[0]
  assert.equal(check.groups.length,2)
  assert.equal(check.required.length,1)
  const calls=[]
  app.subscribeInstallSources=async sources=>{calls.push(sources.map(s=>s.workshopId));return {success:true,taskId:'task1'}}
  useTaskStore().waitForTaskCompletion=async()=>{throw new Error('offline')}
  await Promise.all([check.install(row),check.install(check.groups[1].rows[0])])
  assert.deepEqual(calls,[['123456789']])
  assert.equal(check.progress[row.id],'retry')
  assert.deepEqual(mods.activeIds,[core,'a','b'])
  check.cancel()
  assert.equal(await pending,false)
})

test('after an explicit enable, save continues only on confirmation and writes the updated order',async()=>{
  const {mods,saves}=setup([asset('a',['lib']),asset('lib')],['a'])
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const check=useSavePrecheckStore()
  mods.smartInsertMods=async ids=>{mods.activeIds=[core,...ids,'a'];return true}
  const pending=useOrderStore().saveLoadOrder()
  await new Promise(r=>setTimeout(r,10))
  await check.enable(check.groups[0].rows[0])
  assert.deepEqual(saves,[])
  assert.equal(check.required.length,0)
  await check.confirm()
  assert.equal(await pending,true)
  assert.deepEqual(saves,[[core,'lib','a']])
})

test('switching profiles while preview is open cancels the old save',async()=>{
  const {profiles,saves}=setup([asset('a',['lib']),asset('lib')],['a'])
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const check=useSavePrecheckStore()
  const saving=useOrderStore().saveLoadOrder()
  await new Promise(r=>setTimeout(r,10))
  assert.equal(check.isVisible,true)
  profiles.activeContext={profile_id:'other',game_version:'1.7'}
  await check.confirm()
  assert.equal(await saving,false)
  assert.deepEqual(saves,[])
})
