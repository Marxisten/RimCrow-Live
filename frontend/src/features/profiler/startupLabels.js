import { t } from '../../shared/i18n.js'

export function stageNames() {
  const refs=t('startup.refs','解析跨文件引用')
  const init=t('startup.init','初始化 Mod')
  const language=t('startup.language','加载语言数据')
  const defs=t('startup.defs','处理 Def 定义')
  const deferred=t('startup.deferred','执行延后任务')
  const patches=t('startup.apply','应用 XML 补丁')
  const xml=t('startup.xml','读取 Mod XML')
  const staticInit=t('startup.static','静态初始化')
  return {
    Initializing:t('startup.initial','准备加载'), LoadingModClasses:init, ModCtor:init,
    LoadModXml:xml, 'LoadModXML()':xml, CombineIntoUnifiedXml:t('startup.unify','合并 XML'),
    ErrorCheckPatches:t('startup.check','检查补丁'), ApplyPatches:patches,'ApplyPatches()':patches,
    ParseAndProcessXml:t('startup.parse','解析 XML'), XmlInheritanceResolve:t('startup.inherit','处理 XML 继承'),
    LoadingDefs:defs, CopyAllDefsToGlobalDatabases:defs, RebindDefOfsEarly:defs, RebindDefOfsFinal:defs,
    ResolveCrossReferencesBetweenNonImpliedDefsStage1:refs, ResolveCrossReferencesBetweenNonImpliedDefsStage2:refs,
    ResolveCrossReferencesBetweenImpliedDefs:refs, 'ResolveAllCrossReferences()':refs, ResolveReferences:refs,
    LoadLanguageMetadata:language, LoadLanguage:language, LegacyBackstoryTranslations:language,
    InjectSelectedLanguageDataEarly:language, InjectSelectedLanguageDataIntoGameData:language,
    GenerateImpliedDefs:t('startup.generate','生成隐式定义'), ErrorCheckAllDefs:t('startup.defCheck','检查定义'),
    ExecuteToExecuteWhenFinished:deferred, ExecuteToExecuteWhenFinished2:deferred,
    StaticConstructorOnStartupCallAll:staticInit,'StaticConstructorOnStartupUtilityReplacement.CallAll()':staticInit,
    AtlasBaking:t('startup.atlas','生成纹理图集'),GarbageCollection:t('startup.gc','回收内存'),
    Finished:t('startup.finished','完成加载'),
  }
}

export function changeLabels(){
  return {
    added:t('startup.added','新增'),removed:t('startup.removed','移除'),
    source:t('startup.switched','来源变化'),changed:t('startup.changed','文件变化'),
    moved:t('startup.moved','顺序变化'),
  }
}

export function issueText(issue) {
  if(issue.kind==='assembly')return t('startup.assembly','同名程序集')+' · '+issue.key
  if(issue.kind==='patch')return t('startup.patchError','补丁文件报错')
  return t('startup.xmlError','解析异常')+' · '+issue.key
}
