# RimCrow Live

**RimWorld 模组管理器 · Live36 · Windows x64**　[English](./README_EN.md)

[下载 Live36 EXE](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live36/RimCrow-Live36.exe) · [校验文件](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live36/RimCrow-Live36.check.json) · [全部版本](https://github.com/Marxisten/RimCrow-Live/releases) · [使用手册](./doc/RimCrow-Live-Windows.md)

RimCrow Live 用来管理大型 Mod 清单。你可以在本地版和工坊版之间切换，保存不同环境的加载顺序，再用上一次启动的日志排查冲突、闪退和卡顿。

**Live36 新增「运行问题」**。分析游戏日志后，选中一个 Mod，在「依赖关系」下查看它参与的异常。点击一行就能在图谱里看到对应报错、相关 Mod 和判断依据。

## 功能截图

下面是 Live36 的实际界面，使用示例 Mod 和模拟日志。点击图片可查看大图，或[跳到首次使用步骤](#第一次使用)。

[![主界面的停用、启用和临时列表，以及选中模组的汉化、依赖与运行问题](./doc/assets/live36/zh/main.png)](./doc/assets/live36/zh/main.png)

**清单与依赖**　选中「极光边境」后，左侧显示缺译数量、可用汉化包和运行问题。中间的连线显示依赖关系，红色名称标出同时启用且相互冲突的 Mod。

| **库存枢纽**<br>并排比较工坊、管理器和游戏本地的副本。 | **合集订阅**<br>本例 10 项中缺 2 项，可单独补齐。 |
| --- | --- |
| [![三栏库存对照同一模组的来源和更新状态](./doc/assets/live36/zh/inventory.png)](./doc/assets/live36/zh/inventory.png) | [![极光边境合集中的已安装项目与两项缺失内容](./doc/assets/live36/zh/collections.png)](./doc/assets/live36/zh/collections.png) |
| **切换来源**<br>批量互换本地版和工坊版，保留加载位置。 | **保存前检查**<br>按 Mod 查看依赖，区分未启用和未安装。 |
| [![多选后按原位置切换八个模组的来源](./doc/assets/live36/zh/sources.png)](./doc/assets/live36/zh/sources.png) | [![北境商路和边境定居点共享一个未启用的依赖](./doc/assets/live36/zh/precheck.png)](./doc/assets/live36/zh/precheck.png) |
| **排查图谱**<br>找出多条报错涉及的同一个 Mod，查看最小停用方案。 | **卡顿回看**<br>选中 357 ms 峰值，对照当时点击的物品和前后日志。 |
| [![极光边境同时出现在地图生成和建造菜单两条报错中](./doc/assets/live36/zh/graph.png)](./doc/assets/live36/zh/graph.png) | [![点击冰川岩时的帧间隔峰值和附近的贴图与内存日志](./doc/assets/live36/zh/performance.png)](./doc/assets/live36/zh/performance.png) |

## 第一次使用

1. 下载 `RimCrow-Live36.exe`，放到有写入权限的固定目录。校验文件可选，使用时与 EXE 放在同一目录，保留原文件名。桌面模式需要 Microsoft Edge WebView2 Runtime。
2. 打开 RimCrow，确认 RimWorld 游戏目录、用户数据目录和 Steam 创意工坊目录，点击「扫描」。
3. 调整启用列表，按 **Ctrl+S** 保存当前环境的清单。默认环境的清单在 `backups/RimCrow_Active.rml`。
4. 用 RimCrow 的「启动游戏」完成依赖检查和同步。直接从 Steam 启动会沿用游戏现有的配置。

**从旧版升级**　保存清单并退出旧版，备份原目录后把新 EXE 放进同一目录。保留已有的 `data`、`backups`、`mods`、`tools` 和 `toolmods`。新版和旧版分别存放时，会读取各自目录里的数据。

## 在哪里处理问题

| 遇到的情况 | 操作 |
| --- | --- |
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

运行 Live36 的相关测试。

```powershell
uv run pytest -q tests/test_runtime_issues.py
node --test frontend/tests/runtimeIssues.test.mjs
```

打包前准备 Steamworks SDK 压缩包。要包含点击采样组件，还需 .NET SDK 和 RimWorld 1.7 游戏目录。将示例路径换成实际路径，前端已构建时可跳过重复构建。

```powershell
uv run python scripts/setup_steamworks_runtime.py --sdk "C:\SDK\steamworks_sdk.zip"
uv run python scripts/build_timing.py --test --game-dir "C:\Games\RimWorld"
uv run python pack_pyinstaller.py --skip frontend,docs,tree,zip
```

生成的主程序位于 `dist/RimCrow.exe`。本地重新打包会生成新的校验值，发布页的校验文件仅对应发布的 EXE。

</details>

## 文档与来源

[环境与路径](./doc/02-环境管理与路径说明.md) · [工坊与下载](./doc/03-工坊与下载来源说明.md) · [排序规则](./doc/05-自动排序与规则说明.md) · [备份与迁移](./doc/06-备份与导入导出说明.md) · [日志诊断](./doc/08-日志排错与AI诊断说明.md)

本仓库由 [Marxisten](https://github.com/Marxisten) 维护，基于 [Inky-Feather/RimCrow](https://github.com/Inky-Feather/RimCrow) 0.24.19 开发。Live 系列的操作以 [Windows 补充说明](./doc/RimCrow-Live-Windows.md) 为准。

原项目版权归 RimCrow contributors 所有。项目采用 [MIT 许可证](./LICENSE)。
