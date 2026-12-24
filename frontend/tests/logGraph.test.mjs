import { test } from 'node:test'
import assert from 'node:assert/strict'
import { layoutNetwork, highlight, graphPreview, quoteEvidence, readonlyReport } from '../src/features/diagnosis/logGraph.js'
import { archiveLogAnswer } from '../src/features/diagnosis/diagnosis.js'

const event=(line,fields={})=>({line,level:'ERROR',title:'问题'+line,evidence:'[demo] evidence '+line,
  effect:'unknown',impact:null,children:[],child_count:0,related:[],count:1,...fields})
const mod=(pid,lines,extra={})=>({pid,name:pid,lines,links:lines.map(line=>({line,weight:90,evidence:'direct'})),
  line:lines[0],level:'ERROR',...extra})
test('verified crash uses summary source without implying a Player.log line zero or blaming a recovery frame',()=>{
  const crash=event(0,{effect:'fatal_exit',impact:100,location:'summary.txt:6',evidence:'0xC0000005'})
  const graph={mods:[mod('AddOn',[4],{selected:true}),mod('Image',[0],{selected:true})],
    problems:[crash,event(4,{related:[5]}),event(5,{effect:'recovery_failed',impact:100})],
    plan:{tokens:['Image','AddOn']},priority:{tokens:['Image']}}
  const preview=graphPreview(graph)
  assert.equal(preview.priority.pid,'Image')
  assert.equal(preview.issues[0].line,0)
  const net=layoutNetwork(graph)
  const f=net.ids.get('i:0')
  const msg=quoteEvidence(f,'Player.log')
  assert.ok(msg.includes('summary.txt:6')&&!msg.includes('#0'))
  assert.equal(net.ids.get('e:fatal_exit').location,'summary.txt:6')
  assert.ok(highlight(net,'e:fatal_exit').has('m:Image'))
  assert.ok(!highlight(net,'e:fatal_exit').has('m:AddOn'))
})
const example={mods:[mod('A',[1,2],{score:90,selected:true}),mod('B',[2]),mod('C',[3])],
  problems:[event(1,{related:[2,3,777],effect:'load',impact:100}),event(2,{effect:'feature',impact:50,
    child_count:2,children:[event(11),event(12)]}),event(3),event(4)],
  plan:{tokens:['A']}}
