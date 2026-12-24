<template>
  <div class="my-1 text-xs">
    <button data-log-excerpt type="button" class="font-mono text-accent-primary hover:underline" :disabled="busy || !filename" @click.stop="toggle">
      #{{ line }} {{ reference ? ' · Ref '+reference : '' }} {{ busy?'…':open?'▴':'▾' }}
    </button>
    <div data-log-original v-if="open" class="mt-2 space-y-2">
      <div class="max-h-60 overflow-auto select-text rounded-lg bg-bg-deep p-2 font-mono whitespace-pre-wrap break-all" @mouseup="capture">
        <div v-for="[n,text] in result?.lines" :key="n" :class="n===result.line?'text-accent-warn':'text-text-soft'"><span class="select-none text-text-dim">{{ n }}  </span>{{ text }}</div>
        <p v-if="result?.truncated">{{ t('lab.long','上下文较长，仅显示节选') }}</p>
      </div>
      <button class="text-accent-primary" :disabled="!term" @click.stop="search">{{ t('lab.search','选中文字后搜索 Mod 文件') }} {{ term.slice(0,44) }}</button>
    </div>
  </div>
</template>
<script setup>
import { ref,watch } from 'vue'
import { t } from '../../shared/i18n'
import { checkResult } from '../../shared/lib/common'
import { useFileSearchStore } from '../file-search/fileSearchStore'
import { useProfileStore } from '../profiles/profileStore'
const props=defineProps({filename:String,line:[String,Number],reference:String,reportId:String})
const open=ref(false), busy=ref(false), result=ref(null),term=ref('')
const profile=useProfileStore()
let seq=0
watch(()=>[props.filename,props.reportId,props.reference,props.line,profile.currentProfileId],()=>{++seq;open.value=busy.value=false;result.value=null;term.value=''})
async function toggle(){
  if(open.value){open.value=false;return}
  const n=++seq
  busy.value=true
  try{
    const r=props.reportId
      ? await window.pywebview.api.diagnosis_reports(profile.currentProfileId,'context',{id:props.reportId,line:props.line})
      : await window.pywebview.api.diagnostics_lab(profile.currentProfileId,'context',{name:props.filename,line:props.line,ref:props.reference||''})
    if(n===seq && checkResult(r,t('lab.raw','查看日志原文'))){result.value=r.data;open.value=true}
  }finally{if(n===seq)busy.value=false}
}
function capture(){term.value=String(window.getSelection()||'').trim().slice(0,256)}
function search(){
  const files=useFileSearchStore()
  if(!term.value||files.isBusy)return
  files.form.query=term.value
  files.form.use_regex=false
  files.openWorkbench()
}
</script>
