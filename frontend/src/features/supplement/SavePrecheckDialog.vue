<template>
  <CommonModalShell :show="check.isVisible" :z-index="9997" size="custom" accent="primary"
    panel-class="overflow-clip! w-[57rem]! h-auto! top-0! max-w-[94vw]! max-h-[88vh]!" content-class="flex flex-col flex-initial!"
    :title="check.manual ? t('quiet.title','集中处理缺少依赖的 Mod') : t('preflight.title','{action}前检查 Mod 依赖',{action:check.action})"
    :description="t('preflight.help','按已启用的 Mod 分组。停用会保留订阅，补订完成后可在这里启用。')"
    @close="check.cancel">
    <template #icon><ListTree class="size-5" /></template>
    <div v-if="check.required.length" class="flex shrink-0 flex-wrap items-center gap-3 px-5 pt-4 pb-2 text-xs text-text-dim">
      <span class="font-semibold text-text-main">{{ t('preflight.count','{count} 项必要依赖',{count:check.required.length}) }}</span>
      <span v-if="inactive" class="text-accent-warn">{{ t('preflight.disabled_count','{count} 项未启用',{count:inactive}) }}</span>
      <span v-if="check.required.length > inactive" class="text-accent-danger">{{ t('preflight.missing_count','{count} 项缺失',{count:check.required.length-inactive}) }}</span>
      <div v-if="installed.totalCount" class="ml-auto flex gap-3">
        <button :disabled="check.locked" @click="installed.selectAll()" class="hover:text-text-main">{{ t('common.action.select_all','全选') }}</button>
        <button :disabled="check.locked" @click="installed.selectRequiredOnly()" class="hover:text-text-main">{{ t('dialog.supplement.select_required_only','仅选必要') }}</button>
        <button :disabled="check.locked" @click="installed.clearSelection()" class="hover:text-text-main">{{ t('preflight.clear','取消选择') }}</button>
      </div>
    </div>
    <p v-if="hasGuarded" class="mx-5 mb-3 text-xs text-accent-warn leading-relaxed">
      {{ t('preflight.keep_info','已停用或存在冲突的依赖不会自动勾选。可在这里停用依赖它的 Mod，或按当前清单继续。缺少必要依赖可能导致游戏报错。') }}
    </p>
    <div v-if="check.eligible.length" class="mx-5 mb-2 rounded-lg flex flex-wrap gap-2 items-center bg-bg-inset/50 px-3 py-2 text-xs">
      <label class="flex items-center gap-2 mr-auto">
        <input data-select-owners type="checkbox" :disabled="check.locked" :checked="check.markedGroups.length===check.eligible.length"
          :indeterminate="!!check.markedGroups.length && check.markedGroups.length<check.eligible.length" @change="check.selectOwners($event.target.checked)" />
        {{ t('quiet.owners','选择受影响的 Mod · {n} / {total}',{n:check.markedGroups.length,total:check.eligible.length}) }}
      </label>
      <button data-disable-selected :disabled="check.locked || !check.markedGroups.length" class="rounded-lg font-bold text-accent-danger px-2 py-1.5 bg-accent-danger/10 disabled:opacity-40"
        @click="check.disableSelected">{{ t('quiet.disable','停用所选 Mod') }}</button>
      <button v-if="mods.canUndoListHistory && mods.listHistoryUndoStack.at(-1)?.type==='change-active-disable'" :disabled="check.locked" @click="mods.undoListHistory()" class="text-accent-primary">
        {{ t('quiet.undo','撤销上次停用') }}
      </button>
    </div>
    <div v-if="check.available.length" class="mx-5 mb-2 flex flex-wrap items-center gap-3 rounded-lg bg-accent-primary/5 px-3 py-2 text-xs">
      <label class="mr-auto flex items-center gap-2 text-text-soft">
        <input type="checkbox" data-missing-all :disabled="check.locked" :checked="check.picked.length===check.available.length"
          :indeterminate="!!check.picked.length && check.picked.length<check.available.length" @change="check.selectMissing($event.target.checked)">
        {{ t('preflight.batch_count','可补齐 {n} 项，已选 {m} 项',{n:check.available.length,m:check.picked.length}) }}
      </label>
      <button :disabled="!check.picked.length || check.locked" class="text-text-soft disabled:opacity-40" @click="check.installSelected(true)">
        {{ t('preflight.batch_download','下载所选') }}
      </button>
      <button data-batch-subscribe :disabled="!check.picked.length || check.locked" class="rounded-lg bg-accent-primary/15 px-3 py-1.5 font-bold text-accent-primary disabled:opacity-40"
        @click="check.installSelected()">{{ t('preflight.batch_subscribe','订阅所选') }}</button>
    </div>
    <div class="min-h-0 space-y-3 overflow-y-auto px-5 pb-4 pt-2 custom-scrollbar">
      <section v-for="group in check.groups" :key="group.pid" :data-precheck-owner="group.pid"
        class="overflow-hidden rounded-xl border border-border-base/10 bg-bg-inset/60">
        <div class="flex items-center gap-2.5 bg-bg-overlay/5 px-3.5 py-2.5">
          <input v-if="check.canStop(group)" type="checkbox" class="shrink-0" :disabled="check.locked" :aria-label="group.name"
            v-model="check.markedOwners" :value="group.token">
          <span v-if="group.index" class="shrink-0 rounded bg-accent-success/10 px-2 py-1 font-mono text-xs text-accent-success">#{{ group.index }}</span>
          <h3 class="min-w-0 text-sm font-bold text-text-main [overflow-wrap:anywhere]" :title="group.token">{{ group.name }}</h3>
          <span v-if="group.token" class="shrink-0 text-[0.69rem] text-accent-success">{{ t('preflight.active','已启用') }}</span>
          <button v-if="check.canStop(group)" :disabled="check.locked" data-precheck-disable
            class="ml-auto flex shrink-0 items-center gap-1 rounded-lg border border-accent-danger/25 px-2 py-1 text-xs text-accent-danger hover:bg-accent-danger/10 disabled:opacity-50"
            @click="check.disable(group)">
            <CircleSlash2 class="size-3.5" />{{ t('preflight.disable','停用当前 Mod') }}
          </button>
        </div>
        <div class="divide-y divide-border-base/5 pl-3">
          <SavePrecheckRow v-for="row in group.rows" :key="row.id" :row="row" />
        </div>
      </section>
      <div v-if="!check.required.length && !check.warning" class="flex items-center justify-center gap-2 py-6 text-sm font-bold text-accent-success">
        <CircleCheck class="size-5" />{{ t('preflight.ready','必要依赖已处理完毕') }}
      </div>
      <details v-if="check.optional.length" class="rounded-xl border border-border-base/10 bg-bg-inset/40 px-3">
        <summary class="cursor-pointer py-2.5 text-xs text-text-dim">{{ t('preflight.suggestions','其他建议 · {count}',{count:check.optional.length}) }}</summary>
        <SavePrecheckRow v-for="row in check.optional" :key="row.id" :row="row" />
      </details>
    </div>
    <div v-if="check.warning" class="px-5 pb-3 text-xs text-accent-warn" role="alert">
      {{ check.warning }}
      <button class="ml-2 underline" :disabled="check.locked" @click="check.refresh()">{{ t('preflight.retry','重新检查') }}</button>
    </div>
    <template #footer>
      <div class="flex flex-wrap items-center gap-2 text-xs">
        <button data-precheck-cancel class="rounded-lg px-3 py-2 text-text-dim hover:bg-bg-overlay/10" :disabled="check.busy" @click="check.cancel">
          {{ check.manual ? t('common.action.close','关闭') : t('dialog.supplement.cancel_action','取消{action}',{action:check.action}) }}
        </button>
        <button v-if="check.required.some(row => ['missing','unknown'].includes(row.kind))" :disabled="check.locked"
          class="flex items-center gap-1 rounded-lg px-2 py-1.5 text-text-dim hover:text-accent-primary disabled:opacity-50"
          @click="app.requestModScan({preserveListState:true,forceCoreRefresh:true})">
          <RefreshCw class="size-3.5" :class="{'animate-spin':app.isScanRunning}" />{{ t('preflight.refresh','刷新库存') }}
        </button>
        <span class="mr-auto" />
        <LoaderCircle v-if="check.checking || check.busy" class="size-4 animate-spin text-accent-primary" />
        <button v-if="!check.manual && check.required.length" class="rounded-lg border border-border-base/10 px-3 py-2 disabled:opacity-50"
          :class="installed.selectedCount ? 'text-text-soft hover:bg-bg-overlay/5' : 'bg-accent-primary text-on-accent-primary font-bold hover:brightness-110'"
          :disabled="check.locked" data-keep-current @click="check.skip">{{ t('preflight.as_is','按当前清单{action}（不补齐）',{action:check.action}) }}</button>
        <button v-if="installed.selectedCount || (!check.manual && !check.required.length)" data-precheck-confirm :disabled="check.locked"
          class="rounded-lg bg-accent-primary px-4 py-2 font-bold text-on-accent-primary hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-40"
          @click="check.confirm">
          {{ installed.selectedCount ? t('preflight.apply','启用所选 {count} 项并继续',{count:installed.selectedCount}) : t('preflight.continue','继续{action}',{action:check.action}) }}
        </button>
      </div>
    </template>
  </CommonModalShell>
</template>

<script setup>
import { computed } from 'vue'
import { CircleCheck, CircleSlash2, ListTree, LoaderCircle, RefreshCw } from 'lucide-vue-next'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import { t } from '../../shared/i18n.js'
import SavePrecheckRow from './SavePrecheckRow.vue'
import { useModStore } from '../mod/stores/modStore'
import { useAppStore } from '../../app/stores/appStore'
import { useSavePrecheckStore } from './savePrecheckStore'
import { useSupplementStore } from './supplementStore'

const app = useAppStore()
const mods = useModStore()
const installed = useSupplementStore()
const check = useSavePrecheckStore()
const inactive = computed(() => check.required.filter(r => ['toggle','choice'].includes(r.kind)).length)
const hasGuarded=computed(()=>check.required.some(row=>installed.guardFor(row)))
</script>
