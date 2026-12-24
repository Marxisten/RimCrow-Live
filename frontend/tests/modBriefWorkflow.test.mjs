import assert from 'node:assert/strict'
import test from 'node:test'
import { planBriefStages, briefRunStats } from '../src/features/mod/lib/briefWorkflow.js'

const mod = (key, extra={}) => ({path_hash:key, package_id:key, brief_mode:'translate', ...extra})
const lookup = item => item.ai_brief || {state:'new'}

test('active risks precede Chinese and translations, identity is physical, short batches are bounded', () => {
  const group = Array.from({length:5},(_,i)=>mod('short'+i,{brief_short:true}))
  const items = [
    mod('inactive'),mod('en'),mod('zh',{brief_mode:'relations'}),...group,
    mod('risk',{brief_risk:true}),mod('sibling',{package_id:'risk',brief_risk:true}),
    mod('cnRisk',{brief_mode:'relations',incompatible_mods:[{package_id:'en'}]}),
  ]
  const stages=planBriefStages(items, lookup, new Set(['risk','en','cnRisk']),true)
  assert.deepEqual(stages.map(s=>s.phase),['risk','relations','active','translate'])
  assert.deepEqual(stages[0].groups.flat().map(i=>i.path_hash),['risk','cnRisk'])
  assert.deepEqual(stages[2].groups.flat().map(i=>i.path_hash),['en'])
  assert.equal(stages.at(-1).groups.filter(g=>g.length===4).length,1)
  assert.equal(stages.flatMap(s=>s.groups).flat().length,items.length)
})

test('never batch retries, singletons, different stages, cold metadata or manually submitted items', () => {
  const items = [mod('cn',{brief_mode:'relations'}),mod('en'),mod('retry',{ai_brief:{state:'partial'}}),
    mod('cold',{brief_needs_steam:true}),mod('warning',{brief_risk:true})].map(m=>({...m,brief_short:true}))
  assert.ok(planBriefStages(items,lookup,new Set(),true).every(s=>s.groups.every(g=>g.length===1)))
  assert.ok(planBriefStages([mod('a',{brief_short:true}),mod('b',{brief_short:true})],lookup,new Set(),false)[0].groups.every(g=>g.length===1))
})

test('ready items keep the per-mod review request even when short flags outlive a prior run', () => {
  const items = ['a','b'].map(k => mod(k,{brief_short:true,ai_brief:{state:'ready',translation:'中文'}}))
  const stages = planBriefStages(items,lookup,new Set(),true)
  assert.equal(stages[0].phase,'relations')
  assert.deepEqual(stages[0].groups, [[items[0]],[items[1]]])
})

test('timing is elapsed time per completed group, with no invented initial estimate', () => {
  assert.equal(briefRunStats(0,0,0,10,5).eta,null)
  assert.deepEqual(briefRunStats(10000,2,1,5,3),{eta:15,rate:20})
})
