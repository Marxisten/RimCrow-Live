// Optional bridge for Dubs Performance Analyzer. It observes existing Dubs data
// only, and has no direct assembly dependency on Dubs, Harmony or the legacy sampler.
using System;
using System.Collections;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Reflection;
using System.Text.RegularExpressions;
using System.Threading;
using RimWorld;
using UnityEngine;
using Verse;

namespace RimCrowProfiler
{
    [StaticConstructorOnStartup]
    internal static class Bridge
    {
        static readonly Dictionary<Assembly,string> owners = new();
        static readonly Dictionary<MethodBase,string> participants = new();
        static MethodInfo getPatchInfo;
        static readonly object writeLock = new();
        static readonly ConcurrentQueue<Action> queue = new();
        static readonly FieldInfo project = typeof(MainTabWindow_Research).GetField("selectedProject",
            BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
        static DubsFeed feed;
        static SessionWriter writer;
        static string lastState = "", pendingClick;
        static long lastStatus, clickDeadline;
        static int scheduled, dropped;
        static volatile bool active;

        static Bridge()
        {
            try
            {
                bool enabled = false;
                foreach (var mod in LoadedModManager.RunningModsListForReading)
                {
                    if (!string.Equals(mod.PackageId, "rimcrow.companion", StringComparison.OrdinalIgnoreCase)) continue;
                    string flag = Path.Combine(mod.RootDir, "1.7", "RimCrowProfiler.enabled");
                    enabled = File.Exists(flag) && new FileInfo(flag).Length < 10 && File.ReadAllText(flag).Trim() == "on";
                    break;
                }
                if (!enabled) return;
                string home = GenFilePaths.SaveDataFolderPath;
                if (string.IsNullOrWhiteSpace(home) || !Directory.Exists(home)) return;
                writer = new SessionWriter(Path.Combine(home, "RimCrowProfiler"));
                Assembly dubs = null;
                foreach (var mod in LoadedModManager.RunningModsListForReading)
                {
                    if (mod.assemblies?.loadedAssemblies == null) continue;
                    foreach (var asm in mod.assemblies.loadedAssemblies)
                    {
                        if (asm == null) continue;
                        if (owners.TryGetValue(asm,out var other) && other != mod.PackageId)
                            owners[asm] = ""; // shared library, not uniquely attributable
                        else owners[asm] = mod.PackageId;
                        if (asm.GetName().Name == "0Harmony")
                            getPatchInfo = asm.GetType("HarmonyLib.Harmony")?.GetMethod("GetPatchInfo",new[]{typeof(MethodBase)});
                        if (asm.GetName().Name == "PerformanceAnalyzer" && asm.GetType("Analyzer.Profiling.Analyzer") != null)
                            dubs = asm;
                    }
                }
                owners[typeof(Thing).Assembly] = "ludeon.rimworld";
                if (dubs == null) { Report("missing"); return; }
                feed = new DubsFeed(dubs, Package, DefOwner, Send, Patches);
                active = true;
                Application.onBeforeRender += OnRender;
                Application.quitting += Quit;
                Report("ready");
            }
            catch { Fail(); }
        }

        static string Package(Assembly asm) => owners.TryGetValue(asm, out var id) ? id : "";
        // Metadata only. A patch can participate without causing the measured cost.
        static string Patches(MethodBase method)
        {
            if (getPatchInfo == null) return "";
            if (participants.TryGetValue(method, out var names)) return names;
            try
            {
                var patchInfo = getPatchInfo.Invoke(null,new object[] {method});
                var resolved = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                int length = 0;
                if (patchInfo != null)
                {
                    foreach (string kind in new[] {"Prefixes","Postfixes","Transpilers","Finalizers"})
                    {
                        if (!(patchInfo.GetType().GetField(kind)?.GetValue(patchInfo) is IEnumerable patches)) continue;
                        foreach (object p in patches)
                        {
                            var target = p.GetType().GetProperty("PatchMethod")?.GetValue(p) as MethodInfo;
                            var asm = target?.DeclaringType?.Assembly;
                            if (asm == null || asm == method.DeclaringType?.Assembly || asm.GetName().Name == "PerformanceAnalyzer") continue;
                            var id = Package(asm);
                            if (id.Length == 0 || id.Contains('|') || length+id.Length+1>192 || !resolved.Add(id)) continue;
                            length += id.Length + 1;
                        }
                    }
                }
                names = string.Join("|",resolved);
                if (participants.Count < 4096) participants[method] = names;
                return names;
            }
            catch { return ""; }
        }

        static string DefOwner(string def)
        {
            try { return DefDatabase<ThingDef>.GetNamedSilentFail(def)?.modContentPack?.PackageId ?? ""; }
            catch { return ""; }
        }

        static string Target(string kind, Def def)
        {
            if (def == null || string.IsNullOrEmpty(def.defName) || !Regex.IsMatch(def.defName, @"^[\w.-]{1,128}\z"))
                return "click";
            string id = def.modContentPack?.PackageId;
            return kind + ":" + def.defName + (!string.IsNullOrEmpty(id) && Regex.IsMatch(id, @"^[\w.-]{1,128}\z") ? ":" + id : "");
        }

        static string Click()
        {
            // Only Defs and package IDs, never read pawn names, save names or chat.
            try
            {
                var research = Find.WindowStack?.WindowOfType<MainTabWindow_Research>();
                if (research != null && project?.GetValue(research) is Def selected) return Target("research",selected);
                if (Find.DesignatorManager?.SelectedDesignator is Designator_Build build) return Target("build",build.PlacingDef);
                var tab = Find.MainTabsRoot?.OpenTab;
                if (tab != null) return Target("tab",tab);
                return Target("thing", Find.Selector?.SingleSelectedThing?.def);
            }
            catch { return "click"; }
        }

        static void OnRender()
        {
            if (!active) return;
            try
            {
                long now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                if (Current.ProgramState != ProgramState.Playing)
                {
                    if (feed.State != "ready") feed.Stop("ready");
                    pendingClick = null;
                }
                else
                {
                    if (Application.isFocused && (Input.GetMouseButtonDown(0) || Input.GetMouseButtonDown(1)))
                    {
                        pendingClick = Click();
                        clickDeadline = now+500;
                    }
                    bool recorded = feed.Poll(now, now <= clickDeadline ? pendingClick : null);
                    if (recorded || feed.State != "active" || now > clickDeadline) pendingClick = null;
                }
                if (feed.State != lastState || now-lastStatus > 2000) Report(feed.State);
            }
            catch { Fail(); }
        }

        static void Report(string state)
        {
            if (writer == null) return;
            var at = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            string area = feed?.Area ?? "", page = feed?.Page ?? "";
            lastState = state;
            lastStatus = at;
            if (queue.Count < 10) Enqueue(() => writer.Status(at, state, area, page));
        }

        static void Send(Batch batch)
        {
            // Disk pressure should never stall the game.
            if (queue.Count >= 6) { dropped += batch.Count + batch.lost; return; }
            batch.lost += dropped;
            dropped = 0;
            Enqueue(() => writer.Write(batch));
        }

        static void Enqueue(Action work)
        {
            queue.Enqueue(work);
            if (Interlocked.Exchange(ref scheduled,1) == 0)
                ThreadPool.QueueUserWorkItem(_ => Drain());
        }

        static void Drain()
        {
            lock (writeLock)
            {
                do
                {
                    while (queue.TryDequeue(out var job))
                    {
                        try { job(); }
                        catch { active = false; }
                    }
                    Interlocked.Exchange(ref scheduled,0);
                }
                while (!queue.IsEmpty && Interlocked.Exchange(ref scheduled,1) == 0);
            }
        }

        static void Fail()
        {
            active = false;
            try { Report("unsupported"); } catch {}
        }

        static void Quit()
        {
            try
            {
                if (!active) return;
                active = false;
                feed.Flush();
                Report("ended");
                Drain();
            }
            catch {}
        }
    }
}
