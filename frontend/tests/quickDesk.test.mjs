import test from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { planMove, useQuickDesk } from '../src/features/mod/stores/quickDesk.js'
test('targeted move preserves both interlocks, order and exact sources',()=>{
 const ids=['a_steam','b','c','d','e_local','f']
 const links=id=>({a_steam:['a','b'],b:['a','b'],d:['d','e'],e_local:['d','e']})[id]
 assert.deepEqual(planMove(ids,['a_steam'],'d',true,links).result,['c','d','e_local','a_steam','b','f'])
 assert.deepEqual(planMove(ids,['f'],'e_local',false,links).result,['a_steam','b','c','f','d','e_local'])
 assert.equal(planMove(ids,['b'],'a_steam',true,links),null)
 assert.equal(planMove(ids,['f'],'ghost',true,links),null)
 assert.equal(ids[0],'a_steam')
})
test('a second crosshair does not discard first filters, selection and log origin',async()=>{
 setActivePinia(createPinia())
 globalThis.requestAnimationFrame=fn=>fn()
 const desk=useQuickDesk(), app={uiState:{showLogDrawer:true},activeSidebarTab:'temp',setSidebarTab(t){this.activeSidebarTab=t}}
 const m={inventoryProfileId:'p',selectedIds:['a'],takeModById:id=>id,inactiveSource:'local',setInactiveSource(s){this.inactiveSource=s},selectMods(ids){this.selectedIds=ids}}
 let pos=117
 m.showInactiveCopies=false
 m.setShowInactiveCopies=show=>{m.showInactiveCopies=show}
 desk.register('active',{snapshot:()=>pos,restore:n=>{pos=n}})
 desk.remember(m,app)
 pos=880
 m.selectedIds=['b'];m.inactiveSource='all'
 m.showInactiveCopies=true
 desk.remember(m,app)
 assert.equal(app.uiState.showLogDrawer,false)
 await desk.back(m,app)
 assert.equal(pos,117)
 assert.equal(app.uiState.showLogDrawer,true)
 assert.equal(m.inactiveSource,'local')
 assert.equal(m.showInactiveCopies,false)
 assert.deepEqual(m.selectedIds,['a'])
})
