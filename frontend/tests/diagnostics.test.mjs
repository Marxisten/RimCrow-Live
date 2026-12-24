import {trialPlan} from '../src/features/load-order/trialPlan.js'
import test from 'node:test'
import assert from 'node:assert/strict'
test('trial preserves official items, required dependencies transitively and linked copies',()=>{
  const base=['ludeon.rimworld','frame','addon','user','a_steam','b','d']
  const get=i=>({dependencies_mods:{addon:['frame'],user:['addon']}[i]||[]})
  const chain=i=>i==='a_steam'?['a','b']:null
  const plan=trialPlan(base,base.filter(i=>i!=='user'&&i!=='b'),get,chain,'1.7')
  assert.deepEqual(plan.remove,['d'])
  assert.deepEqual(plan.ids,base.slice(0,-1))
  assert.deepEqual(trialPlan(base,base,get,chain,'1.7').ids,['ludeon.rimworld'])
})
