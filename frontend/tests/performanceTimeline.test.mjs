import test from 'node:test'
import assert from 'node:assert/strict'
import { axis, defaultMetric, displayClock, closest, pickLog, peakIndex, rangeArgs, timelinePath, formatAmount } from '../src/features/app-log/performanceTimeline.js'

test('prefer Player for an empty Companion, respect a previous run', () => {
  const choices = [{name:'Player.log', size:44}, {name:'RimCrow_Realtime.log',size:0}, {name:'History_foo_Player.log', size:8}]
  assert.equal(pickLog(choices, 'RimCrow_Realtime.log'), 'Player.log')
  assert.equal(pickLog(choices, 'History_foo_Player.log'), 'History_foo_Player.log')
  assert.equal(pickLog([], ''), '')
  assert.equal(defaultMetric({series:{click:[[2,38,-4]],frame:[[2,93,-5]],vram:[[1,7,2]]}}),'click')
  assert.equal(defaultMetric({series:{errors:[[1,90,2]],vram:[[7,408,77]]}}),'vram')
  assert.equal(defaultMetric({series:{}}),'')
})
test('same pixels and tied timestamps use vertical proximity, memory headroom uses minimum', () => {
  const p=[[0,800,2],[1000,120,5],[1000,51,7],[8000,1050,9]]
  const scale=axis(p,0,8000,610)
  assert.equal(closest(p,scale,scale.x(1000),scale.y(51)),2)
  assert.equal(peakIndex(p,'commit'),2)
  assert.equal(peakIndex(p,'frame'),3)
  assert.equal(peakIndex([],'frame'),-1)
  assert.equal(closest([],scale,0,0),-1)
  assert.equal(formatAmount(6.125), '6.13')
})
test('one point, zoom, midnight, honest sparse series', () => {
  const at=Date.UTC(2026,11,23,23,59,58,333)
  const a=axis([[at,0,3]],at,at,300)
  assert.ok(a.x(at)>0 && a.x(at)<300 && Number.isFinite(a.y(0)))
  assert.deepEqual(rangeArgs('game'),[-1,0])
  assert.deepEqual(rangeArgs('recent'),[-2,0])
  assert.deepEqual(rangeArgs('zoom',at),[at-30000,at+30000])
  assert.deepEqual(rangeArgs('all'),[0,0])
  assert.equal(displayClock(at,true),'23:59:58.333')
  assert.equal(displayClock(at+3000,true),'00:00:01.333')
  const dots=[[at,12,5],[at+7000,98,6]]
  assert.equal(timelinePath(dots,axis(dots,at,at+7000,800),'frame').match(/M/g).length,2)
  assert.equal(timelinePath(dots,axis(dots,at,at+7000,800),'rise').match(/L/g).length,1)
})

test('collapse repeated stack headers without hiding the selected line or a different owner', async()=>{
  const {groupContext} = await import('../src/features/app-log/performanceTimeline.js')
  const rows=Array.from({length:8},(_,i)=>({line:i+1,at:i*120,message:'MissingMethodException',kind:'error',
    level:'ERROR',details:'[Ref 123]\n at '+(i===6?'Second.Hook':'First.Hook')+'(int x)'}))
  const result=groupContext(rows,4)
  assert.deepEqual(result.map(r=>r.line),[1,4,5,7,8])
  assert.equal(result[0].repeats,3)
  assert.equal(rows[0].repeats,undefined)
})
