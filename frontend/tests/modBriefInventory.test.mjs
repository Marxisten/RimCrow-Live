import assert from 'node:assert/strict'
import test from 'node:test'
import { briefWorkshopTarget, buildBriefIndex, compareBriefSnapshots, planBriefRun, resolveBriefTags } from '../src/features/mod/lib/briefInventory.js'

const mod = (id, name, extra = {}) => ({
  package_id: id, path: 'Mods/' + id, path_hash: id, name, ...extra,
})

test('a navigation hint never changes local identity, even for a translated title with a local English copy', () => {
  const legacy = {related:[{name:'魔界科技-灵能职业包',package_id:'',workshop_id:''}]}
  const [row] = resolveBriefTags(legacy, buildBriefIndex([
    mod('aranmaho.makai.psycast', 'MakaiTech - Psycast', {workshop_id:'2959816991'}),
    mod('other.zh', 'MakaiTech - Psycast 汉化', {workshop_id:'3530312899'}),
  ]))
  assert.deepEqual([row.status,row.pid,row.workshop_id,row.linkedId], ['missing','','',''])
  assert.equal(briefWorkshopTarget(row).url, 'https://steamcommunity.com/sharedfiles/filedetails/?id=2959816991')
  const [offline] = resolveBriefTags(legacy, buildBriefIndex([]))
  assert.equal(offline.workshopQuery.package_id, 'aranmaho.makai.psycast')
  assert.equal(briefWorkshopTarget(offline,'2959816991').url, briefWorkshopTarget(row).url)
  assert.equal(legacy.related[0].workshop_id, '')
})

test('use the original id, a Steam URL or a unique linked title without trusting other websites', () => {
  const tags = resolveBriefTags({conflicts:[
    {name:'One', workshop_id:'123456789', url:'https://steamcommunity.com/sharedfiles/filedetails/?id=7777777'},
    {name:'Two', workshop_url:'https://steamcommunity.com/workshop/filedetails/?l=english&id=7654321'},
    {name:'Three', steam_url:'steam://url/CommunityFilePage/8888888'},
    'Four', 'Five', 'Duplicate',
    {name:'Unknown & 中文 #1', workshop_url:'https://steamcommunity.com.example/sharedfiles/filedetails/?id=9999999'},
  ],links:{items:[
    {name:'FOUR',workshop_id:'4444444'}, {name:'Duplicate',workshop_id:'1111111'}, {name:'Duplicate',workshop_id:'2222222'},
  ],unresolved:[{name:'Five',workshop_id:'5555555'}]}}, buildBriefIndex([]))
  const targets = tags.filter(r => r.kind === 'conflicts').map(row => briefWorkshopTarget(row))
  assert.deepEqual(targets.slice(0,5).map(t=>new URL(t.url).searchParams.get('id')), ['123456789','7654321','8888888','4444444','5555555'])
  assert.ok(targets.slice(5).every(t=>t.search))
  assert.equal(tags[5].workshopQuery, null)
  const search = new URL(briefWorkshopTarget(tags[6], '0000000').url)
  assert.equal(search.origin + search.pathname, 'https://steamcommunity.com/workshop/browse/')
  assert.equal(search.searchParams.get('appid'), '294100')
  assert.equal(search.searchParams.get('searchtext'), 'Unknown & 中文 #1')
})

test('keep a named reference and its Steam page on one row, including nested square brackets in a title', () => {
  const name = '[LTO] Colony Groups'
  const brief = {
    related: [name],
    source_text: '[url=https://steamcommunity.com/sharedfiles/filedetails/?id=2345493945][LTO] Colony Groups[/url]',
  }
  const index = buildBriefIndex([])
  const [before] = resolveBriefTags(brief, index)
  assert.equal(briefWorkshopTarget(before).url,'https://steamcommunity.com/sharedfiles/filedetails/?id=2345493945')
  const rows = resolveBriefTags({...brief,links:{items:[{name,workshop_id:'2345493945',source:'api'}]}},index)
  assert.deepEqual(rows.map(r=>[r.kind,r.status,r.origin]),[['related','missing','api']])
  const ambiguous = resolveBriefTags({...brief,source_text:brief.source_text+brief.source_text.replace('2345493945','4444444444')},index)
  assert.equal(briefWorkshopTarget(ambiguous[0]).search,true)
})

test('the local plan skips cached, disabled, missing and official records, deduplicating physical copies', () => {
  const cold = mod('a', 'A', { brief_needs_steam: true, ai_brief: { state: 'updated' } })
  const warm = mod('b', 'B', { ai_brief: { state: 'partial' } })
  const records = [
    cold, warm, cold, mod('c', 'C', { ai_brief: { state: 'ready' } }),
    mod('d', 'D', { disabled: true }), mod('e', 'E', { isMissing: true }), mod('ludeon.rimworld', 'Core'),
  ]
  const plan = planBriefRun(records, item => item.ai_brief)
  assert.deepEqual(plan, { queue: [warm, cold], cold: [cold], skipped: 1 })
})

