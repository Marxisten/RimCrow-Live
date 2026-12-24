<template>
  <div class="flex flex-wrap items-center gap-2 px-3.5 py-3 text-xs" :data-precheck-dep="row.packageId || chosen?.packageId">
    <CornerDownRight class="size-4 shrink-0 text-text-disabled" />
    <input v-if="check.canInstall(row)" type="checkbox" :disabled="check.locked" :aria-label="title" :checked="check.marked(row)"
      @change="check.mark(row,$event.target.checked)">
    <input v-if="row.kind === 'toggle'" type="checkbox" class="size-3.5 accent-accent-primary" :aria-label="row.title"
      :checked="installed.isRootChecked(row.id)" :disabled="check.locked" @change="installed.toggleRoot(row.id,$event.target.checked)" />
    <div class="min-w-[12rem] flex-1">
      <div class="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span class="font-semibold text-text-main [overflow-wrap:anywhere]" :title="row.packageId">{{ title }}</span>
        <span class="text-[0.68rem]" :class="needsFiles ? 'text-accent-danger' : 'text-accent-warn'">
          {{ blocked || (needsFiles ? t('preflight.missing','未安装') : t('preflight.inactive','未启用')) }}
        </span>
        <span v-if="chosen?.versionInfo?.tone === 'success'" class="text-[0.68rem] text-accent-success">{{ t('preflight.supported','支持当前版本') }}</span>
        <span v-if="chosen?.versionInfo?.tone === 'danger'" class="text-[0.68rem] text-accent-warn">{{ t('dialog.missing_install.reason.version_mismatch','版本不符') }}</span>
      </div>
      <p v-if="guard?.removed" class="text-accent-warn text-xs mt-1" data-kept-inactive>{{ t('preflight.kept','你已停用此项，批量补齐会跳过。手动选择可重新启用。') }}</p>
      <p v-if="guard?.conflicts.length" class="text-accent-danger text-xs mt-1" data-precheck-conflicts>{{ t('preflight.blockers','重新启用将与以下 Mod 冲突') }} · {{guard.conflicts.map(id=>mods.displayModName(id)).join('、')}}</p>
      <div v-if="ownerCount > 1" class="mt-1 text-[0.68rem] text-text-dim">
        {{ t('preflight.shared','由 {count} 个 Mod 共用，只需处理一次',{count:ownerCount}) }}
      </div>
      <div v-else-if="row.severity !== 'danger' || nested"
        class="mt-1 text-[0.68rem] text-text-dim">{{ row.detail || row.reason }}</div>
      <select v-if="row.kind === 'choice'" :value="installed.getChoiceSelection(row.id)" :disabled="check.locked" :aria-label="row.title"
        class="mt-1.5 max-w-full rounded border border-border-base/10 bg-bg-inset px-2 py-1 text-text-soft"
        @change="installed.chooseRootOption(row.id,$event.target.value)">
        <option v-if="row.allowSkip" value="">{{ t('preflight.skip_choice','暂不启用') }}</option>
        <option v-for="item in row.options" :key="item.id" :value="item.id">{{ item.title }} · {{ item.detail }}</option>
      </select>
      <select v-if="row.choiceOptions?.length > 1" :value="chosen?.id" @change="check.choices[row.id]=$event.target.value" :disabled="check.locked || pending"
        :aria-label="title" class="mt-1.5 max-w-full rounded border border-border-base/10 bg-bg-inset px-2 py-1 text-text-soft">
        <option v-for="item in row.choiceOptions" :key="item.id" :value="item.id">{{ item.title }} · {{ item.label }} {{ item.source.workshopId }}</option>
      </select>
      <div v-if="blocked" class="mt-1 text-[0.68rem] text-text-dim">{{ t('preflight.protected','在侧栏确认恢复后，请重新检查。不会自动补订。') }}</div>
      <div v-else-if="row.kind === 'unknown'" class="mt-1 text-[0.68rem] text-text-dim">{{ t('preflight.no_source','未找到可靠的订阅来源') }}</div>
      <div v-else-if="progress === 'retry'" class="mt-1 text-[0.68rem] text-accent-warn">{{ t('preflight.not_found','尚未检测到安装文件，可重试或刷新库存。') }}</div>
    </div>
    <div class="ml-auto flex shrink-0 items-center gap-2">
      <button v-if="source" :title="t('preflight.source','打开来源页')" :aria-label="t('preflight.source','打开来源页')"
        class="p-1 text-text-dim hover:text-accent-primary" @click="app.openInstallSource(source)"><ExternalLink class="size-4" /></button>
      <button v-if="row.fromActiveList && needsFiles" :disabled="check.locked || pending"
        class="text-text-dim hover:text-accent-danger" @click="check.cleanup(row)">{{ t('preflight.remove','移除占位项') }}</button>
      <span v-if="pending" class="flex items-center gap-1 text-accent-primary">
        <LoaderCircle class="size-3.5 animate-spin" />{{ progress === 'pending' ? t('preflight.pending','等待下载') : t('preflight.scanning','等待库存刷新') }}
      </span>
      <template v-else-if="source && needsFiles && !blocked">
        <button v-if="source.kind==='workshop'" :disabled="check.locked" class="text-text-dim hover:text-text-main"
          @click="check.install(row,true)">SteamCMD</button>
        <button v-if="source.kind!=='url'" data-precheck-subscribe :disabled="check.locked"
          class="flex items-center gap-1 rounded-lg bg-accent-primary/15 px-3 py-1.5 font-semibold text-accent-primary hover:bg-accent-primary/25 disabled:opacity-40"
          @click="check.install(row)">
          <Download class="size-3.5" />{{ t('preflight.subscribe','订阅') }}
        </button>
      </template>
      <button v-else-if="!needsFiles" data-precheck-enable :disabled="check.locked || !chosen"
        class="flex items-center gap-1 rounded-lg bg-accent-success/15 px-3 py-1.5 font-semibold text-accent-success hover:bg-accent-success/25 disabled:opacity-40"
        @click="check.enable(row)">
        <Plus class="size-3.5" />{{ t('preflight.enable','启用') }}
      </button>
    </div>
  </div>
</template>
<script setup>
import { computed } from 'vue'
import { CornerDownRight, Download, ExternalLink, LoaderCircle, Plus } from 'lucide-vue-next'
import { t } from '../../shared/i18n.js'
import { useModStore } from '../mod/stores/modStore'
import { useAppStore } from '../../app/stores/appStore'
import { useSavePrecheckStore } from './savePrecheckStore'
import { useSupplementStore } from './supplementStore'

const props = defineProps({row:{type:Object,required:true}})
const check = useSavePrecheckStore()
const installed = useSupplementStore()
const app = useAppStore()
const mods = useModStore()
const chosen = computed(() => props.row.kind === 'missing' ? check.choice(props.row) : check.option(props.row))
const guard=computed(()=>installed.guardFor(props.row))
const source = computed(() => chosen.value?.source)
const title = computed(() => props.row.kind === 'missing' ? (chosen.value?.title || props.row.title) : props.row.title)
const ownerCount = computed(() => (props.row.rootOwners ?? props.row.owners ?? []).length)
const nested = computed(() => props.row.rootOwners && props.row.owners?.some(id => !props.row.rootOwners.includes(id)))
const blocked = computed(()=>check.protectedReason(props.row))
const needsFiles = computed(() => props.row.kind === 'unknown' || (props.row.kind === 'missing' && !mods.hasRealModById(chosen.value?.packageId)))
const progress = computed(() => check.progress[props.row.id])
const pending = computed(() => ['pending','scanning'].includes(progress.value))
</script>
