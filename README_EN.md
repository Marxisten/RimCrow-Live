# RimCrow Live

**RimWorld mod manager · Live46 · Windows x64**　[简体中文](./README.md)

[Download Live46 EXE](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live46/RimCrow-Live46.exe) · [SHA-256 file](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live46/RimCrow-Live46.check.json) · [All releases](https://github.com/Marxisten/RimCrow-Live/releases) · [Windows guide in Chinese](./doc/RimCrow-Live-Windows.md)

RimCrow Live helps you manage large RimWorld mod lists. Switch between local and Workshop copies, save a load order for each profile, and use the last launch log to investigate crashes, conflicts and stutters.

**[Live46](./doc/RimCrow-Live46.md) lets you create missing local copies in bulk.** Select your mods and press **Ctrl+Alt+M**. Existing copies and locked versions stay intact. RimCrow now shows the list before loading cached AI summaries and version history. When the game exits, your selection, filters and scroll position are still there.

## Screenshots

The main window and both performance views show Live38. The other screenshots show Live36. All use sample data. Some controls still use Chinese labels. Select an image to see it full size, or [skip to setup](#first-launch).

[![Startup times beside active mods and the change for Aurora Frontier in the details pane](./doc/assets/live38/en/main.png)](./doc/assets/live38/en/main.png)

**Load order and dependencies**  Aurora Frontier took 3 minutes 57 seconds on this launch. Select the time to see its loading stages. Red names flag incompatible mods enabled together.

| **Startup time**<br>Compare two launches and see one mod’s stages and history. | **Runtime**<br>Lock a spike and review mod timings for the selected Dubs tab. |
| --- | --- |
| [![XML patches, static initialization and startup history for Aurora Frontier](./doc/assets/live38/en/startup.png)](./doc/assets/live38/en/startup.png) | [![A 92.54 ms frame with time attributed to the Architect Plus inspect pane](./doc/assets/live38/en/runtime.png)](./doc/assets/live38/en/runtime.png) |
| **Inventory**<br>Compare Workshop, manager and game copies side by side. | **Collections**<br>Find and download the two missing mods in a collection of ten. |
| [![Workshop, manager and game libraries with matching copies and update indicators](./doc/assets/live36/en/inventory.png)](./doc/assets/live36/en/inventory.png) | [![Aurora Frontier collection with eight installed entries and two missing mods](./doc/assets/live36/en/collections.png)](./doc/assets/live36/en/collections.png) |
| **Switch sources**<br>Swap local and Workshop copies in bulk without reordering mods. | **Before saving**<br>See which dependencies need enabling and which need installing. |
| [![Eight selected mods can switch sources in place](./doc/assets/live36/en/sources.png)](./doc/assets/live36/en/sources.png) | [![Northern Trade Routes and Outposts share a disabled dependency](./doc/assets/live36/en/precheck.png)](./doc/assets/live36/en/precheck.png) |
| **Diagnostic graph**<br>Find mods shared by several errors and preview the smallest set to disable for a test. | **Performance timeline**<br>Select the 357 ms spike to see the item clicked and nearby log entries. |
| [![Two branches connect Aurora Frontier to map generation and Architect menu errors](./doc/assets/live36/en/graph.png)](./doc/assets/live36/en/graph.png) | [![Frame interval spike after selecting Glacier Stone with texture and memory events](./doc/assets/live36/en/performance.png)](./doc/assets/live36/en/performance.png) |

## First launch

1. Download `RimCrow-Live46.exe` and place it in a permanent folder you can write to. Desktop mode requires the Microsoft Edge WebView2 Runtime.
2. Open RimCrow, check the RimWorld installation, user data and Steam Workshop paths, then scan for mods.
3. Edit the active list and press **Ctrl+S** to save it to the current profile. The default profile stores its list in `backups/RimCrow_Active.rml`.
4. Launch RimWorld through RimCrow to check dependencies and sync the list. Starting the game directly through Steam uses the existing game configuration.

**Upgrading from an earlier build** — Save your list, exit the old version and back up its folder. Put the new EXE in that same folder. Keep the existing `data`, `backups`, `mods`, `tools` and `toolmods` directories. Copies in separate folders use separate data.

**Verify the download**  Look for Live46 in the main window. The About tab still reads the Live40 verification file and may show an old version and an empty result. Run this in the download folder and compare the result with the [release SHA-256](https://github.com/Marxisten/RimCrow-Live/releases/tag/v0.24.19-live46) or the `RimCrow-Live46.exe` entry in the JSON file.

```powershell
(Get-FileHash -Algorithm SHA256 -LiteralPath .\RimCrow-Live46.exe).Hash
```

## Common tasks

| Situation | What to do |
| --- | --- |
| Keep a working version | Open [Version locks](./doc/RimCrow-Live43.md) in the active list and review the changes before applying them. The game uses the pinned local copy. Steam can still update Workshop files. |
| Find recently subscribed mods | Sort by [Subscription date](./doc/RimCrow-Live45.md). The inactive list hides alternate copies of active mods by default. Select [Show copies](./doc/RimCrow-Live44.md) to see them. |
| Refresh local copies | Right-click and choose [Update local copies from Steam](./doc/RimCrow-Live46.md). Matching versions and locked copies are skipped. If versions differ or either is missing, RimCrow backs up and replaces the local folder only when the files differ. |
| Keep Chinese titles and summaries after an update | [Previous translations](./doc/RimCrow-Live39.md) stay visible when RimCrow can identify their source. Refresh titles separately or review pending changes before a bulk AI summary update. |
| Getting to the main menu takes longer | Enable Loading Progress and choose **Startup time → Record Mod timings**. Launch through RimCrow. At the menu, select a time in the active list to compare launches. **N/A** means there is no matching measurement. |
| A click or a drawing call causes a slowdown | Turn on **Mod performance → Runtime → Connect Dubs**. Launch the game again, select a Dubs tab and reproduce the stutter. Return to RimCrow and select a spike. |
| Only Core and DLC remain after a failed launch | Select the list status above the launch button to compare the game configuration with the saved profile. A game reset leaves your saved list intact. |
| Two active mods have red names | Open **Conflicts** to see the incompatibility rule. Right-click to downgrade just that pair to a warning or restore it later. |
| You want local copies of several Workshop mods | Select the active mods, right-click and choose **Switch source**. Available copies take the same positions in the load order. |
| You need Simplified Chinese translations | Filter the active list by missing or partial translations to find installed language packs. Translated titles and descriptions do not count toward in-game coverage. |
| You deleted a mod in RimCrow | Restore it from the trash panel within 15 days. Files deleted directly in Steam or File Explorer are outside this recovery system. |
| A new game fails with pages of errors | Open the relevant `Player.log` under **Game log** and select **Analyze all**. Expand the graph to find mods shared by several errors before deciding what to disable for a test. |
| Selecting an item causes a stutter | Open **Game log → Stutter timeline**. Select a spike to read log entries immediately before and after it. |

### Reading runtime issues

- **Current and historical records.** RimCrow first checks the mod list printed by the game. For early failures it can use the archived list from that same launch. Disabled mods, pairs that did not load together on the latest launch and changed copies move to history.
- **Priority score.** Higher scores suggest what to investigate first. Review the evidence before disabling a mod. Two mods appearing in the same stack trace alone do not establish a conflict.
- **Evidence.** Scroll to see more than three rows. Select the crosshair to locate the other mod or select the row to inspect the evidence. The section stays hidden when no records qualify.

## Optional features and data

The EXE includes the interface, Steamworks runtime and sampling component. You can scan mods, edit lists and read local logs without configuring an AI provider.

- **[Startup time](./doc/RimCrow-Live38.md)** uses Loading Progress. The load thread and background tasks can overlap. Read them separately. Older logs can help locate a delay but cannot supply missing per-mod samples.
- **[Runtime profiling](./doc/RimCrow-Live37.md)** uses the Dubs integration added in Live37. It requires RimWorld 1.7, RimCrow Companion and Dubs Performance Analyzer. Only the active Dubs tab is sampled. Both performance guides are in Chinese. AI analysis of launches and spikes runs on request and may incur charges.
- **AI analysis and translation** use the model you configure. If you choose a remote model, the provider receives the selected log excerpts or mod text. Viewing a saved issue makes no new model request.
- **Click recording** is off by default. It requires RimWorld 1.7 and an enabled `RimCrowCompanion` mod. Turn it on in **Stutter timeline**, then launch RimWorld and load a save or start a new game.
- **The Workshop download tunnel** requires the matching DepotDownloader 3.4.0 executable at `tools/depotdownloader/DepotDownloader.exe`. This release omits external tool folders and the companion mod.

## Run from source

Use Git, Python 3.11, uv and Node.js 22.12 or a later 22.x release. Run the following commands in PowerShell.

```powershell
git clone --recurse-submodules https://github.com/Marxisten/RimCrow-Live.git
Set-Location .\RimCrow-Live
uv sync --frozen
npm --prefix frontend ci
npm --prefix frontend run build
uv run python main.py
```

<details>
<summary>Tests and Windows packaging</summary>

Run the tests for local copies, version locks, session restoration and performance analysis.

```powershell
uv run pytest -q tests/test_startup_api.py tests/test_startup_tracking.py tests/test_startup_profile.py tests/test_mod_profiler.py tests/test_profiler_ai.py tests/test_runtime_issues.py tests/test_coexist_fill.py tests/test_retained_idle.py tests/test_inventory_startup.py tests/test_version_locks.py
node --test frontend/tests/startupProfile.test.mjs frontend/tests/modProfiler.test.mjs frontend/tests/runtimeIssues.test.mjs frontend/tests/coexistPlan.test.mjs frontend/tests/versionLocks.test.mjs
```

Packaging requires a Steamworks SDK archive. To include the optional click sampler and runtime profiler, install the .NET SDK and point the build script at your RimWorld 1.7 folder. Replace the example paths below with your own. These commands reuse the frontend build from the previous step.

```powershell
uv run python scripts/setup_steamworks_runtime.py --sdk "C:\SDK\steamworks_sdk.zip"
uv run python scripts/build_timing.py --test --game-dir "C:\Games\RimWorld"
uv run python scripts/build_profiler.py --test --game-dir "C:\Games\RimWorld"
uv run python pack_pyinstaller.py --skip frontend,docs,tree,zip
```

The output is `dist/RimCrow.exe`. The verification file on the release page applies only to the published EXE. A local build can have a different checksum.

</details>

## Documentation and credits

[Profiles and paths](./doc/en/02-environment-and-paths.md) · [Workshop and downloads](./doc/en/03-workshop-and-download-sources.md) · [Sorting rules](./doc/en/05-auto-sort-and-rules.md) · [Backups and migration](./doc/en/06-backup-import-export.md) · [Log diagnosis](./doc/en/08-logs-and-ai-diagnosis.md)

[Marxisten](https://github.com/Marxisten) maintains this Windows edition based on [Inky-Feather/RimCrow](https://github.com/Inky-Feather/RimCrow) 0.24.19. The [Windows guide in Chinese](./doc/RimCrow-Live-Windows.md) covers changes specific to the Live series.

Copyright © 2026 RimCrow contributors. Distributed under the [MIT License](./LICENSE).
