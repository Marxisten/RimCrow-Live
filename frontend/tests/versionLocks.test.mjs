import { test } from 'node:test'
import assert from 'node:assert/strict'
import { lockRows, lockTargets, narrowRows, previewChoices } from '../src/features/mod/lib/versionLocks.js'
import { planSources } from '../src/features/mod/lib/sourcePlan.js'

const asset = (id,store,extra={})=>({package_id:id,store,path:store+'/'+id,name:id,...extra})
const pair = (id,extra)=>asset(id,'local',{coexist_workshop_variant:asset(id,'workshop',{version:'2'}),version:'1',...extra})
const inventory = new Map([
  ['a',pair('a',{title_zh:'汉化甲'})],
  ['b',pair('b',{version_lock:{digest:'old',stable:'ok',previous:'prev',update:true}})],
  ['c',asset('c','workshop')],['d',asset('d','local')],
  ['e',asset('e','self')],['ludeon.rimworld',asset('ludeon.rimworld','local',{source:'core'})],
  ['dup',pair('dup',{has_package_conflict:true})],
])
const ids=['a_steam','ludeon.rimworld','b','c','d','e','dup','missing']
const rows=lockRows(ids,inventory,true)
test('version list keeps actual order and source and supports one-sided packages',()=>{
  assert.deepEqual(rows.map(x=>[x.id,x.position,x.online]),[['a',1,true],['b',3,false],['c',4,true],['d',5,false]])
  assert.equal(rows[0].name,'汉化甲')
  assert.deepEqual(lockTargets(rows,'lock'),['a','c','d'])
  assert.deepEqual(lockTargets(rows,'update'),['b'])
  assert.deepEqual(lockTargets(rows,'rollback'),['b'])
  assert.deepEqual(lockTargets(rows,'restore'),['b'])
  assert.deepEqual(lockTargets(rows,'steam'),['b'])
  assert.deepEqual(lockTargets(rows,'check'),['b'])
  assert.deepEqual(narrowRows(rows,'update','').map(x=>x.id),['b'])
  assert.deepEqual(narrowRows(rows,'all','汉化').map(x=>x.id),['a'])
  assert.deepEqual(narrowRows(rows,'all','a').map(x=>x.id),['a'])
})
test('normal source switch excludes the lock and preview never selects blocked items',()=>{
  assert.deepEqual(planSources(ids,inventory).swap,['a_steam'])
  assert.deepEqual(previewChoices([{id:'dup',eligible:true,overlap:[{id:'b',files:['a.dll']}]}]),[])
  assert.deepEqual(previewChoices([{id:'a',eligible:true},{id:'b',eligible:false},{id:'c',eligible:true,missing:['k']}]),['a'])
})
test('missing local copy remains repairable and cannot be updated as a workshop-only item',()=>{
  const broken=lockRows(['a'],new Map([['a',asset('a','workshop',{version_lock:{digest:'bad',missing:true}})]]),false)
  assert.deepEqual(lockTargets(broken,'lock'),[])
  assert.deepEqual(lockTargets(broken,'repair'),['a'])
  assert.deepEqual(lockTargets(broken,'update'),[])
  assert.deepEqual(narrowRows(broken,'update','').map(x=>x.id),['a'])
})
