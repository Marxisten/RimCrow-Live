import test from 'node:test'
import assert from 'node:assert/strict'
import { buildCoverage, planLanguageReviews, joined } from '../src/features/mod/lib/localization.js'

const pair = (id, pack, source = 'script', decision = null) => ({id, owner: 'ship', pack, source, decision})
function example() {
  const assets = {
    ship:{total:4, native:0, groups:[
      {packs:['zh','other'], count:1, examples:['Fuel']},
      {packs:['other'], count:3, examples:['UpdateNotice_Title','UpdateNotice_Body','UpdateNotice_Confirm']},
    ]},
    zh:{pack:true, has_zh:true}, other:{pack:true, has_zh:true},
    local:{total:1, native:1, groups:[]},
    empty:{total:0, native:0, groups:[]},
    skipped:{total:1, native:0, incomplete:true, groups:[{count:1,packs:[],examples:['x']}]},
  }
  return {assets, links:[pair('one','zh'),pair('two','other','candidate')]}
}

test('inactive pack can be located but contributes nothing until enabled', () => {
  const data = example()
  const result = buildCoverage(data,new Set(['ship','empty','local','skipped']))
  assert.deepEqual([...result.missing], ['ship'])
  assert.equal(result.entries.get('ship').links.length,2)
  assert.equal(result.entries.get('zh').links[0].owner,'ship')
  assert.equal(result.entries.get('empty').status,'unknown')
  assert.equal(result.entries.get('skipped').status,'unknown')
  assert.equal(result.entries.get('local').status,'covered')
  assert.deepEqual(result.entries.get('ship').gains, {zh:1})
  assert.equal(buildCoverage(data,new Set(['zh'])).partial.size,0)
})

test('unverified match, partial ship, reviewed union, disable and replace without mutating input', () => {
  const data=example()
  const active=new Set(['ship','zh','other'])
  const initial=buildCoverage(data,active)
  assert.deepEqual([...initial.partial],['ship'])
  assert.equal(initial.entries.get('ship').missing,3)
  assert.deepEqual(initial.entries.get('ship').gains,{})
  assert.equal(initial.entries.get('ship').examples[0],'UpdateNotice_Title')
  assert.equal(initial.entries.get('zh').status,'pack')
  data.links[1].decision='yes'
  assert.deepEqual(buildCoverage(data,new Set(['ship','zh'])).entries.get('ship').gains,{other:3})
  const result=buildCoverage(data,active)
  assert.equal(result.entries.get('ship').translated,4)
  assert.equal(result.entries.get('ship').status,'covered')
  data.links[1].decision='no'
  assert.equal(buildCoverage(data,new Set(['ship','other'])).entries.get('ship').status,'missing')
  assert.ok(!joined({...data.links[1],decision:'unsure'}))
  assert.ok(joined({...data.links[1],source:'manual',decision:null}))
  assert.equal(data.assets.ship.native,0)
})

test('full scan is incremental, manual recheck works from either endpoint once, user decisions are exempt', () => {
  const data=example()
  data.links.push(pair('three','zh','manual'),pair('four','other','candidate','no'),
    pair('five','zh','candidate','yes'),pair('six','zh','candidate','unsure'))
  assert.deepEqual(planLanguageReviews(data,new Set(['ship']),false),['two'])
  assert.deepEqual(planLanguageReviews(data,new Set(['ship','zh']),true),['one','two','four','five','six'])
  assert.deepEqual(planLanguageReviews(data,new Set(['other']),true),['two','four'])
  assert.deepEqual(planLanguageReviews(data,new Set(['unrelated']),true),[])
  data.links[1].decision='yes'
  assert.deepEqual(planLanguageReviews(data,new Set(['ship']),false),[])
})
