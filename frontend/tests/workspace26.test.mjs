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

import { buildImpact } from '../src/features/mod/lib/dependencyImpact.js'
import { compareOrders } from '../src/features/load-order/orderDiff.js'

test('an active alternative prevents a warning, optional edges do not count and chains propagate',()=>{
  const get = new Map([asset('engine'),asset('alt'),asset('a',['engine']),asset('b',['a']),asset('c',['engine']),asset('d')].map(x=>[x.package_id,x]))
  get.get('c').rules.dependencies[0].alternatives=['alt']
  get.get('d').rules.load_after=[{target_id:'engine'}]
  const impact=buildImpact(['engine_steam','a','b','c','d','alt'],['engine'],id=>get.get(id.replace('_steam','')))
  assert.deepEqual(impact.map(x=>x.token),['a'])
  assert.deepEqual(buildImpact([...get.keys()],['engine','a'],id=>get.get(id)).map(x=>x.token),['b'])
  assert.deepEqual(buildImpact([...get.keys()],['engine','alt'],id=>get.get(id)).map(x=>x.token),['a','c'])
})
test('diff separates source switches from insertion shifts and real moves',()=>{
 const changes=compareOrders(['a','b','c_steam','e'],['x','a','b','c'])
 assert.deepEqual(changes.map(x=>x.kind).sort(),['add','remove','source'])
 assert.ok(compareOrders(['a','b'],['b','a']).some(x=>x.kind==='move'))
})
test('group requests over shared dependencies exclude disabled and trashed items', async()=>{
 const {mods,app}=setup([asset('a',['x','y','z','w']),asset('b',['x'])],['a','b'])
 const m=mods.takeModById('a')
 m.dependencies_mods.forEach((dep,i)=>{dep.workshop_url=source+i})
 mods.takeModById('b').dependencies_mods[0].workshop_url=source+'0'
 mods.trashedPackageIds=['z']
 mods.disabledMods=[{package_id:'w',disabled:true}]
 const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
 const check=useSavePrecheckStore()
 const pending=check.ensure()
 await new Promise(r=>setTimeout(r,20))
 const calls=[]
 app.subscribeInstallSources=async list=>{calls.push(list);return {success:true}}
 check.selectMissing(true)
 await check.installSelected()
 assert.equal(calls.length,1)
 assert.equal(calls[0].length,2)
 assert.equal(check.required.length,4)
 check.cancel()
 assert.equal(await pending,false)
})
test('deactivation can be cancelled and confirmed with cascading undo in a single transaction',async()=>{
 const {mods}=setup([asset('a',['lib']),asset('lib'),asset('b',['a'])],['lib','a','b'])
 const {useImpactStore}=await import('../src/features/mod/stores/impactStore.js')
 const impact=useImpactStore()
 const result=mods.changeModsActive(['lib'],false,{reviewImpact:true})
 assert.equal(impact.rows[0].token,'a')
 impact.finish(false)
 assert.equal(await result,false)
 const result2=mods.changeModsActive(['lib'],false,{reviewImpact:true})
 impact.selectAll()
 impact.finish(true)
 assert.equal(await result2,true)
 assert.deepEqual([...mods.activeIds],[core])
 await mods.undoListHistory()
 assert.deepEqual([...mods.activeIds],[core,'lib','a','b'])
})

test('draft survives restart and restoration never writes the game or the platform list', async()=>{
 const {useOrderWorkspaceStore}=await import('../src/features/load-order/orderWorkspaceStore.js')
 let draft=null, rev=''
 const bridge=()=>{
   Object.assign(window.pywebview.api,{
     load_order_workspace:async key=>({status:'success',data:{profile:key,revision:rev,draft,platform:[core,'a'],game:[core]}}),
     load_order_draft:async (profile,payload,expected)=>{
       assert.equal(expected,rev)
       draft=payload
       rev=payload?'new':''
       return {status:'success',data:{revision:rev,draft}}
     },
   })
 }
 const a=setup([asset('a'),asset('b')],['a'])
 bridge()
 const w=useOrderWorkspaceStore()
 await w.refresh()
 assert.equal(w.synced,false)
 a.mods.activeIds=[core,'b','a']
 assert.ok(await w.flush())
 assert.deepEqual(draft.ids,[core,'b','a'])
 const b=setup([asset('a'),asset('b')],['a'])
 bridge()
 const next=useOrderWorkspaceStore()
 await next.refresh()
 assert.ok(next.pending)
 assert.deepEqual(b.mods.activeIds,[core,'a'])
 assert.ok(await next.restore())
 assert.deepEqual(b.mods.activeIds,[core,'b','a'])
 assert.equal(b.saves.length,0)
 b.mods.setActiveLoadBaseline(b.mods.activeIds)
 await next.flush()
 assert.equal(draft,null)
})

