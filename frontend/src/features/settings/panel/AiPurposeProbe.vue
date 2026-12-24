<template>
  <section class="my-3 rounded-2xl bg-bg-inset/50 p-4 border border-border-base/10 text-xs space-y-3">
    <div class="flex gap-3 items-center justify-between">
      <strong class="text-sm">{{ t('probe.title','按用途检查模型') }}</strong>
      <button class="text-accent-primary" :disabled="busy" @click="local">{{ t('probe.local','本地检查（免费）') }}</button>
    </div>
    <p class="text-text-dim">{{ t('probe.note','使用当前表单模型和已保存的网络及调试设置。本地检查不会请求模型。每次点样本测试会发送一份模拟内容，可能计费，不读取真实日志。') }}</p>
    <div v-for="x in choices" :key="x.id" class="flex flex-wrap gap-3 items-center border-t border-border-base/10 pt-2">
      <b class="w-20">{{ x.name }}</b>
      <div class="flex-1 min-w-0 break-words">
        <span v-if="results[x.id]?.model">{{ results[x.id].model }} · {{ routes[results[x.id].route] }}　</span>
        <span :class="!results[x.id]?'text-text-dim':results[x.id].ok?'text-accent-success':'text-accent-warn'">{{describe(results[x.id])}}</span>
      </div>
      <button v-if="results[x.id]?.reason==='debug'" class="text-accent-primary" @click="app.uiState.settingsTab='dev'">{{ t('probe.debugGo','调试设置') }}</button>
      <button v-else-if="results[x.id] && !results[x.id].ok" class="text-accent-primary" @click="troubleshoot(results[x.id])">{{ t('probe.go','相关设置') }}</button>
      <button class="text-accent-special border border-accent-special/30 rounded-lg py-1.5 px-3 disabled:opacity-45" :disabled="!!busy || !results[x.id]?.ready" @click="perform(x.id)">
        {{ busy===x.id?t('probe.running','检查中…'):t('probe.paid','样本测试 · 可能计费') }}
      </button>
    </div>
  </section>
</template>
<script setup>
import {ref, computed, watch, onUnmounted} from 'vue'
import {useAppStore} from '../../../app/stores/appStore'
import {t} from '../../../shared/i18n'
import {toUserMessage} from '../../../shared/lib/common'
const props=defineProps({config:Object})
const app=useAppStore(), busy=ref(''), results=ref({})
const choices=computed(()=>[{id:'brief',name:t('probe.brief','Mod 简介')},{id:'game',name:t('probe.game','游戏日志')},{id:'app',name:t('probe.app','系统日志')}])
const routes=computed(()=>({direct:t('probe.direct','直连'),environment:t('probe.env','沿用环境'),proxy:t('probe.proxy','经代理')}))
function describe(r){
  if(!r) return t('probe.pending','未检查')
  if(r.ok) return !r.sent ? (r.context?t('probe.bound','模拟附件已就绪'):t('probe.ready','配置已就绪')) :
    (r.received?t('probe.received','已核对模拟日志标识及行号'):t('probe.parsed','翻译和冲突字段校验通过'))
  const reasons={
    debug:t('probe.debug','需先开启并保存 Debug 模式'),endpoint:t('probe.endpoint','地址或协议已改动，请先确认新服务的密钥'),
    config:t('probe.config','检查模型、协议和地址'),auth:t('probe.auth','认证失败'),quota:t('probe.quota','额度不足'),
    forbidden:t('probe.forbidden','无访问权限'),rate_limit:t('probe.rate','请求限流'),length:t('probe.length','输出截断或预算不足'),
    model:t('probe.model','模型不可用'),context:t('probe.ctx','未能核对日志标识和行号'),classification:t('probe.class','未识别明确冲突'),
    network:t('probe.network','网络连接失败'),timeout:t('probe.timeout','请求超时'),service:t('probe.service','服务端异常'),
    format:t('probe.format','译文或关系数组不完整'),invalid:t('probe.invalid','响应为空或格式不正确')}
  return r.message || reasons[r.reason] || t('probe.fail','未得到有效结果')
}
function troubleshoot(r){
  if(['timeout','network','connection'].includes(r.reason)) app.uiState.settingsTab='network'
  else document.querySelector('[data-tour="settings-ai-section"]')?.scrollIntoView({block:'start'})
}
let revision=0
async function run(id,invoke,key) {
  const api=window.pywebview?.api
  if(!api?.ai_probe_purpose) return
  const cfg={...props.config}
  try{
    const res=await api.ai_probe_purpose(id,cfg,invoke)
    if(key!==revision) return
    const reply=res?.status==='success'?res.data:{ok:false,message:toUserMessage(res,t('probe.fail','未得到有效结果'))}
    results.value[id]={...reply,ready:!!(reply?.ok || reply?.sent)}
  }catch{if(key===revision) results.value[id]={ok:false,reason:'network',ready:invoke}}
}
async function local(){
  if(busy.value) return
  const key=++revision
  busy.value='checking'
  await Promise.all(choices.value.map(x=>run(x.id,false,key)))
  if(key===revision) busy.value=''
}
async function perform(id){
  if(busy.value||!results.value[id]?.ready) return
  busy.value=id
  await run(id,true,revision)
  busy.value=''
}
let timer
watch(()=>props.config,()=>{
  revision++
  results.value={}
  if(busy.value==='checking')busy.value=''
  clearTimeout(timer)
  timer=setTimeout(local,400)
},{deep:true,immediate:true})
onUnmounted(()=>{revision++;clearTimeout(timer)})
</script>