test('manual review includes only requested ready copies and keeps full runs incremental', () => {
  const ready = {state:'ready', translation:'旧译文'}
  const one = mod('first','First',{ai_brief:ready,brief_mode:'translate'})
  const other = mod('other','Other',{ai_brief:ready})
  const added = mod('new','New')
  const list = [other, added, one, one, mod('missing','Missing',{isMissing:true}),mod('ludeon.rimworld','Core')]
  const lookup = item => item.ai_brief
  const plan = planBriefRun(list, lookup, new Set(['first','missing','ludeon.rimworld']))
  assert.deepEqual(plan.queue, [one, added])
  assert.equal(plan.skipped, 1)
  assert.deepEqual(planBriefRun(list, lookup).queue, [added])
  assert.equal(ready.state, 'ready')
})

test('available translations and Chinese descriptions precede foreign text, preserving order within each pass', () => {
  const cn = mod('zh', 'Chinese', { brief_mode: 'relations', brief_needs_steam: true })
  const cached = mod('old', 'Incomplete', { ai_brief: { state: 'partial', translation: '中文译文' } })
  const changed = mod('update', 'Updated', { ai_brief: { state: 'updated', translation: '旧译文' } })
  const english = mod('en', 'English')
  const done = mod('ok', 'Ready', { ai_brief: { state: 'ready' } })
  const plan = planBriefRun([english, changed, done, cached, cn, cn], item => item.ai_brief)
  assert.deepEqual(plan.queue.map(item => item.path_hash), ['old','zh','en','update'])
  assert.equal(plan.skipped, 1)
  assert.deepEqual(plan.cold, [cn])
})

test('a stable total cannot conceal replacements, changed versions or unsaved results', () => {
  const from = new Map([['a', { ready: true }], ['b', { ready: false }], ['c', { ready: false, revision: 'old' }]])
  const to = new Map([['b', { ready: false }], ['c', { ready: false, revision: 'new' }], ['d', { ready: true }]])
  const report = compareBriefSnapshots(from, to, new Set(['b']))
  assert.deepEqual([report.start, report.end], [{ total: 3, ready: 1, pending: 2 }, { total: 3, ready: 1, pending: 2 }])
  assert.deepEqual([report.added, report.removed, report.changed, report.mismatch, report.matches], [1,1,1,1,false])
})

test('a failed item remains pending without a false count mismatch', () => {
  const from = new Map([['a', { ready: true }], ['b', { ready: false }], ['c', { ready: false }]])
  const to = new Map(from)
  to.set('b', { ready: true })
  const report = compareBriefSnapshots(from, to, new Set(['b']))
  assert.equal(report.matches, true)
  assert.deepEqual(report.end, { total:3, ready:2, pending:1 })
})

test('distinguish an uninstalled mention, ambiguous titles, disabled copies and explicit mismatches', () => {
  const index = buildBriefIndex([
    mod('base.one', 'Common', {workshop_id:'12345678'}), mod('base.two','Common'),
    mod('ghost', 'Gone', {isMissing:true}), mod('other','Universal Blueprints'),
  ], [{...mod('disabled','Disabled'), disabled:true, path_hash:'disabled-file'}])
  const tags = resolveBriefTags({related:[
    {name:'Blueprints'}, 'Gone', {name:'Common'}, {name:'Disabled'},
    {name:'Common', package_id:'base.two', workshop_id:'12345678'},
    {name:'Other', workshop_id:'0000000'}, 'Universal Blueprints',
  ]},index)
  assert.deepEqual(tags.map(row=>row.status), ['missing','missing','ambiguous','disabled','ambiguous','missing','installed'])
  assert.equal(tags[3].disabledHash, 'disabled-file')
  assert.equal(tags[4].pid, '')
  assert.equal(tags[5].workshop_id, '0000000')
})

test('resolve Steam IDs and unambiguous names without mixing identical titles', () => {
  const index = buildBriefIndex([
    mod('base.one', 'Common', { coexist_workshop_variant: mod('base.one', 'Workshop name', { workshop_id: '12345678' }) }),
    mod('base.two', 'Common', { workshop_id: '87654321' }),
    mod('base.lib', 'Library'),
  ])
  const tags = resolveBriefTags({
    conflicts: [{ name: 'Common', workshop_id: '12345678' }],
    related: [{ name: 'Workshop name' }, { name: 'Common' }, { name: ' LIBRARY ' }, { name: 'Common', package_id: 'Base.Two' }],
  }, index)
  assert.deepEqual(tags.map(row => [row.kind, row.pid, row.workshop_id]), [
    ['conflicts', 'base.one', '12345678'], ['related', '', ''],
    ['related', 'base.lib', ''], ['related', 'base.two', '87654321'],
  ])
})