test('batch disable, repeated disables and drag never interrupt the list and undo one change at a time',async()=>{
  const {mods}=setup([asset('a',['base','base2']),asset('b',['base']),asset('base'),asset('base2'),asset('more',['base3']),asset('base3')],['base','base2','base3','a','b','more'])
  const {useImpactStore}=await import('../src/features/mod/stores/impactStore.js')
  const impact=useImpactStore()
  const batch=mods.changeModsActive(['base','base2'],false)
  assert.equal(impact.visible,false)
  assert.equal(await batch,true)
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const check=useSavePrecheckStore()
  assert.equal(check.affectedCount,2)
  assert.equal(check.isVisible,false)
  assert.ok(await mods.moveListItems({ids:['base3'],targetListId:'temp',targetIds:['base3'],type:'move-between-lists'}))
  assert.equal(impact.visible,false)
  assert.equal(check.affectedCount,3)
  assert.ok(await mods.changeModsActive(['a'],false))
  assert.equal(check.affectedCount,2)
  await mods.undoListHistory()
  await mods.undoListHistory()
  await mods.undoListHistory()
  assert.deepEqual([...mods.activeIds],[core,'base','base2','base3','a','b','more'])
  assert.equal(check.affectedCount,0)
  assert.equal(impact.visible,false)
})
test('review is optional and can process affected owners together without saving',async()=>{
  const {mods,app,saves}=setup([asset('a',['base']),asset('b',['base']),asset('base')],['base','a','b'])
  app.settings.enable_action_prechecks=false
  await mods.changeModsActive(['base'],false)
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const check=useSavePrecheckStore()
  const opened=check.ensure({manual:true})
  await new Promise(r=>setTimeout(r,10))
  assert.equal(check.manual,true)
  assert.equal(check.groups.length,2)
  check.selectOwners(true)
  await check.disableSelected()
  assert.deepEqual([...mods.activeIds],[core])
  assert.equal(check.affectedCount,0)
  check.cancel()
  await opened
  assert.equal(saves.length,0)
  await mods.undoListHistory()
  assert.deepEqual([...mods.activeIds],[core,'a','b'])
})

test('767 active entries: 50 simultaneous removals and 20 consecutive single edits remain non-blocking',async()=>{
  const libraries=Array.from({length:100},(_,i)=>asset('lib.'+i))
  const users=Array.from({length:666},(_,i)=>asset('mod.'+i,['lib.'+(i%100)]))
  const all=[...libraries,...users]
  const ids=all.map(m=>m.package_id)
  const {mods,saves}=setup(all,ids)
  const {useImpactStore}=await import('../src/features/mod/stores/impactStore.js')
  const {useSavePrecheckStore}=await import('../src/features/supplement/savePrecheckStore.js')
  const impact=useImpactStore(), check=useSavePrecheckStore()
  assert.equal(mods.activeIds.length,767)
  assert.equal(check.affectedCount,0)
  assert.equal(await mods.changeModsActive(ids.slice(0,50),false),true)
  assert.equal(check.affectedCount,350)
  await mods.undoListHistory()
  assert.deepEqual([...mods.activeIds],[core,...ids])
  await mods.changeModsActive(ids.slice(0,50),false)
  for (let i=50;i<70;i++) {
    assert.equal(await mods.changeModsActive([ids[i]],false),true)
    assert.equal(impact.visible,false)
    assert.equal(check.isVisible,false)
    assert.equal(check.affectedCount,users.filter((_,j)=>j%100<=i).length)
  }
  assert.equal(check.affectedCount,486)
  assert.equal(mods.activeIds.length,697)
  await mods.undoListHistory()
  assert.equal(check.affectedCount,480)
  assert.deepEqual([...mods.activeIds],[core,...ids.slice(69)])
  assert.equal(saves.length,0)
})
