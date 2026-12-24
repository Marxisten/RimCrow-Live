<template>
  <div class="ml-5 border-l border-accent-primary/30 pl-2" @mousedown.stop @click.stop @dblclick.stop @contextmenu.stop>
    <div v-for="item in row.mod.local_versions" :key="item.id" :data-local-version="item.id"
      class="flex items-center gap-1.5 text-xs text-text-soft" :style="{ height: height + 'px' }">
      <span class="shrink-0 font-semibold" :title="item.name">{{ item.version }}</span>
      <span class="min-w-0 flex-1 truncate text-text-dim" :title="item.name + ' · ' + item.id">
        {{ new Date(item.modified).toLocaleString(getCurrentLocale(), { dateStyle: 'short', timeStyle: 'short' }) }}
        <span class="font-mono">· {{ item.id.slice(0, 7) }}</span>
      </span>
      <span v-if="item.current" class="text-accent-success">
        {{ row.locked ? t('ui.mod_details.relation.enabled', '已启用') : t('ui.local_versions.current', '当前') }}
      </span>
      <button v-if="!row.locked" type="button" :disabled="disabled || item.disabled"
        class="shrink-0 rounded border border-accent-primary/30 bg-accent-primary/10 px-1.5 py-0.5 text-accent-primary hover:bg-accent-primary/20 disabled:opacity-40"
        @click.stop="$emit('enable', item)">
        {{ t('ui.local_versions.enable', '启用') }}
      </button>
    </div>
  </div>
</template>
<script setup>
import { getCurrentLocale, t } from '../../../shared/i18n.js'
defineProps({ row: { type: Object, required: true }, disabled: Boolean, height: Number })
defineEmits(['enable'])
</script>
