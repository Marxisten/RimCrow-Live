# RimCrow Live

**RimWorld 模组管理器 · Live46 · Windows x64**　[English](./README_EN.md)

[下载 Live46 EXE](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live46/RimCrow-Live46.exe) · [SHA-256 校验文件](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live46/RimCrow-Live46.check.json) · [全部版本](https://github.com/Marxisten/RimCrow-Live/releases) · [使用手册](./doc/RimCrow-Live-Windows.md)

RimCrow Live 用来管理大型 Mod 清单。你可以在本地版和工坊版之间切换，保存不同环境的加载顺序，再用上一次启动的日志排查冲突、闪退和卡顿。

**[Live46 只补缺少的本地副本](./doc/RimCrow-Live46.md)**。全选后按 **Ctrl+Alt+M**，已有副本和锁定项都会跳过。启动时先显示列表，再读取缓存的 AI 简介和版本历史。退出游戏后保留原来的选中项、筛选和滚动位置。

## 功能截图

主界面、启动耗时和运行性能取自 Live38。其余功能沿用 Live36 截图。所有截图均使用演示数据。点击图片可查看大图，或[跳到首次使用步骤](#第一次使用)。

[![启用列表右侧显示逐 Mod 启动耗时，左侧显示所选 Mod 的用时变化](./doc/assets/live38/zh/main.png)](./doc/assets/live38/zh/main.png)

**清单与依赖**　「极光边境」本次加载用了 3 分 57 秒。点击右侧的时间可以查看阶段明细。红色名称标出同时启用且有明确冲突的 Mod。

| **启动耗时**<br>对照两轮清单，查看加载阶段和单个 Mod 的耗时曲线。 | **运行性能**<br>锁定一次点击后的尖峰，查看当前 Dubs 页里各 Mod 的耗时。 |
| --- | --- |
| [![极光边境的 XML 补丁、静态初始化及启动耗时历史](./doc/assets/live38/zh/startup.png)](./doc/assets/live38/zh/startup.png) | [![选中点击后的 92.54 毫秒峰值，查看建造菜单扩展的调用](./doc/assets/live38/zh/runtime.png)](./doc/assets/live38/zh/runtime.png) |
| **库存枢纽**<br>并排比较工坊、管理器和游戏本地的副本。 | **合集订阅**<br>本例 10 项中缺 2 项，可单独补齐。 |
| [![三栏库存对照同一模组的来源和更新状态](./doc/assets/live36/zh/inventory.png)](./doc/assets/live36/zh/inventory.png) | [![极光边境合集中的已安装项目与两项缺失内容](./doc/assets/live36/zh/collections.png)](./doc/assets/live36/zh/collections.png) |
| **切换来源**<br>批量互换本地版和工坊版，保留加载位置。 | **保存前检查**<br>按 Mod 查看依赖，区分未启用和未安装。 |
| [![多选后按原位置切换八个模组的来源](./doc/assets/live36/zh/sources.png)](./doc/assets/live36/zh/sources.png) | [![北境商路和边境定居点共享一个未启用的依赖](./doc/assets/live36/zh/precheck.png)](./doc/assets/live36/zh/precheck.png) |
| **排查图谱**<br>找出多条报错涉及的同一个 Mod，查看最小停用方案。 | **卡顿回看**<br>选中 357 ms 峰值，对照当时点击的物品和前后日志。 |
| [![极光边境同时出现在地图生成和建造菜单两条报错中](./doc/assets/live36/zh/graph.png)](./doc/assets/live36/zh/graph.png) | [![点击冰川岩时的帧间隔峰值和附近的贴图与内存日志](./doc/assets/live36/zh/performance.png)](./doc/assets/live36/zh/performance.png) |

## 第一次使用

1. 下载 `RimCrow-Live46.exe`，放到有写入权限的固定目录。桌面模式需要 Microsoft Edge WebView2 Runtime。
2. 打开 RimCrow，确认 RimWorld 游戏目录、用户数据目录和 Steam 创意工坊目录，点击「扫描」。
3. 调整启用列表，按 **Ctrl+S** 保存当前环境的清单。默认环境的清单在 `backups/RimCrow_Active.rml`。
4. 用 RimCrow 的「启动游戏」完成依赖检查和同步。直接从 Steam 启动会沿用游戏现有的配置。

**从旧版升级**　保存清单并退出旧版，备份原目录后把新 EXE 放进同一目录。保留已有的 `data`、`backups`、`mods`、`tools` 和 `toolmods`。新版和旧版分别存放时，会读取各自目录里的数据。

**校验下载**　主界面顶部应显示 Live46。设置里的「关于」仍读取 Live40 的校验文件，可能显示旧版本号和空白校验结果。请在下载目录运行以下命令，对照[发布页](https://github.com/Marxisten/RimCrow-Live/releases/tag/v0.24.19-live46)给出的 SHA-256 或校验文件里 `RimCrow-Live46.exe` 对应的值。

```powershell
(Get-FileHash -Algorithm SHA256 -LiteralPath .\RimCrow-Live46.exe).Hash
```

## 在哪里处理问题

| 遇到的情况 | 操作 |
| --- | --- |
| 让本次跑通的版本继续生效 | 在启用栏打开[版本锁定](./doc/RimCrow-Live43.md)，预览后确认。游戏使用锁定的本地副本，Steam 仍可更新工坊文件。 |
| 想找刚订阅的 Mod | 按[订阅时间](./doc/RimCrow-Live45.md)排序。停用栏默认隐藏已启用 Mod 的另一份安装，点[显示副本](./doc/RimCrow-Live44.md)可查看。 |
| 想让本地副本跟进工坊 | 右键选[从 Steam 更新本地](./doc/RimCrow-Live46.md)。同版本和锁定项跳过。版本不同或缺少版本号时，文件有变化才备份并整份替换。 |
| Mod 更新后想保留中文标题和简介 | 能确认来源的[旧译](./doc/RimCrow-Live39.md)会继续显示。可单独重译标题，或在「AI 简介 → 全部」中核对待更新数量。 |
| 进入主菜单越来越慢 | 启用 Loading Progress，打开底部「启动耗时 → 记录逐 Mod 耗时」。从 RimCrow 启动到主菜单，点击启用栏中的耗时，再对照上次启动。缺少匹配的实测记录会显示「未测」。 |
| 想知道哪个 Mod 拖慢绘制或界面 | 打开「Mod 性能分析 → 运行性能 → 接入 Dubs」，下次启动游戏后在 Dubs 选择采样页。复现卡顿，回到 RimCrow 点击尖峰查看。 |
| 游戏启动失败后只剩本体和 DLC | 点击启动按钮上方的清单状态，对照平台与游戏的差异。游戏重置不会覆盖已保存的平台清单。 |
| 两个 Mod 的名字变红 | 点击「冲突」查看同时启用且有明确不兼容规则的双方。右键可将指定组合降为警告，也能单独恢复。 |
| 工坊版换成本地版 | 在启用栏多选后右键「切换来源」。有共存副本时可批量替换，保留原加载位置。 |
| 想补齐游戏内的中文翻译 | 点启用栏的「未汉化」或「部分汉化」，再筛选「有可用汉化包」。标题翻译和简介翻译不计入游戏内汉化覆盖率。 |
| 在 RimCrow 里误删了 Mod | 打开侧栏的「垃圾缓存」，在 15 天内恢复。直接从 Steam 或文件管理器删除的文件不在这里。 |
| 新开局失败，日志里有大量红字 | 在「游戏日志」选择对应的 `Player.log`，点「一键分析」。展开图谱查看多个报错共用的 Mod，再决定是否试停。 |
| 点击物品时突然卡顿 | 打开「游戏日志 → 卡顿回看」，点击曲线尖峰，查看同一时间前后的日志。 |

### 怎么读「运行问题」

- **当前与历史**　优先核对当次游戏日志中的加载名单。启动早期没有完整名单时，使用同一次启动的归档清单。已停用、上次未同时加载或更换副本的记录归入历史。
- **建议暂停分**　分数表示排查优先级。先看高分条目的证据，再决定是否试停。仅凭两个 Mod 出现在同一段调用栈里，无法认定它们存在冲突。
- **查看证据**　最多显示三行，滚动可看其余记录。点准星定位相关 Mod，点问题行查看原始证据。没有符合条件的记录时，这一栏会隐藏。

## 可选功能与数据

EXE 已包含界面、Steamworks 运行库和采样组件。基础扫描、编辑清单和查看本地日志均可独立使用。

- **[启动耗时](./doc/RimCrow-Live38.md)** 通过 Loading Progress 记录。加载线程与后台任务可以重叠，两列耗时需分开看。旧日志可用于排查启动阶段，缺少逐项数据时无法补出每个 Mod 的用时。
- **[运行性能](./doc/RimCrow-Live37.md)** 使用 Live37 引入的 Dubs 接入，需要 RimWorld 1.7、RimCrow Companion 和 Dubs Performance Analyzer。只采集当前 Dubs 页的调用。启动和尖峰 AI 分析均手动触发，可能产生费用。
- **AI 分析与翻译**需要在设置里配置模型。使用远程模型时，所选日志片段或 Mod 文本会发送给配置的服务商。查看已有的运行问题不会重复请求模型。
- **点击采样**默认关闭。需要 RimWorld 1.7 和已启用的 `RimCrowCompanion` 辅助模组。在「卡顿回看」开启后，下次启动游戏并进入存档或新开局时生效。
- **工坊下载隧道**需要与此版本匹配的 DepotDownloader 3.4.0，放在 `tools/depotdownloader/DepotDownloader.exe`。本次发布未附带外部工具目录及辅助模组。

## 从源码运行

使用 Git、Python 3.11、uv 和 Node.js 22.12 或更高的 22.x 版本。在 PowerShell 中运行下列命令。

```powershell
git clone --recurse-submodules https://github.com/Marxisten/RimCrow-Live.git
Set-Location .\RimCrow-Live
uv sync --frozen
npm --prefix frontend ci
npm --prefix frontend run build
uv run python main.py
```

<details>
<summary>测试与 Windows 打包</summary>

运行本地副本、版本锁定、静默恢复和性能分析的相关测试。

```powershell
uv run pytest -q tests/test_startup_api.py tests/test_startup_tracking.py tests/test_startup_profile.py tests/test_mod_profiler.py tests/test_profiler_ai.py tests/test_runtime_issues.py tests/test_coexist_fill.py tests/test_retained_idle.py tests/test_inventory_startup.py tests/test_version_locks.py
node --test frontend/tests/startupProfile.test.mjs frontend/tests/modProfiler.test.mjs frontend/tests/runtimeIssues.test.mjs frontend/tests/coexistPlan.test.mjs frontend/tests/versionLocks.test.mjs
```

打包前准备 Steamworks SDK 压缩包。要包含点击采样和运行性能组件，还需 .NET SDK 和 RimWorld 1.7 游戏目录。将示例路径换成实际路径，前端已构建时可跳过重复构建。

```powershell
uv run python scripts/setup_steamworks_runtime.py --sdk "C:\SDK\steamworks_sdk.zip"
uv run python scripts/build_timing.py --test --game-dir "C:\Games\RimWorld"
uv run python scripts/build_profiler.py --test --game-dir "C:\Games\RimWorld"
uv run python pack_pyinstaller.py --skip frontend,docs,tree,zip
```

生成的主程序位于 `dist/RimCrow.exe`。本地重新打包会生成新的校验值，发布页的校验文件仅对应发布的 EXE。

</details>

## 文档与来源

[环境与路径](./doc/02-环境管理与路径说明.md) · [工坊与下载](./doc/03-工坊与下载来源说明.md) · [排序规则](./doc/05-自动排序与规则说明.md) · [备份与迁移](./doc/06-备份与导入导出说明.md) · [日志诊断](./doc/08-日志排错与AI诊断说明.md)

本仓库由 [Marxisten](https://github.com/Marxisten) 维护，基于 [Inky-Feather/RimCrow](https://github.com/Inky-Feather/RimCrow) 0.24.19 开发。Live 系列的操作以 [Windows 补充说明](./doc/RimCrow-Live-Windows.md) 为准。

原项目版权归 RimCrow contributors 所有。项目采用 [MIT 许可证](./LICENSE)。
