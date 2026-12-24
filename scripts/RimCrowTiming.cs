// Local, opt-in listener for the Waylith runtime. No Harmony patches or saved GameComponents.
using System;
using System.Collections.Concurrent;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using RimWorld;
using UnityEngine;
using Verse;

namespace RimCrowTiming
{
    // Observe monotonic intervals, not GPU timings. Keep the maximum in each
    // one-second window, including its actual time, and the peak near each click.
    internal sealed class FrameWindow
    {
        readonly Action<string, double, double, string> emit;
        double last = -1, start, max, peakAt, clickAt, clickMax;
        string target;
        bool pending;
        internal bool WantTarget => pending;
        internal FrameWindow(Action<string, double, double, string> emit) { this.emit = emit; }

        void FinishClick()
        {
            if (pending && clickMax > 0) emit("click", clickAt, clickMax, target);
            pending = false;
            target = null;
            clickMax = 0;
        }

        void FinishWindow()
        {
            if (max > 0) emit("frame", peakAt, max, "");
            max = 0;
        }

        internal void Step(double now, bool click, string selection)
        {
            if (last < 0) start = now;
            double delta = last < 0 ? 0 : now - last;
            double previous = last;
            last = now;
            if (delta < 0) { Pause(); return; }
            if (delta > max) { max = delta; peakAt = now; }
            if (now - start >= 1000) { FinishWindow(); start = now; }

            // A new press closes the old window. Include an interval crossing
            // the 500 ms boundary if it began in the window (a long freeze).
            if (click)
            {
                FinishClick();
                pending = true;
                clickAt = now;
                target = selection;
            }
            if (!pending) return;
            if (previous < clickAt + 500) clickMax = Math.Max(clickMax, delta);
            if (!string.IsNullOrEmpty(selection)) target = selection;
            if (now >= clickAt + 500) FinishClick();
        }

        internal void Flush() { FinishWindow(); FinishClick(); }
        internal void Pause() { Flush(); last = -1; }
    }

    [StaticConstructorOnStartup]
    internal static class Observer
    {
        static readonly FrameWindow state = new FrameWindow(Emit);
        static readonly ConcurrentQueue<string> queue = new ConcurrentQueue<string>();
        static readonly object writeLock = new object();
        static readonly Stopwatch timer = Stopwatch.StartNew();
        static string filename;
        static int scheduled;
        static volatile bool active;
        static readonly FieldInfo selectedProject = typeof(MainTabWindow_Research).GetField("selectedProject",
            BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic);
        static int sampleTargetFrames;
        const long MaxFile = 32 * 1024 * 1024;

        static Observer()
        {
            try
            {
                foreach (var pack in LoadedModManager.RunningModsListForReading)
                {
                    if (!string.Equals(pack.PackageId, "rimcrow.companion", StringComparison.OrdinalIgnoreCase)) continue;
                    string flag = Path.Combine(pack.RootDir, "1.7", "RimCrowTiming.enabled");
                    if (!File.Exists(flag) || File.ReadAllText(flag).Trim() != "on") return;
                    filename = ResolveOutput(Application.persistentDataPath);
                    if (filename == null)
                    {
                        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                        if (!string.IsNullOrEmpty(local))
                            filename = ResolveOutput(Path.Combine(local, "..", "LocalLow", "Ludeon Studios", "RimWorld by Ludeon Studios"));
                    }
                    if (filename == null) return;
                    active = true;
                    Application.onBeforeRender += Frame;
                    Application.quitting += Quit;
                    return;
                }
            }
            catch { active = false; }
        }

