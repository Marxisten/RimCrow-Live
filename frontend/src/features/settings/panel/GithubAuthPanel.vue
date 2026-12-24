<template>
  <section class="modal-section space-y-3 p-4" data-github-auth>
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h4 class="flex items-center gap-2 text-sm font-bold text-text-main">
        <Github class="size-4" />{{ t('github.auth.title', 'GitHub 仓库订阅') }}
      </h4>
      <button type="button" class="flex items-center gap-1 text-xs font-bold text-accent-primary hover:underline"
        @click="appStore.openUrl('https://github.com/settings/personal-access-tokens/new?name=RimCrow&expires_in=90')">
        {{ t('github.auth.create', '申请只读 Token') }}<ExternalLink class="size-3.5" />
      </button>
    </div>
    <div class="flex flex-wrap items-end gap-3">
      <CommonSecretInput v-model="formData.github_token" class="min-w-44 flex-1"
        :label="t('github.auth.label', 'GitHub Token（可选）')" :secret-status="formData._secret_status?.['github.token']"
        secret-key="github.token" :preserved="preserved" hide-saved-value
        :placeholder="t('github.auth.placeholder', '留空使用网页和直链')" @preserve="$emit('preserve')" @clear="$emit('clear')" />
      <button type="button" data-github-check :disabled="busy || !hasToken || status.state === 'limited'" @click="check(true)"
        class="inline-flex h-10 items-center gap-1.5 rounded-lg border border-accent-primary/30 bg-accent-primary/10 px-3 text-xs font-bold text-accent-primary transition-colors hover:bg-accent-primary/20 disabled:opacity-50">
        <LoaderCircle v-if="busy" class="size-3.5 animate-spin" /><ShieldCheck v-else class="size-4" />
        {{ busy ? t('github.auth.wait', '检测中…') : t('github.auth.test', '检测认证与额度') }}
      </button>
    </div>
    <div class="space-y-2 rounded-lg border border-border-base/10 bg-bg-inset/40 px-3 py-2.5 text-xs" aria-live="polite">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <span class="inline-flex items-center gap-2 font-bold" :class="tone" data-github-state>
          <span class="size-2 rounded-full bg-current"></span>{{ message }}
          <span v-if="status.login" class="text-text-main">@{{ status.login }}</span>
        </span>
        <span class="text-text-dim">{{ status.mode === 'api' ? t('github.auth.api', 'API 优先') : t('github.auth.web', '网页和直链') }}</span>
      </div>
      <div v-if="status.remaining != null || retryTime" class="flex flex-wrap items-center justify-between gap-2 text-text-dim">
        <span v-if="status.remaining != null" data-github-quota>
          {{ t('github.auth.remaining', '剩余额度') }}
          <b class="ml-1 font-mono text-text-main">{{ status.remaining }} / {{ status.limit ?? '—' }}</b>
        </span>
        <span v-if="retryTime">{{ status.retry_at ? t('github.auth.resume', '预计恢复') : t('github.auth.reset', '额度重置') }} {{ retryTime }}</span>
      </div>
      <div v-if="status.remaining != null && status.limit" class="h-1 overflow-hidden rounded-full bg-bg-overlay/10">
        <div class="h-full rounded-full" :class="status.remaining < status.limit / 10 ? 'bg-accent-warn' : 'bg-accent-success'"
          :style="{ width: Math.min(100, Math.max(0, status.remaining / status.limit * 100)) + '%' }"></div>
      </div>
    </div>
    <p class="text-xs leading-relaxed text-text-dim">{{ t('github.auth.hint', '只需公开仓库只读权限。检测不会保存，点击“应用并保存配置”后加密存入系统凭据库。未配置、认证失败或限流时自动使用网页和直链。') }}</p>
  </section>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ExternalLink, Github, LoaderCircle, ShieldCheck } from 'lucide-vue-next'
import { useAppStore } from '../../../app/stores/appStore'
import CommonSecretInput from '../../../shared/components/input/CommonSecretInput.vue'
import { t } from '../../../shared/i18n.js'

const props = defineProps({ formData: { type: Object, required: true }, preserved: Boolean })
const emit=defineEmits(['preserve','clear','status'])
const appStore = useAppStore()
const status = ref({})
const busy = ref(false)
watch(status, value=>emit('status',{state:value.state, remaining:value.remaining,limit:value.limit,mode:value.mode}),{deep:true})
defineExpose({check})
const draft = computed(() => String(props.formData.github_token || '').trim())
const hasToken = computed(() => props.preserved || !!draft.value)
const message = computed(() => ({
  missing: t('github.auth.missing', '未配置 Token'),
  unchecked: t('github.auth.unchecked', '待检测'),
  ok: t('github.auth.ok', '已认证'),
  limited: t('github.auth.limited', '已限流，暂停 API 请求'),
  invalid: t('github.auth.invalid', 'Token 无效或已过期'),
  forbidden: t('github.auth.forbidden', 'GitHub 拒绝访问，请检查权限'),
  offline: t('github.auth.offline', '无法连接 GitHub API，请检查网络'),
})[status.value.state] || t('github.auth.unchecked', '待检测'))
const tone = computed(() => status.value.state === 'ok' ? 'text-accent-success'
  : ['invalid', 'forbidden', 'offline', 'limited'].includes(status.value.state) ? 'text-accent-warn' : 'text-text-dim')
const retryTime = computed(() => {
  const stamp = status.value.retry_at || status.value.reset_at
  return stamp ? new Date(stamp * 1000).toLocaleString(undefined, { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false }) : ''
})
let revision = 0
let timer
async function check(probe) {
  const id = ++revision
  clearTimeout(timer)
  busy.value = probe
  const input = { probe }
  if (!props.preserved) input.github_token = draft.value
  if (probe) {
    input.network = props.formData.network
    input._preserve_secret_keys = props.formData._preserve_secret_keys || []
  }
  try {
    const response = await window.pywebview.api.github_auth_status(input)
    if (id !== revision) return
    status.value = response?.data || { state: 'offline', mode: 'web' }
    const next = status.value.retry_at || status.value.reset_at
    if (next) {
      // 到期只刷新本地状态。再次访问仓库时才使用 API。
      timer = setTimeout(() => check(false), Math.max(1500, next * 1000 - Date.now() + 1000))
    }
  } catch {
    if (id === revision) status.value = { state: 'offline', mode: 'web' }
  } finally {
    if (id === revision) busy.value = false
  }
}
watch([draft, () => props.preserved, () => JSON.stringify(props.formData.network?.proxy)], () => {
  revision++
  clearTimeout(timer)
  busy.value = false
  status.value = hasToken.value ? { state: 'unchecked', mode: 'api' } : { state: 'missing', mode: 'web' }
  if (props.preserved) void check(false)
}, { immediate: true })
onBeforeUnmount(() => { revision++; clearTimeout(timer) })
</script>
