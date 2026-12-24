import {test} from 'node:test'
import assert from 'node:assert/strict'
import {filterIssues, trialCandidates, archiveLogAnswer} from '../src/features/diagnosis/diagnosis.js'

const rows=[
  {level:'ERROR',title:'异常',confidence:'suspected',target_line:844,trial:['addon'],mods:[{package_id:'addon',name:'拓展'}],
   children:[{ref:'3E71416D',target_line:950585,evidence:'NullReferenceException'}]},
  {level:'WARNING',title:'Missing texture',confidence:'related',target_line:11200,trial:[],mods:[{package_id:'other'}]},
]

test('evidence and secondary references open their root, no name guessing',()=>{
  for (const s of ['3e71416d','#950585','nullReference','拓展','addon']) assert.deepEqual(filterIssues(rows,'all',s),[rows[0]])
  assert.deepEqual(filterIssues(rows,'WARNING',''),[rows[1]])
  assert.deepEqual(filterIssues(rows,'suspected',''),[rows[0]])
  assert.deepEqual(filterIssues(rows,'ERROR','Missing'),[])
  const mixed=[{confidence:'related',cause:'unknown'},{confidence:'unknown',cause:'unknown'}]
  assert.deepEqual(filterIssues(mixed,'unknown',''),[mixed[1]])
  assert.deepEqual(filterIssues(mixed,'related',''),[mixed[0]])
})
test('trial suggestions require a single active source and an evidenced issue',()=>{
  const list=[...rows,{confidence:'unknown',trial:['other']},{confidence:'confirmed',trial:['addon','missing']},rows[0]]
  assert.deepEqual(trialCandidates(list,['other','addon_steam']),['addon_steam'])
  assert.deepEqual(trialCandidates(list,['other','addon_steam','addon']),[])
})
test('only the matching game answer writes history, without another completion', async()=>{
  let calls=0
  const bridge={diagnosis_reports:async(profile,action,data)=>{
    calls++
    assert.equal(action,'assistant')
    assert.equal(profile,'default')
    assert.equal(data.filename,'Player.log')
    return {status:'success',data:{id:'record1'}}
  }}
  const msg={logIssues:[{...rows[0],evidence:'missing class'}]}
  const session={assistantId:'assistant.log_game',filename:'Player.log'}
  await archiveLogAnswer(bridge,session,msg,'default',()=> 'default')
  assert.equal(msg.diagnosisId,'record1')
  await archiveLogAnswer(bridge,session,msg,'default',()=> 'default')
  await archiveLogAnswer(bridge,{...session,assistantId:'assistant.log_app'},{logIssues:rows},'default',()=> 'default')
  await archiveLogAnswer(bridge,session,{logIssues:rows},'default',()=> 'other')
  assert.equal(calls,1)
})