test('shared Mod appears once, in one network with multiple roots and later issues',()=>{
  const {nodes,edges}=layoutNetwork(example)
  assert.equal(nodes.filter(n=>n.id==='m:A').length,1)
  assert.equal(nodes.filter(n=>n.kind==='issue').length,4)
  assert.equal(nodes.find(n=>n.id==='m:A').shared,true)
  assert.ok(edges.some(e=>e.from==='i:1'&&e.to==='i:2'&&e.kind==='possible'))
  assert.ok(edges.every(e=>nodes.find(n=>n.id===e.from).x<nodes.find(n=>n.id===e.to).x))
  assert.ok(edges.every(e=>!e.path.includes('NaN')))
  for(const a of nodes)for(const b of nodes)if(a!==b)assert.ok(
    Math.abs(a.x-b.x)>=a.width||Math.abs(a.y-b.y)>=a.height)
  assert.deepEqual(layoutNetwork(example).nodes,nodes)
})
test('focus only follows the two directions from the clicked node, never unrelated siblings',()=>{
  const net=layoutNetwork(example)
  const set=highlight(net,'i:2')
  for(const id of ['m:A','m:B','i:1','i:2','c:11','c:12'])assert.ok(set.has(id),id)
  for(const id of ['m:C','i:3','i:4'])assert.ok(!set.has(id),id)
  assert.ok(highlight(net,'shared').has('m:A'))
  assert.ok(!highlight(net,'shared').has('i:4'))
  assert.equal(highlight(net,'').size,net.nodes.length)
})
test('bounded child groups without losing occurrences, lines, unresolved errors or quoted context',()=>{
  const graph={mods:[],problems:[event(44,{child_count:501,child_repeats:15773,
    children:Array.from({length:200},(_,i)=>event(i+101))})],plan:{tokens:[]}}
  const net=layoutNetwork(graph)
  const group=net.nodes.find(n=>n.kind==='child')
  assert.equal(group.events.length,200)
  assert.equal(group.total,501)
  assert.equal(group.count,15773)
  assert.ok(net.nodes.length<5)
  assert.ok(quoteEvidence(group,'Player.log',group.events[1]).includes('#102'))
  assert.ok(!quoteEvidence(group,'Player.log',group.events[1]).includes('#101'))
  assert.equal(graphPreview(graph).first.line,44)
})
test('many branches stay bounded and fit; a dense chain does not lose evidence',()=>{
  const problems=Array.from({length:80},(_,i)=>event(i+1,{related:[i+2],effect:'feature',impact:50,
    child_count:200,child_repeats:800,children:Array.from({length:200},(_,j)=>event(101+i*200+j))}))
  const net=layoutNetwork({mods:[mod('common',problems.map(p=>p.line))],problems,plan:{tokens:[]}})
  assert.ok(net.nodes.length<=170)
  assert.ok(net.width<2100)
  assert.equal(net.nodes.filter(n=>n.kind==='issue').length,80)
  assert.ok(net.nodes.every(n=>n.x>=0&&n.y>=0&&n.x+n.width<=net.width&&n.y+n.height<=net.height))
})
test('a live file that cannot be verified stays readable, never offers an action',()=>{
  const r=readonlyReport('Player.log',[{target_line:7,title:'Hint',level:'ERROR',
    mods:[{package_id:'one',name:'One',recommendation:'pause'}]}])
  assert.equal(r.graph.problems[0].line,7)
  assert.equal(r.graph.mods[0].score,null)
  assert.equal(r.graph.plan.tokens.length,0)
  assert.equal(r.graph.plan.unavailable,'unverified')
})
test('a sparse incident on a long log is readable without scrolling to the middle',()=>{
  const problems=Array.from({length:80},(_,i)=>event(i+1,i===0?{impact:100,effect:'map'}:{}))
  const reporting=mod('reporter',problems.map(r=>r.line))
  reporting.links=reporting.links.map(l=>({...l,weight:20,evidence:'mention',role:'observer'}))
  const net=layoutNetwork({mods:[mod('first',[1]),mod('last',[79]),reporting],problems})
  assert.ok(net.ids.get('m:first').y<240)
  assert.ok(net.ids.get('e:map').y<240)
  assert.ok(net.ids.get('m:last').y>8400)
  assert.equal(net.ids.get('m:reporter').shared,false)
  assert.equal(net.ids.get('i:1').shared,false)
  assert.ok(highlight(net,'i:1').has('m:reporter'))
  assert.ok(net.edges.filter(e=>e.from==='m:reporter').every(e=>e.quiet))
})
test('lead problem and preview match even with many unowned errors',()=>{
  const problems=Array.from({length:60},(_,i)=>event(i+1))
  const graph={mods:[mod('first',[40],{selected:true})],problems,plan:{tokens:['first']}}
  const net=layoutNetwork(graph)
  assert.ok(net.ids.get('i:'+graphPreview(graph).first.line).y<360)
  for(const lane of net.lanes)for(let i=1;i<lane.nodes.length;i++)
    assert.ok(lane.nodes[i].y>=lane.nodes[i-1].y+lane.nodes[i-1].height)
})
test('only the matching assistant turn receives an archived network, no request on ordinary messages',async()=>{
  let calls=0,profile='p'
  const api={diagnosis_reports:async()=>{calls++;return {status:'success',data:{id:'id',profile:'p',base:[],issues:[],graph:example}}}}
  const session={assistantId:'assistant.log_game',filename:'Player.log'}
  const msg={logIssues:[]}
  await archiveLogAnswer(api,session,msg,profile,()=>profile)
  assert.equal(calls,0)
  msg.logIssues=[{target_line:1}]
  await archiveLogAnswer(api,session,msg,profile,()=>profile)
  assert.equal(msg.diagnosisReport.graph,example)
  assert.equal(calls,1)
  const later={logIssues:msg.logIssues}
  const task=archiveLogAnswer(api,session,later,profile,()=>profile)
  profile='different'
  await task
  assert.equal(later.diagnosisReport,undefined)
})
