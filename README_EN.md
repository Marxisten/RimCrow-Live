# RimCrow Live

**RimWorld mod manager · Live36 · Windows x64**　[简体中文](./README.md)

[Download Live36 EXE](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live36/RimCrow-Live36.exe) · [Verification file](https://github.com/Marxisten/RimCrow-Live/releases/download/v0.24.19-live36/RimCrow-Live36.check.json) · [All releases](https://github.com/Marxisten/RimCrow-Live/releases) · [Windows guide in Chinese](./doc/RimCrow-Live-Windows.md)

RimCrow Live helps you manage large RimWorld mod lists. Switch between local and Workshop copies, save a load order for each profile, and use the last launch log to investigate crashes, conflicts and stutters.

**New in Live36 — Runtime issues.** After analyzing a game log, select a mod and look under **Dependencies**. Select an issue to see the original error, other mods involved and the evidence connecting them in the diagnosis graph.

## Screenshots

These Live36 screens use sample mods and simulated logs. Some controls still use Chinese labels. Select an image to see it full size, or [skip to setup](#first-launch).

[![Inactive, active and temporary lists with translation coverage and runtime issues for Aurora Frontier](./doc/assets/live36/en/main.png)](./doc/assets/live36/en/main.png)

**Load order and dependencies**  Select Aurora Frontier to see translation gaps, a matching language pack and runtime issues. Lines connect dependencies in the active list. Red names flag incompatible mods enabled together.

| **Inventory**<br>Compare Workshop, manager and game copies side by side. | **Collections**<br>Find and download the two missing mods in a collection of ten. |
| --- | --- |
| [![Workshop, manager and game libraries with matching copies and update indicators](./doc/assets/live36/en/inventory.png)](./doc/assets/live36/en/inventory.png) | [![Aurora Frontier collection with eight installed entries and two missing mods](./doc/assets/live36/en/collections.png)](./doc/assets/live36/en/collections.png) |
| **Switch sources**<br>Swap local and Workshop copies in bulk without reordering mods. | **Before saving**<br>See which dependencies need enabling and which need installing. |
| [![Eight selected mods can switch sources in place](./doc/assets/live36/en/sources.png)](./doc/assets/live36/en/sources.png) | [![Northern Trade Routes and Outposts share a disabled dependency](./doc/assets/live36/en/precheck.png)](./doc/assets/live36/en/precheck.png) |
| **Diagnostic graph**<br>Find mods shared by several errors and preview the smallest set to disable for a test. | **Performance timeline**<br>Select the 357 ms spike to see the item clicked and nearby log entries. |
| [![Two branches connect Aurora Frontier to map generation and Architect menu errors](./doc/assets/live36/en/graph.png)](./doc/assets/live36/en/graph.png) | [![Frame interval spike after selecting Glacier Stone with texture and memory events](./doc/assets/live36/en/performance.png)](./doc/assets/live36/en/performance.png) |

## First launch

1. Download `RimCrow-Live36.exe` and place it in a permanent folder you can write to. For the optional integrity check, place the verification file beside the EXE and keep both filenames unchanged. Desktop mode requires the Microsoft Edge WebView2 Runtime.
2. Open RimCrow, check the RimWorld installation, user data and Steam Workshop paths, then scan for mods.
3. Edit the active list and press **Ctrl+S** to save it to the current profile. The default profile stores its list in `backups/RimCrow_Active.rml`.
4. Launch RimWorld through RimCrow to check dependencies and sync the list. Starting the game directly through Steam uses the existing game configuration.

**Upgrading from an earlier build** — Save your list, exit the old version and back up its folder. Put the new EXE in that same folder. Keep the existing `data`, `backups`, `mods`, `tools` and `toolmods` directories. Copies in separate folders use separate data.

## Common tasks

| Situation | What to do |
| --- | --- |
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

Run the tests for the Live36 runtime issues feature.

```powershell
uv run pytest -q tests/test_runtime_issues.py
node --test frontend/tests/runtimeIssues.test.mjs
```

Packaging requires a Steamworks SDK archive. To include the optional click sampler, install the .NET SDK and point the build script at your RimWorld 1.7 folder. Replace the example paths below with your own. These commands reuse the frontend build from the previous step.

```powershell
uv run python scripts/setup_steamworks_runtime.py --sdk "C:\SDK\steamworks_sdk.zip"
uv run python scripts/build_timing.py --test --game-dir "C:\Games\RimWorld"
uv run python pack_pyinstaller.py --skip frontend,docs,tree,zip
```

The output is `dist/RimCrow.exe`. The verification file on the release page applies only to the published EXE. A local build can have a different checksum.

</details>

## Documentation and credits

[Profiles and paths](./doc/en/02-environment-and-paths.md) · [Workshop and downloads](./doc/en/03-workshop-and-download-sources.md) · [Sorting rules](./doc/en/05-auto-sort-and-rules.md) · [Backups and migration](./doc/en/06-backup-import-export.md) · [Log diagnosis](./doc/en/08-logs-and-ai-diagnosis.md)

[Marxisten](https://github.com/Marxisten) maintains this Windows edition based on [Inky-Feather/RimCrow](https://github.com/Inky-Feather/RimCrow) 0.24.19. The [Windows guide in Chinese](./doc/RimCrow-Live-Windows.md) covers changes specific to the Live series.

Copyright © 2026 RimCrow contributors. Distributed under the [MIT License](./LICENSE).
