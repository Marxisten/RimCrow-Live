<template>
  <CommonModalShell show size="compact" :title="t('transfer.target','备份、分享和迁移')" @close="close">
    <div class="space-y-3 p-5 text-sm">
      <div class="text-text-dim">{{ t('transfer.current','来源环境') }} · {{ profile.currentProfile?.name }} · {{ mods.activeIds.length }} Mod</div>
      <div v-for="option in options" :key="option.id" class="rounded-xl border border-border-base/10 bg-bg-inset/60 p-3">
        <div class="flex items-center gap-3">
          <strong class="mr-auto">{{ option.name }}</strong><small>{{ format(option.size) }}</small>
          <button class="text-accent-primary" :disabled="app.isLoading" @click="go(option.id)">{{ t('transfer.next','继续选择') }} →</button>
        </div>
        <p class="mt-1 text-xs leading-relaxed text-text-dim">{{ option.help }}</p>
      </div>
      <p class="text-xs text-accent-warn">{{ t('transfer.hint','大小按所选清单元数据或已统计原文件估算。导出不改目标环境，接收时再选。分享前请核对授权和包内数据。') }}</p>
    </div>
  </CommonModalShell>
</template>
<script setup>
import {computed,ref,onMounted} from 'vue'
import CommonModalShell from '../../shared/components/modal/CommonModalShell.vue'
import {useAppStore} from '../../app/stores/appStore'
import {useModStore} from '../mod/stores/modStore'
import {useProfileStore} from '../profiles/profileStore'
import {t} from '../../shared/i18n'
import {isBuiltinManagedPackageId} from '../mod/lib/packageScope'
const app=useAppStore(),mods=useModStore(),profile=useProfileStore(),settingsSize=ref(0)
const emit=defineEmits(['order'])
const close=()=>{app.uiState.transferOptions=false}
const bytes=arr=>new TextEncoder().encode(JSON.stringify(arr)).length
const format=n=>!n?'—':n>1048576?'≈ '+(n/1048576).toFixed(1)+' MB':'≈ '+Math.ceil(n/1024)+' KB'
const eligible=computed(()=>mods.activeIds.filter(id=>!isBuiltinManagedPackageId(id)&&mods.hasRealModById(id)))
const options=computed(()=>[
  {id:'list',name:t('transfer.order','只分享顺序'),size:bytes(mods.activeIds),help:t('transfer.ids','RML 清单，保留加载来源，不附带实体、设置和存档。')},
  {id:'rec',name:t('transfer.rec','发送推荐清单'),size:bytes(eligible.value.map(id=>[id,mods.displayModName(id)])),help:t('transfer.links','发送所选模组的名称、工坊信息等，不附带 Mod 文件。')},
  {id:'mod',name:t('transfer.mods','连 Mod 文件一起带走'),size:eligible.value.reduce((n,id)=>n+Number(mods.takeModById(id)?.file_size||0),0),help:t('transfer.physical','仅选择已安装的非官方启用项。在下一页检查附加依赖和语言包。')},
  {id:'settings',name:t('transfer.settings','备份管理器设置'),size:settingsSize.value,help:t('transfer.private','仅估算配置文件。下一步选择资料模块，包含个人数据时仅供自己迁移。')},
])
function go(key){
  close()
  if(key==='list')emit('order')
  else if(key==='rec')app.openRecommendationExportDialog({modIds:eligible.value})
  else if(key==='mod')app.openCustomModExportDialog({modIds:eligible.value})
  else {app.uiState.backupSettings=true;app.openSettingsPanel('data')}
}
onMounted(async()=>{settingsSize.value=(await window.pywebview.api.live_build_info())?.data?.settings_size||0})
</script>
