<template>
  <span :data-relation-state="enabled ? 'enabled' : 'inactive'"
    class="inline-flex shrink-0 items-center whitespace-nowrap rounded border px-1.5 py-0.5 text-[0.65rem] leading-tight font-medium"
    :class="enabled
      ? 'border-accent-success/30 bg-accent-success/10 text-accent-success'
      : 'border-accent-warn/30 bg-accent-warn/10 text-accent-warn'">
    {{ enabled ? t('ui.mod_details.relation.enabled', '已启用') : t('ui.mod_details.relation.not_enabled', '未启用') }}
  </span>
</template>

<script setup>
import { t } from '../../shared/i18n.js'

defineProps({ enabled: Boolean })
</script>
