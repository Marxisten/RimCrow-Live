import {t} from '../../shared/i18n.js'

export const effects=()=>({
  load:t('graph.load','游戏或地图加载受阻'),
  startup:t('graph.startup','启动失败后重试'),
  fatal_exit:t('graph.exit','本次游戏已崩溃退出'),
  recovery_failed:t('graph.gaveUp','重置后仍然启动失败'),
  recipe:t('graph.recipe','配方缺少必要定义'),
  map:t('graph.map','地图加载失败'),
  save:t('graph.save','存档读取失败'),
  crash:t('graph.crash','崩溃或卡死'),
  play:t('graph.play','核心玩法异常'),
  feature:t('graph.feature','局部功能异常'),
  visual:t('graph.visual','图标或贴图异常'),
  rules:t('graph.rules','疑似功能冲突'),
  unknown:t('graph.unknown','待核对'),
})
export const blockers=()=>({
  stale:t('graph.stale','正式清单有变化，请重新分析'),
  historical:t('graph.historical','历史报告缺少当时的 Mod 来源，需重新分析'),
  inventory:t('graph.inventory','未能核对库存，暂时保留'),
  unverified:t('graph.readOnly','证据未归档，仅显示线索'),
  inactive:t('graph.inactive','当前未启用'),
  duplicate:t('graph.duplicate','同包名对应多份文件'),
  linked:t('diag.linked','联动组需要保留'),
  missing:t('graph.missing','本地文件不可用'),
  protected:t('graph.protected','本体、官方扩展或受保护项'),
  changed:t('graph.changed','文件或来源已变化，请重新分析'),
  dependency:t('graph.dependency','其他启用项仍需这个前置'),
  keep:t('graph.keep','AI 建议保留'),
  review:t('graph.review','AI 建议先核实'),
  reference:t('graph.reference','只有关联线索'),
  unknown:t('graph.inconclusive','证据不足'),
  order:t('graph.order','优先检查加载顺序'),
  ignored:t('graph.ignored','冲突已降为警告'),
  recovery:t('graph.recovery','重试阶段的现象'),
})
export const adviceLabels=()=>({
  pause:t('graph.pause','试停'),keep:t('graph.retain','保留'),check:t('graph.check','复核'),
})
