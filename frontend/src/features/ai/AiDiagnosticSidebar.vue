<template>
  <AiAssistantPanel ref="panel" :model-value="modelValue" :assistant-id="assistantId" :title="panelTitle"
    @graph="(msg,focus)=>emit('graph', msg, focus)"
    owner-type="log_viewer" :owner-key="ownerKey" :empty-title="t('ai.diagnostic.empty_title', '需要排错帮助吗？')"
    :empty-description="t('ai.diagnostic.scope', '勾选日志可限定分析范围。未勾选时，发送当前文件的日志摘要。')"
    :input-placeholder="t('ai.diagnostic.input_placeholder', '输入其它要求或直接点击右下角发送分析...')"
    :footer-hint="t('ai.diagnostic.footer_hint', '深度思考通常会增加时延与 token 消耗，但对复杂排错更稳。')"
    :session-meta="{ sourceType, filename }"
    :request-payload="{ log_source_type: sourceType, filename }"
    :auto-start-request="autoStartRequest"
    @update:modelValue="(value) => emit('update:modelValue', value)"
  >
    <template #composer-context="{ attachments }">
      <div class="mx-3 mt-2 truncate text-xs text-text-dim" data-log-scope>
        {{ filename || t('ai.diagnostic.no_file', '请选择日志文件') }}
        <span v-if="filename && !attachments.length" class="ml-2 text-accent-tip">{{ t('ai.diagnostic.file_summary', '将发送当前文件摘要') }}</span>
      </div>
    </template>
  </AiAssistantPanel>
</template>

<script setup>
import { computed, ref } from 'vue'
import AiAssistantPanel from './AiAssistantPanel.vue'
import { t } from '../../shared/i18n.js'

// -----------------------------------------------------------------
// Props / Emits
// -----------------------------------------------------------------
const props = defineProps({
  modelValue: { type: Boolean, default: false },
  assistantId: { type: String, required: true },
  autoStartRequest: { type: Object, default: null },
  sourceType: { type: String, default: 'game' },
  filename: { type: String, default: '' },
})

const emit = defineEmits(['update:modelValue','graph'])
const panel=ref(null)
defineExpose({quoteLog:text=>panel.value?.quoteLog(text)})

// -----------------------------------------------------------------
// 计算属性 (Computed)
// -----------------------------------------------------------------
// 同一日志文件应该稳定绑定到同一会话键，避免切换侧栏显隐时丢上下文。
const ownerKey = computed(() => `log:${props.sourceType}:${props.filename || '__no_file__'}`)
const panelTitle = computed(() => props.sourceType === 'app' ? t('ai.diagnostic.app_log_title', '软件日志分析') : t('ai.diagnostic.game_log_title', '游戏日志分析'))
</script>
