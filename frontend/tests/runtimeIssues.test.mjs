import {test} from 'node:test'
import assert from 'node:assert/strict'
import { runtimeIndex, runtimeRows, runtimeRequest } from '../src/features/mod/lib/runtimeIssues.js'

const mod=(id,extra={})=>({package_id:id, path:id, name:'Mod '+id,path_hash:id+'hash',
  version:'1',file_modify_time:123,file_size:44,...extra})
const member=id=>({pid:id,token:id,name:id,stamp:[id+'hash','1','123','44','']})
const pair=(a,b,score=90,status='matching')=>({members:[member(a),member(b)],report:'r',score,kind:'conflict',line:1,status})
const models={a:mod('a'), b:mod('b'), c:mod('c'), b_steam:mod('b',{store:'workshop',path_hash:'steamcopy'})}
const resolve=id=>models[id]||{package_id:id,isMissing:true}
const project=(rows,ids=['a','b','c'],selected=models.a)=>runtimeRows(runtimeIndex(rows),selected,ids,resolve)

test('only the exact pair is shown on either side, ranked by score',()=>{
  const rows=[pair('a','c',45),pair('a','b'),{members:[member('a')],report:'r',line:0,score:72,status:'matching',kind:'self'}]
  assert.deepEqual(project(rows).map(r=>[r.peer?.pid,r.score]),[['b',90],[undefined,72],['c',45]])
  assert.deepEqual(project(rows,['a','b','c'],models.b).map(r=>r.peer.pid),['a'])
  assert.deepEqual(project(rows,['a','b','c'],models.c).map(r=>r.peer.pid),['a'])
  assert.ok(!project(rows).some(r=>r.history))
})
test('unsaved edits, ghost entries and latest launch are independent of old reports',()=>{
  const rows=[pair('a','c',72,'absent'),pair('a','b'),pair('a','d')]
  assert.equal(project(rows).filter(r=>!r.history).length,1)
  assert.ok(project(rows,['a']).every(r=>r.history))
  assert.ok(project(rows,['b','c']).every(r=>r.history))
  assert.ok(project(rows,[],mod('d',{isMissing:true})).every(r=>r.history))
  assert.equal(project(rows).find(r=>r.peer.pid==='d').locate,false)
  assert.equal(project(rows,['a']).find(r=>r.peer.pid==='b').enabled,false)
  assert.equal(project(rows,['a']).find(r=>r.peer.pid==='b').locate,true)
  assert.equal(project([pair('a','b',90,'clear')])[0].history,true)
  assert.equal(project([pair('a','b',90,'unverified')])[0].history,true)
})
test('source swaps, changed local copy, duplicate package and same-name unrelated mods',()=>{
  const rows=[pair('a','b')]
  assert.equal(project(rows,['a','b_steam'])[0].status,'changed')
  assert.equal(project(rows,['a','b_steam'])[0].history,true)
  assert.equal(project(rows,['a','b'],models.b_steam)[0].history,true)
  const resolveChanged=id=>id==='a'?mod(id,{local_version_id:'two'}):resolve(id)
  assert.equal(runtimeRows(runtimeIndex(rows),resolveChanged('a'),['a','b'],resolveChanged)[0].status,'changed')
  assert.ok(project(rows,['a','b','b_steam'])[0].history)
  assert.deepEqual(project(rows,[],mod('other',{name:'Mod a'})),[])
})
test('a previous profile or stale overlapping response cannot replace the newest results',async()=>{
  const pending=[], calls=[]
  const refresh=runtimeRequest((profile,items)=>calls.push([profile,items]))
  const api={diagnosis_reports:(profile,action)=>new Promise(resolve=>{
    assert.equal(action,'runtime_issues')
    pending.push(data=>resolve({status:'success',data:{profile,rows:data}}))
  })}
  const first=refresh(api,'one'), second=refresh(api,'two')
  pending[1]([pair('a','c')]); await second
  pending[0]([pair('a','b')]); await first
  assert.equal(calls.length,1)
  assert.equal(calls[0][0],'two')
  assert.equal(calls[0][1][0].members[1].pid,'c')
})
