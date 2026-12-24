import assert from 'node:assert/strict'
import test from 'node:test'
import { listModTitle, modSubtitle, missingModTitles, applyModTitles } from '../src/features/mod/lib/modTitles.js'

const mod = (name, extra={}) => ({name, path_hash:name, package_id:'icons', path:'Mods/'+name, ...extra})

test('Chinese subtitle remains independent of list mode, original names and aliases',()=>{
  const x=mod('Icons',{title_zh:'建筑图标',alias_name:'My icons'})
  assert.equal(modSubtitle(x),'建筑图标')
  assert.equal(listModTitle(x,false),'My icons')
  assert.equal(listModTitle(x,true),'建筑图标')
  assert.equal(listModTitle(mod('Tools'),true),'Tools')
  assert.equal(modSubtitle(mod('图标',{title_zh:'图标'})),'')
  assert.equal(modSubtitle(mod('图标',{title_zh:'别名'})),'')
  assert.equal(modSubtitle(mod('A',{isMissing:true,title_zh:'工具'})),'')
  assert.equal(x.name,'Icons')
  assert.equal(x.alias_name,'My icons')
})

test('only submit missing foreign titles and apply results to the matching snapshot',()=>{
  const x=mod('One',{title_zh:'一个'}), y=mod('Two')
  const all=[x,y,y,mod('中文'),mod('Unavailable',{isMissing:true}),mod('Core',{source:'core'}),mod('Off',{disabled:true})]
  assert.deepEqual(missingModTitles(all),[y])
  x.coexist_workshop_variant=y
  applyModTitles([x],[{path_hash:'Two',name:'Former',title_zh:'过期'}])
  assert.ok(!y.title_zh)
  applyModTitles([x],[{path_hash:'Two',name:'Two',title_zh:'二号'}])
  assert.equal(y.title_zh,'二号')
  assert.equal(x.title_zh,'一个')
  assert.deepEqual(missingModTitles(all),[])
})
