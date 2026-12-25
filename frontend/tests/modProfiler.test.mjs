import { test } from 'node:test'
import assert from 'node:assert/strict'
import { frameList, rankProfile, chartBins, nativeRows, mergeWindow, traceMods, relatedPackages } from '../src/features/profiler/metrics.js'

const rows = [
  ['abc','Tick A','A.Tick','Steel','ludeon.rimworld','A'],
  ['abc','B.Draw','B.Draw','Iron','other','B'],
  ['ludeon.rimworld','Window.Draw','Window.Draw','','','Window'],
]
const data = [{area:'draw', entries:rows,frames:[
  [1000,20000,2,'',[0,3000,2,2000,1,8000,1,8000]],
  [1110,110000,1,'thing:Iron:other',[0,5000,1,5000,1,23000,4,20000,2,24000,1,24000]],
  [1130,20000,0,'',[]],
]}, {area:'draw', entries:[rows[1]], frames:[[1150,20000,0,'',[0,1000,1,1000]]]}]
const frames = frameList(data)

test('per-mod peaks combine methods within a frame, include idle frames, exclude nested calls and Def ownership', () => {
  const [a,b] = rankProfile(frames)
  assert.equal(a.key,'abc')
  assert.equal(a.total,36000)
  assert.equal(a.peak,25000)
  assert.equal(a.worst,1110)
  assert.equal(a.perFrame,9000)
  assert.equal(a.perCall,4000)
  assert.equal(a.callsPerFrame,2.25)
  assert.equal(a.inclusive,40000)
  assert.equal(a.spikes,2)
  assert.ok(Math.abs(a.percent - 36/170*100) < .001)
  assert.equal(b.key,'ludeon.rimworld')
  assert.deepEqual(a.sources,['ludeon.rimworld','other'])
  assert.equal(rankProfile(frames).length,2)
})
test('category, single frame, Def provider and executing mod are separate', () => {
  const [m]=rankProfile(frames.slice(1,2),'method','draw','abc')
  assert.equal(m.title,'B.Draw')
  assert.equal(m.total,20000)
  assert.equal(m.owner,'abc')
  const [def]=rankProfile(frames,'def','draw','abc')
  assert.equal(def.title,'Iron')
  assert.equal(def.source,'other')
  assert.equal(def.owner,'abc')
  assert.equal(rankProfile(frames,'mod','draw')[0].calls,9)
  assert.deepEqual(rankProfile(frames,'mod','update'),[])
})
test('chart keeps the worst spike and click even in a narrow bin, click covers following long frame', () => {
  const more=frameList([{area:'draw', entries:rows,frames:[[1000,15000,0,'thing:Bed',[2,1000,1,1000]],
    [1720,720000,1,'',[0,650000,1,650000]],[1730,10000,0,'',[]]]}])
  assert.equal(more[1].click,'thing:Bed')
  assert.equal(more[2].click,'')
  const grouped=chartBins(more,1)
  assert.equal(grouped.length,1)
  assert.equal(grouped[0].at,1720)
  assert.equal(grouped[0].click,'thing:Bed')
  assert.equal(rankProfile(more,'mod','click')[0].total,650000)
  assert.deepEqual(chartBins([],30),[])
})

test('native rows preserve rolling Dubs units and spikes, separate from selected window',()=>{
  const result=nativeRows({entries:rows,native:[[1,1300,6000,20,10,3,13.42,850]]})
  assert.equal(result[0].percent,13.42)
  assert.equal(result[0].spikes,3)
  assert.equal(result[0].peak,6000)
  assert.equal(result[0].perCall,650)
  assert.equal(result[0].callsPerFrame,2)
})
test('incremental replies reuse only the requested window in the same session and page',()=>{
  const old={session:'s',page:'a',blocks:data}
  const newer={session:'s',page:'a',window:[1150,1200],blocks:[{frames:[[1200,20,1,'',[]]]}]}
  assert.deepEqual(mergeWindow(old,newer).blocks.map(b=>b.frames.at(-1)[0]),[1150,1200])
  assert.equal(mergeWindow(old,{...newer,page:'b'}).blocks.length,1)
  assert.equal(mergeWindow(old,{...newer,session:'x'}).blocks.length,1)
})

test('automatic lines rank short spikes, aggregate a mod once and report the hovered cycle leader',()=>{
  const result=traceMods(frames)
  assert.deepEqual(result.series.map(s=>s.owner),['abc','ludeon.rimworld'])
  assert.deepEqual(result.points.map(p=>p.lines[0]),[10000,25000,0,1000])
  assert.equal(result.points[1].leader.owner,'abc')
  assert.equal(result.points[1].leader.time,25000)
  assert.equal(result.points[1].leader.method,'B.Draw')
  assert.equal(result.points[2].leader,null)
  const pinned=traceMods(frames,{owner:'abc',mode:'method',method:'B.Draw',label:'B.Draw'})
  assert.equal(pinned.points[1].lines[0],20000)
  assert.equal(pinned.points[1].leader.time,25000)
  assert.equal(pinned.points[1].root,110000)
})

test('a shared entry keeps type, Def and Harmony participants distinct from measured cost',()=>{
  const items=[
    ['ludeon.rimworld','Panel','Verse.Window.Draw','Steel','core','Mod.Win','type.owner','fix.a|fix.b'],
    ['ludeon.rimworld','Other','Verse.Window.Draw','','','Mod.Other','type.owner','fix.b'],
  ]
  const list=frameList([{entries:items,area:'gui',frames:[[1,14000,1,'',[0,5000,1,5000,1,2000,1,2000]]]}])
  assert.equal(rankProfile(list,'def').length,1)
  const [root]=rankProfile(list)
  assert.equal(root.owner,'ludeon.rimworld')
  assert.equal(root.total,7000)
  assert.deepEqual(relatedPackages(list,root.owner),[
    {owner:'type.owner',role:'type'},
    {owner:'fix.a',role:'patch'},
    {owner:'fix.b',role:'patch'},
    {owner:'core',role:'def'},
  ])
})
