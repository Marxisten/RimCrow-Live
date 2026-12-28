<template>
  <iframe v-if="documentHtml" ref="frame" sandbox="allow-scripts" allow="clipboard-write"
    class="absolute inset-0 z-10 h-full w-full border-0 bg-bg-deep"
    :title="t('ui.app.sleep.title', 'RimWorld 正在运行')" :srcdoc="documentHtml" />
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { t } from '../shared/i18n'

const props = defineProps({ initialView: String })
const frame = ref(null)
const documentHtml = ref('')
let generation = 0
let logNames = new Set()

// Keep the existing progress and log pages isolated from the manager. They
// can request only the six operations below, never an arbitrary WebView API.
async function open(view) {
  const request = ++generation
  const result = await window.pywebview.api.monitor_silent_page(view)
  if (request !== generation || result?.status !== 'success' || !result.data?.html) return
  logNames.clear()
  const bridge = `<script>
    const requests = new Map()
    let ticket = 0
    function invoke(method, file) {
      return new Promise((resolve, reject) => {
        requests.set(++ticket, {resolve, reject})
        parent.postMessage({channel:'rimcrow-idle', generation:${request}, ticket, method, file}, '*')
      })
    }
    addEventListener('message', ({source, data}) => {
      if (source !== parent || data?.channel !== 'rimcrow-idle' || data.generation !== ${request}) return
      const task = requests.get(data.ticket)
      if (!task) return
      requests.delete(data.ticket)
      data.error ? task.reject(new Error('idle')) : task.resolve(data.result)
    })
    window.pywebview = { api: {
      monitor_startup_progress: () => invoke('progress'),
      monitor_open_silent_home: () => invoke('home'),
      monitor_open_silent_logs: () => invoke('logs'),
      monitor_force_wake: () => invoke('wake'),
      get_log_files: () => invoke('files'),
      read_log_page: (_, file) => invoke('read', file),
    }}
  <\/script>`
  documentHtml.value = result.data.html.replace('<head>', () => '<head>' + bridge)
}

async function onRequest({ source, data }) {
  if (!source || source !== frame.value?.contentWindow || data?.channel !== 'rimcrow-idle' ||
      data.generation !== generation || !Number.isSafeInteger(data.ticket)) return
  const api = window.pywebview.api
  const reply = { channel: data.channel, ticket: data.ticket, generation }
  try {
    switch (data.method) {
      case 'home': case 'logs': await open(data.method); return
      case 'wake': await api.monitor_force_wake(); return
      case 'progress': reply.result = await api.monitor_startup_progress(); break
      case 'files':
        reply.result = await api.get_log_files('game', 'runtime')
        if (generation === data.generation) logNames = new Set((reply.result?.data || []).map(f => f.name))
        break
      case 'read':
        if (!logNames.has(data.file)) return
        reply.result = await api.read_log_page('game', data.file, 1, 500, 'runtime')
        break
      default: return
    }
  } catch {
    reply.error = true
  }
  if (source === frame.value?.contentWindow && data.generation === generation) source.postMessage(reply, '*')
}

onMounted(() => {
  window.addEventListener('message', onRequest)
  // The underlying wake button remains available if a page cannot be built.
  void open(props.initialView === 'logs' ? 'logs' : 'home').catch(() => {})
})
onBeforeUnmount(() => {
  generation++
  window.removeEventListener('message', onRequest)
})
</script>
