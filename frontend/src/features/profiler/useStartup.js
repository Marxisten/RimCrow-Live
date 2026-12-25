import { computed, ref, shallowRef, onBeforeUnmount, watch } from 'vue'
import { t } from '../../shared/i18n.js'

export function useStartup(props, initialSession='') {
  const status=shallowRef({}), view=shallowRef(null), advice=shallowRef(null)
  const reading=ref(false), editing=ref(false), analyzing=ref(false)
  const message=ref(''), error=ref(''), aiError=ref(''), setupError=ref('')
  const visible=computed(()=>props.visible && props.profile)
  let clock, version=0, seq=0, readId=0, aiId=0
  const api=()=>window.pywebview.api
  function resetAdvice(){
    ++aiId
    advice.value=null
    aiError.value=''
    analyzing.value=false
  }

  async function load(session='',baseline=''){
    const id=++readId
    reading.value=true
    error.value=''
    resetAdvice()
    try {
      const res=await api().startup_profiler_read(props.profile,session,baseline)
      if(id!==readId) return
      if(res?.status!=='success')throw new Error()
      view.value=res.data
    }catch{
      if(id===readId)error.value=t('startup.readError','启动记录不可用，请刷新重试。')
    }finally{ if(id===readId)reading.value=false }
  }

  async function state(enabled=null) {
    clearTimeout(clock)
    const id=++seq, generation=version
    if(!visible.value)return
    if(enabled!==null) {
      editing.value=true
      message.value=''
    }
    try{
      const res=await api().startup_profiler_state(props.profile,enabled)
      if(id!==seq)return
      if(res?.status!=='success')throw new Error()
      const prior=status.value, next=res.data
      status.value=next
      setupError.value=''
      if(enabled!==null && !next.pending)message.value=t('startup.saved','已保存，下次启动游戏生效。')
      if(prior.report!==undefined && prior.report!==next.report && !reading.value) {
        if(!view.value?.current || view.value.current.id===view.value.history[0].id) load()
        else message.value=t('startup.available','有新的启动报告，点击刷新查看。')
      }
    }catch{
      if(id===seq)setupError.value=t('startup.setupError','无法读取或更改 Loading Progress 设置，请检查文件权限。')
    }finally{
      if(id===seq && version===generation && visible.value) {
        editing.value=false
        clock=setTimeout(()=>state(),status.value.running?2500:8000)
      }
    }
  }

  async function analyze() {
    const snap=view.value
    if(!snap?.current || analyzing.value || reading.value)return
    const job=++aiId
    aiError.value=''
    analyzing.value=true
    try{
      const res=await api().startup_profiler_analyze(props.profile,snap.current.id,snap.previous?.id||'')
      if(job!==aiId)return
      if(res?.status!=='success')throw new Error()
      advice.value=res.data
    }catch{
      if(job===aiId)aiError.value=t('startup.aiError','无法分析，请检查当前模型设置。')
    }finally{if(job===aiId)analyzing.value=false}
  }

  function stop(){
    clearTimeout(clock)
    version++
    seq++
    editing.value=false
  }
  watch(()=>props.profile,()=>{
    ++readId
    stop()
    resetAdvice()
    status.value={}
    view.value=null
    message.value=setupError.value=error.value=''
    reading.value=false
  })
  watch(visible,active=>{
    stop()
    if(!active)return
    state()
    if(!view.value&&!reading.value){
      load(initialSession)
      initialSession=''
    }
  },{immediate:true})
  onBeforeUnmount(()=>{stop();++readId;++aiId})
  return {view,status,load,state,analyze,advice,reading,editing,analyzing,error,aiError,message,setupError}
}
