<template>
  <section v-if="value" class="mt-5 w-full max-w-md space-y-2 rounded-xl border border-accent-primary/20 bg-accent-primary/5 p-4 text-left text-sm">
    <div class="flex justify-between gap-4 font-bold text-accent-primary">
      <span class="truncate">{{ value.title }}</span><b class="font-mono">{{ value.clock }}</b>
    </div>
    <div v-for="(row,index) in value.leaders" :key="index" class="flex justify-between gap-4">
      <span class="truncate" :title="row.name">{{ row.name }}</span><b class="shrink-0 font-mono">{{ row.time }}</b>
    </div>
  </section>
</template>

<script setup>
import { onBeforeUnmount, onMounted, shallowRef } from 'vue'

const value = shallowRef(null)
let stopped = false
let handle
async function tick() {
  try { value.value = await window.pywebview?.api?.monitor_startup_progress?.() }
  catch { value.value = null }
  if (!stopped && value.value?.state !== 'ready') handle = setTimeout(tick, 3000)
}
onMounted(tick)
onBeforeUnmount(() => { stopped = true; clearTimeout(handle) })
</script>
