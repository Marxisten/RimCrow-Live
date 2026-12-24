// Deterministic frame drive and in-memory stand-ins. No game or input devices.
using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Threading;
using RimCrowTiming;

namespace UnityEngine {
    public static class Application {
        public static string persistentDataPath;
        public static bool isFocused = true;
        public static event Action onBeforeRender, quitting;
        public static void Frame() => onBeforeRender?.Invoke();
        public static void Quit() => quitting?.Invoke();
    }
    public static class Input {
        public static bool down;
        public static bool GetMouseButtonDown(int n) => n == 0 && down;
    }
}
namespace Verse {
    public class StaticConstructorOnStartupAttribute : Attribute {}
    public enum ProgramState { Entry, Playing }
    public static class Current { public static ProgramState ProgramState = ProgramState.Playing; }
    public class ModContentPack { public string RootDir; public string PackageId = "rimcrow.companion"; }
    public static class LoadedModManager { public static List<ModContentPack> RunningModsListForReading = new(); }
    public class Def { public string defName; public ModContentPack modContentPack; }
    public class Thing { public Def def = new Def {defName="PRF_Iron",modContentPack=new ModContentPack {PackageId="PRF.Materials"}}; }
    public class WindowStack {
        public object research;
        public T WindowOfType<T>() where T: class => research as T;
    }
    public class DesignatorManager { public object SelectedDesignator; }
    public static class Find {
        public static DesignatorManager DesignatorManager = new();
        public static RimWorld.Selector Selector = new();
        public static RimWorld.MainTabsRoot MainTabsRoot = new();
        public static WindowStack WindowStack = new();
    }
}
namespace RimWorld {
    public class MainTabWindow_Research { public Verse.Def selectedProject; }
    public class Designator_Build { public Verse.Def PlacingDef; }
    public class MainTabsRoot { public Verse.Def OpenTab; }
    public class Selector { public Verse.Thing SingleSelectedThing = new Verse.Thing(); }
}
class Harness {
    static void Check(bool ok, string label) { if (!ok) throw new Exception(label); }
    static void Main(string[] args) {
        var captured = new List<(string kind, double ms, string target)>();
        var tracker = new FrameWindow((kind, time, ms, tag) => captured.Add((kind,ms,tag)));
        tracker.Step(100, false, null);
        tracker.Step(117, true, "thing:Steel");
        tracker.Step(437, false, "thing:Steel");
        tracker.Step(450, true, "research:Smithing");
        tracker.Step(480, false, "research:Smithing");
        tracker.Step(690, false, null);
        tracker.Step(960, false, null);
        tracker.Step(1150, false, null);
        tracker.Flush();
        Check(captured.Exists(p => p.kind=="frame" && p.ms==320), "a one-frame spike survives averaging");
        Check(captured.Exists(p => p.kind=="click" && p.ms==320 && p.target=="thing:Steel"), "next frame attributed to pending click");
        Check(captured.Exists(p => p.kind=="click" && p.target=="research:Smithing"), "rapid click kept");
        Check(captured.FindAll(p => p.kind=="click").Count==2, "two clicks");
        captured.Clear();
        tracker.Pause();
        tracker.Step(50000, false, null);
        tracker.Step(50014, false, null);
        tracker.Flush();
        Check(captured.TrueForAll(p => p.ms<=14), "no artificial freeze on alt-tab");
        var home = Path.GetFullPath(args[0]);
        var logs = Path.Combine(home,"Logs");
        Directory.CreateDirectory(logs);
        Directory.CreateDirectory(Path.Combine(home,"1.7"));
        UnityEngine.Application.persistentDataPath=home;
        Verse.LoadedModManager.RunningModsListForReading.Add(new Verse.ModContentPack {RootDir=home});
        string log = Path.Combine(logs,"Player.log");
        File.WriteAllText(log, "=== Waylith log ===\nStarted:   2026-12-23 23:57:17.890 +08:00\nProcess:   pid " + Environment.ProcessId + "\n");
        if(args[1]=="on") File.WriteAllText(Path.Combine(home,"1.7","RimCrowTiming.enabled"), "on\n");
        System.Runtime.CompilerServices.RuntimeHelpers.RunClassConstructor(typeof(Observer).TypeHandle);
        UnityEngine.Application.Frame();
        Thread.Sleep(16);
        UnityEngine.Input.down=true;
        UnityEngine.Application.Frame();
        UnityEngine.Input.down=false;
        Thread.Sleep(35);
        UnityEngine.Application.Frame();
        UnityEngine.Application.Quit();
        string fn = Path.Combine(logs,"RimCrowTiming","20261223235717890-"+Environment.ProcessId+".jsonl");
        if(args[1]=="on") {
            Check(SpinWait.SpinUntil(()=>File.Exists(fn) && new FileInfo(fn).Length>0,2000), "sidecar");
            bool click=false, frame=false;
            foreach(var line in File.ReadLines(fn)){
                using var json=JsonDocument.Parse(line);
                var root=json.RootElement;
                Check(root.GetProperty("ms").GetDouble()>0,"positive frame");
                if(root.GetProperty("kind").GetString()=="click") click=root.GetProperty("target").GetString()=="thing:PRF_Iron:PRF.Materials";
                if(root.GetProperty("kind").GetString()=="frame") frame=true;
            }
            Check(click && frame, "frame and click reached disk");
        } else Check(!Directory.Exists(Path.GetDirectoryName(fn)), "disabled does not write");
        Console.WriteLine("PASS "+args[1]+" timing, input, reset and file lifecycle");
    }
}
