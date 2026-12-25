import { ref, shallowRef, watch, onBeforeUnmount } from 'vue'
import { mergeWindow } from './metrics.js'
import { t } from '../../shared/i18n.js'

// Only the visible profiler polls. Stopping replay never pauses the user's Dubs.
export function useDubs(profile, visible) {
  const view = shallowRef(null), settings = ref({}), loading = ref(false), following = ref(true)
  const error = ref(''), notice = ref(''), editing = ref(false), seconds = ref(5)
  let timer, epoch = 0, setupKey = 0, alive = true

  async function configure(enabled = null) {
    const key = ++setupKey
    const id = profile.value
    if (!id) return
    editing.value = true
    notice.value = ''
    try {
      const res = await window.pywebview.api.mod_profiler_settings(id,enabled)
      if (key !== setupKey || !alive) return
      if (res?.status !== 'success') throw new Error()
      settings.value = res.data
      if (enabled !== null) notice.value = t('dubs.changed','设置已保存，下次启动游戏生效。')
    } catch {
      if (key === setupKey && alive) notice.value = t('dubs.setupError','接入设置不可用，请检查辅助模组和文件权限。')
    } finally {
      if (key === setupKey && alive) editing.value = false
    }
  }

  function pause() {
    epoch++
    clearTimeout(timer)
    loading.value = false
    following.value = false
  }

  async function read(session='',page='',until=0,live=false,incremental=false) {
    const key = ++epoch
    clearTimeout(timer)
    if (!visible.value || !profile.value || !alive) return
    following.value = live
    loading.value = true
    const previous = view.value
    const after = incremental ? previous?.window.at(-1) || 0 : 0
    try {
      const fetch = cursor => window.pywebview.api.mod_profiler_read(profile.value,session,until,seconds.value,page,cursor)
      let res = await fetch(after)
      if (key !== epoch || !alive) return
      if (res?.status !== 'success') throw new Error()
      let merged = mergeWindow(previous,res.data)
      if (after && merged.blocks.length !== merged.window.length) {
        res = await fetch(0)
        if (key !== epoch || !alive) return
        if (res?.status !== 'success') throw new Error()
        merged = res.data
      }
      view.value = merged
      error.value = ''
      return merged
    } catch {
      if (key === epoch && alive) error.value = t('dubs.readError','无法读取这段性能数据，片段可能已轮换。请重新跟随最新数据。')
    } finally {
      if (key === epoch && alive) {
        loading.value = false
        if (following.value && visible.value)
          timer = setTimeout(()=>read('','',0,true,true),error.value ? 3000 : 1100)
      }
    }
  }

  watch(profile,()=>{
    pause()
    setupKey++
    settings.value = {}
    view.value = null
    error.value = ''
    if (!visible.value) return
    configure()
    read('','',0,true)
  },{immediate:true})
  watch(visible,on=>{
    if (!on) pause()
    else if (!view.value) {
      configure()
      read('','',0,true)
    }
  })
  onBeforeUnmount(()=>{ alive = false; pause(); setupKey++ })
  return {view,settings,loading,following,error,notice,editing,seconds,configure,read,pause}
}
