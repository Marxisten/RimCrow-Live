import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createPinia, setActivePinia } from 'pinia'
import { useAppStore } from '../src/app/stores/appStore.js'
import { useConfirmStore } from '../src/shared/components/modal/confirmStore.js'

function setup() {
  globalThis.document = {documentElement:{dataset:{},style:{setProperty(){}},classList:{toggle(){}}}}
  globalThis.window = {pywebview:{api:{}}, setTimeout, clearTimeout, addEventListener(){}, removeEventListener(){}}
  setActivePinia(createPinia())
  return [useAppStore(), useConfirmStore()]
}
const session = {profile_id:'default', launch_mode:'steam_client', requested_at: 2000}
const timeout = {running:false, failure_reason:'launch_timeout', runtime_session:{...session,state:'idle'}}
const started = {running:true,runtime_session:{...session,state:'running'}}

test('late Steam start dismisses only the timeout prompt and cannot resubmit on Enter', async () => {
  const [app, dialog] = setup()
  let retries = 0
  window.pywebview.api.game_launch_resolve_warning = () => { retries++ }
  app.applyGameStatus({...timeout, failure_reason:'', runtime_session:{...session,state:'launching',workshop_pending:true}})
  assert.equal(dialog.isVisible, false)
  assert.equal(app.runtimeSession.workshop_pending, true)
  app.applyGameStatus(timeout)
  assert.equal(dialog.isVisible,true)
  assert.equal(dialog.state.defaultActionValue,'cancel')
  app.applyGameStatus(started)
  assert.equal(dialog.isVisible,false)
  assert.equal(app.isGameRunning,true)
  app.applyGameStatus(timeout)
  assert.equal(app.isGameRunning,true)
  assert.equal(dialog.isVisible,false)
  const other = dialog.confirmAction('test', 'unrelated')
  app.applyGameStatus(started)
  assert.equal(dialog.isVisible,true)
  dialog.cancel()
  await other
  assert.equal(retries, 0)
})

test('a queued timeout for an earlier launch cannot replace the latest launch', () => {
  const [app, dialog] = setup()
  app.applyGameStatus({running:false,runtime_session:{...session,requested_at:6000,state:'launching'}})
  app.applyGameStatus(timeout)
  assert.equal(dialog.isVisible,false)
  assert.equal(app.runtimeSession.requested_at,6000)
})

test('delayed Steam pending events cannot roll back a detected game process', () => {
  const [app, dialog] = setup()
  app.applyGameStatus(started)
  app.applyGameStatus({running:false,runtime_session:{...session,state:'launching',workshop_pending:true}})
  assert.equal(app.isGameRunning, true)
  assert.equal(app.runtimeSession.state, 'running')
  assert.equal(dialog.isVisible, false)
  app.applyGameStatus({running:false,runtime_session:{state:'idle'}})
  assert.equal(app.isGameRunning, false)
})
