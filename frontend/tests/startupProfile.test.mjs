import { test } from 'node:test'
import assert from 'node:assert/strict'
import { matchStartupMark, duration, difference, series, rank, flags, topStages, repeatDiff } from '../src/features/profiler/startup.js'

test('missing measurement and actual zero always differ',()=>{
  assert.equal(duration(null),'—')
  assert.equal(duration(0),'0 ms')
  assert.equal(duration(3233888),'53:54')
  assert.equal(duration(3599999),'1:00:00')
  assert.equal(duration(1301),'1.30 s')
  assert.equal(difference(3210,null),'—')
  assert.equal(difference(2000,4000),'−2.00 s')
})
test('sort known timings first, filter by changes and search original title',()=>{
  const a={owner:'old',name:'Old',removed:true,ms:null}
  const b={owner:'hot',name:'Hot',ms:590,worker_ms:1,delta_ms:-7,issues:[{kind:'assembly'}]}
  const c={owner:'moved',name:'翻译',original:'First',ms:13,delta_ms:10,worker_ms:20,moved:true,changed:true}
  const rows=[a,b,c]
  assert.deepEqual(rank(rows,'time','ms',true,''),[b,c])
  assert.deepEqual(rank(rows,'all','ms',false,''),[c,b,a])
  assert.deepEqual(rank(rows,'changes','delta_ms',true,''),[c,a])
  assert.deepEqual(rank(rows,'issues','worker_ms',true,''),[b])
  assert.deepEqual(rank(rows,'all','index',false,'firST'),[c])
  assert.deepEqual(flags(c),['changed','moved'])
  assert.equal(rows[0],a)
})
test('comparison curves preserve missing data and do not mix log and native clocks',()=>{
  const input=[{id:'1',kind:'native',menu_ms:50,elapsed_ms:60},{id:'2',kind:'log',elapsed_ms:99},
    {id:'3',kind:'native',menu_ms:50,elapsed_ms:58}]
  const points=series(input,input[0])
  assert.deepEqual(points.map(v=>v.value),[58,null,60])
  assert.equal(points[0].id,'3')
  assert.deepEqual(series([],null),[])
})
test('stage repeats are combined and different errors never get a delta',()=>{
  const stages=topStages([{name:'X',ms:4},{name:'A',ms:10},{name:'X',ms:9}])
  assert.deepEqual(stages,[{name:'X',ms:13},{name:'A',ms:10}])
  assert.equal(repeatDiff({key:'a',span_ms:18},{key:'b',span_ms:2}),null)
  assert.equal(repeatDiff({key:'a',span_ms:18},{key:'a',span_ms:2}),16)
})

test('WebView serializes missing log options as null in history and omits them in detail',()=>{
  const history=[{id:'y',kind:'log',elapsed_ms:3233888,hooks:null,menu_ms:null},
    {id:'x',kind:'log',elapsed_ms:1621150,hooks:null,menu_ms:null}]
  const current={id:'y',kind:'log',elapsed_ms:3233888}
  assert.deepEqual(series(history,current).map(i=>i.value),[1621150,3233888])
  assert.equal(series([{kind:'native',hooks:true,elapsed_ms:6000}],{kind:'native',hooks:false})[0].value,null)
})

test('row timings stay with the measured physical copy, including version and file stamp',()=>{
  const mod={package_id:'P.Example',path_hash:'abc',version:'1.0',file_modify_time:100,file_size:300,local_version_id:'v1'}
  const hit={owner:'p.example',asset:['abc','1.0','100','300','v1'],ms:0}
  const marks=new Map([['p.example',hit]])
  assert.equal(matchStartupMark(mod, marks),hit)
  for (const changed of [{path_hash:'new'}, {isMissing:true}, {disabled:true}, {version:'2.0'}, {file_size:1},
      {local_version_id:'v2'}, {file_modify_time:142}, {package_id:'other'}])
    assert.equal(matchStartupMark({...mod,...changed}, marks),null)
  assert.equal(matchStartupMark(null,marks),null)
})
