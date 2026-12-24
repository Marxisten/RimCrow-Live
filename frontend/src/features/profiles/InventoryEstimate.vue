<template>
  <section class="space-y-2 rounded-xl border border-border-base/10 bg-bg-inset/40 p-3 text-xs text-text-soft">
    <div v-if="editable" class="flex flex-wrap gap-3 text-accent-primary">
      <button type="button" @click="preset('copy')">{{ t('estimate.copy','沿用当前环境') }}</button>
      <button type="button" @click="preset('test')">{{ t('estimate.test','隔离试跑') }}</button>
      <button type="button" @click="preset('import')">{{ t('estimate.import','导入到新环境') }}</button>
    </div>
    <strong>{{ t('estimate.title','预计可见的实体目录') }}</strong>
    <div class="flex flex-wrap gap-4">
      <span v-for="(label,key) in labels" :key="key">{{ label }}　{{ busy?'…':counts[key]??'—' }}</span>
    </div>
    <p class="text-text-dim">{{ t('estimate.hint','按当前路径和来源开关估算，不含链接和本次待导入文件。共用本体目录，管理器库与工坊库全局共享，实际以扫描为准。') }}</p>
  </section>
</template>
<script setup>
import {ref,watch,onBeforeUnmount} from 'vue'
import {t} from '../../shared/i18n'
import {useProfileStore} from './profileStore'
const p=defineProps({form:Object,editable:Boolean})
const profiles=useProfileStore()
const labels={local:t('desk.local','本地'),managed:t('estimate.self','管理器'),workshop:'Steam'}
const counts=ref({}),busy=ref(false)
function preset(key){
  const cur=profiles.currentProfile||{}
  p.form.copy_current_data=key==='copy'
  p.form.use_self_mods=key!=='test'&&!!cur.use_self_mods
  p.form.prefer_steam_launch=key!=='test'&&!!cur.prefer_steam_launch
  p.form.use_workshop_mods=key!=='test'&&!p.form.prefer_steam_launch&&!!cur.use_workshop_mods
  if (key==='copy')p.form.game_install_path=cur.game_install_path||p.form.game_install_path
  if (key!=='copy')p.form.user_data_path=''
}
let timer,no=0
watch(()=>[p.form.game_install_path,!!(p.form.use_workshop_mods||p.form.prefer_steam_launch),!!p.form.use_self_mods],args=>{
  clearTimeout(timer);busy.value=true
  const n=++no
  timer=setTimeout(async()=>{
    try{const r=await window.pywebview.api.inventory_estimate(String(args[0]||''),args[1],args[2]);if(no===n)counts.value=r?.data||{}}
    catch{if(no===n)counts.value={}}
    finally{if(no===n)busy.value=false}
  },400)
},{immediate:true})
onBeforeUnmount(()=>{++no;clearTimeout(timer)})
</script>