        static string ResolveOutput(string home)
        {
            if (string.IsNullOrEmpty(home)) return null;
            var logs = Path.Combine(home, "Logs");
            var log = Path.Combine(logs, "Player.log");
            if (!File.Exists(log)) return null;
            var buffer = new byte[1024];
            string header;
            using (var file = new FileStream(log, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                header = Encoding.UTF8.GetString(buffer, 0, file.Read(buffer, 0, buffer.Length));
            var date = Regex.Match(header, @"(?m)^Started:\s*(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3})");
            var pid = Regex.Match(header, @"(?m)^Process:\s*pid (\d{1,12})\b");
            if (!date.Success || !pid.Success || pid.Groups[1].Value != Environment.ProcessId.ToString(CultureInfo.InvariantCulture))
                return null;
            var id = Regex.Replace(date.Groups[1].Value, @"\D", "") + "-" + pid.Groups[1].Value;
            var folder = Directory.CreateDirectory(Path.Combine(logs, "RimCrowTiming"));
            if ((folder.Attributes & FileAttributes.ReparsePoint) != 0) return null;
            string path = Path.Combine(folder.FullName, id + ".jsonl");
            using (new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read)) { }
            return path;
        }

        static string Describe(string kind, Def def)
        {
            // Identify the definition owner only. A patch from another mod can be the slow path.
            if (def == null || string.IsNullOrEmpty(def.defName)) return "";
            string source = def.modContentPack?.PackageId;
            string result = kind + ":" + def.defName;
            return !string.IsNullOrEmpty(source) && source.Length < 120 &&
                Regex.IsMatch(source, @"^[\w.-]+\z") && !def.defName.Contains(":") &&
                result.Length + source.Length < 160 ? result + ":" + source : result;
        }

        static string Selection()
        {
            // Only type/Def identifiers. Never inspect player names, coordinates or free text.
            try
            {
                var research = Find.WindowStack?.WindowOfType<MainTabWindow_Research>();
                if (research != null && selectedProject?.GetValue(research) is Def project)
                    return Describe("research", project);
                if (Find.DesignatorManager?.SelectedDesignator is Designator_Build build && build.PlacingDef != null)
                    return Describe("build", build.PlacingDef);
                var tab = Find.MainTabsRoot?.OpenTab;
                if (tab != null) return Describe("tab", tab);
                var thing = Find.Selector?.SingleSelectedThing;
                if (thing?.def != null) return Describe("thing", thing.def);
            }
            catch { }
            return "";
        }

        static void Frame()
        {
            if (!active) return;
            try
            {
                if (Current.ProgramState != ProgramState.Playing || !Application.isFocused)
                {
                    state.Pause();
                    sampleTargetFrames = 0;
                    return;
                }
                double now = timer.Elapsed.TotalMilliseconds;
                bool click = Input.GetMouseButtonDown(0) || Input.GetMouseButtonDown(1);
                if (click) sampleTargetFrames = 3;
                bool inspect = sampleTargetFrames > 0 && (click || state.WantTarget);
                if (inspect) sampleTargetFrames--;
                state.Step(now, click, inspect ? Selection() : null);
            }
            catch { active = false; }
        }

        static void Emit(string kind, double at, double ms, string tag)
        {
            if (ms <= 0 || queue.Count >= 64) return;
            var when = DateTime.Now.AddMilliseconds(at - timer.Elapsed.TotalMilliseconds);
            tag = tag ?? "";
            if (tag.Length > 160 || !Regex.IsMatch(tag, @"^[\w.:+ /-]*\z")) tag = "";
            var text = string.Format(CultureInfo.InvariantCulture,
                "{{\"kind\":\"{0}\",\"time\":\"{1:yyyy-MM-dd HH:mm:ss.fff}\",\"ms\":{2:F2},\"target\":\"{3}\"}}",
                kind, when, ms, tag);
            queue.Enqueue(text);
            if (Interlocked.Exchange(ref scheduled, 1) == 0) ThreadPool.QueueUserWorkItem(_ => Drain());
        }

        static void Drain()
        {
            lock (writeLock)
            {
                try
                {
                    Interlocked.Exchange(ref scheduled, 0);
                    if (queue.IsEmpty) return;
                    using var stream = new FileStream(filename, FileMode.Append, FileAccess.Write,
                        FileShare.ReadWrite | FileShare.Delete);
                    if (stream.Length >= MaxFile) { active = false; queue.Clear(); return; }
                    using var file = new StreamWriter(stream, new UTF8Encoding(false));
                    while (queue.TryDequeue(out var item)) file.WriteLine(item);
                }
                catch { active = false; }
            }
        }

        static void Quit()
        {
            try { state.Flush(); Drain(); } catch { }
            active = false;
        }
    }
}
