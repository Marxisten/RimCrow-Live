import assert from 'node:assert/strict'
import test from 'node:test'
import { modSubtitle, listModTitle, missingModTitles, applyModTitles } from '../src/features/mod/lib/modTitles.js'
import { planBriefRun, previousTranslations, needsRelationsOnly } from '../src/features/mod/lib/briefInventory.js'

const item = (id, more = {}) => ({ package_id: id, name: 'New name', path: 'Mods/' + id, path_hash: id, ...more })
const lookup = mod => mod.ai_brief || {}

test('the previous name is visible in Chinese mode and stays queued until a matching result arrives', () => {
  const mod = item('demo', {previous_title_zh: '旧译名'})
  assert.equal(modSubtitle(mod), '旧译名')
  assert.equal(listModTitle(mod, false), mod.name)
  assert.equal(listModTitle(mod, true), '旧译名')
  assert.deepEqual(missingModTitles([mod]), [mod])
  applyModTitles([mod], [{path_hash:'demo', name:'Another name', title_zh:'错误的译文'}])
  assert.equal(modSubtitle(mod),'旧译名')
  applyModTitles([mod], [{path_hash:'demo', name:mod.name, title_zh:'新译名'}])
  assert.equal(modSubtitle(mod),'新译名')
  assert.ok(!mod.previous_title_zh)
  assert.deepEqual(missingModTitles([mod]), [])
})

test('an all-library run separates previous names, changed descriptions and reused text', () => {
  const old = item('a', {previous_title_zh:'旧名', ai_brief:{state:'updated',previous_translation:'早期译文'}})
  const retry = item('b', {brief_mode:'relations', ai_brief:{state:'partial', previous_translation:'保留译文', steps:{translation:false}}})
  const reused = item('c', {ai_brief:{state:'ready',updated:true,translation:'沿用'}})
  const done = item('d', {ai_brief:{state:'ready',translation:'仍有效'}})
  const items = [old,retry,reused,done,old,item('e',{disabled:true,previous_title_zh:'跳过'})]
  const plan = planBriefRun(items, lookup)
  assert.deepEqual(plan.queue, [old,retry])
  assert.equal(needsRelationsOnly(retry, lookup(retry)),false)
  assert.deepEqual(previousTranslations(items,lookup), {titles:1, briefs:2, reused:1})
  old.ai_brief = {state:'ready',translation:'已换新'}
  assert.deepEqual(previousTranslations(items,lookup), {titles:1, briefs:1, reused:1})
})
