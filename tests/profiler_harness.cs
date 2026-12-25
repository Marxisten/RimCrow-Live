// Tiny, deterministic substitute for the public Dubs ring buffers, no game startup.
using System;
using System.IO;
using System.IO.Compression;
using System.Text.Json;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Reflection;
using RimCrowProfiler;

namespace Analyzer.Profiling
{
    public static class Analyzer
    {
        public static bool CurrentlyPaused { get; set; }
        public static bool CurrentlyProfiling { get; set; }
        public static int GetCurrentLogCount { get; set; }
        public static List<ProfileLog> Logs { get; } = new();
        public static object LogicLock { get; } = new();
    }
    public class Entry { public string name, category; public Type type; }
    public static class GUIController { public static Entry CurrentEntry { get; set; } }
    public static class ProfileController
    {
        public static long cycle;
        public static uint rootIndex;
        public static double[] rootTimes = new double[4];
        public static ConcurrentDictionary<string, Profiler> Profiles { get; } = new();
    }
    public class ProfileLog
    {
        public string key;
        public int entries, spikes;
        public double average, self;
        public float max, calls, percent;
    }
    public class Profiler
    {
        public double[] times = new double[4], childTimes = new double[4];
        public int[] hits = new int[4];
        public string key, label;
        public Type type;
        public MethodBase meth;
        public uint currentIndex;
    }
    class H_DrawDynamicThings { public static bool ByDef = true; }

    class Harness
    {
        static void Require(bool value, string what)
        {
            if (!value) throw new Exception(what);
        }

        static void Advance(Profiler p, double total, double child, int hits)
        {
            int i = (int)(ProfileController.cycle % p.times.Length);
            ProfileController.rootTimes[i] = total + 1;
            p.times[i] = total;
            p.hits[i] = hits;
            p.childTimes[i] = child;
            ProfileController.rootIndex = p.currentIndex = (uint)((i+1)%p.times.Length);
            ProfileController.cycle++;
            Analyzer.GetCurrentLogCount++;
        }

        static void Main(string[] args)
        {
            var batches = new List<Batch>();
            var feed = new DubsFeed(typeof(Analyzer).Assembly, _ => "test.owner", def => def == "Steel" ? "core" : "", batches.Add, _ => "test.patch");
            const long now = 1798128000000;
            feed.Poll(now-1, "");
            Require(feed.State == "closed", "closed Dubs");
            Analyzer.CurrentlyProfiling = true;
            GUIController.CurrentEntry = new Entry { category = "Update", name = "Dynamic", type = typeof(H_DrawDynamicThings) };
            var p = new Profiler { key = "Steel", label = "Steel (Core)", type = typeof(Harness), meth = typeof(Harness).GetMethod("ToString") };
            ProfileController.Profiles[p.key] = p;
            feed.Poll(now, "");
            Advance(p, 4.5, 1.25, 2);
            Advance(p, 68, 18, 4);
            Analyzer.Logs.Add(new ProfileLog { key="Steel", entries=2, average=36.25, calls=6, max=68, spikes=1, self=26.625f, percent=.97f });
            feed.Poll(now+70,"thing:Steel");
            feed.Poll(now+71,"");
            Advance(p, 0, 0, 0);
            feed.Poll(now+100,"");
            feed.Flush();
            Require(batches.Count == 1 && batches[0].Count == 3, "deduplicate cycles and retain idle samples");
            var batch=batches[0];
            Require(batch.entries.Count == 0, "no ranking on game thread");
            foreach (var entry in batches) entry.Prepare();
            Require(batch.area == "draw" && batch.entries[0][0] == "test.owner" && batch.entries[0][4] == "core", "area and independent origin");
            Require(batch.entries[0][7] == "test.patch", "patch evidence");
            var vals = (long[])batch.frames[1][4];
            Require(vals[1] == 68000 && vals[2] == 4 && vals[3] == 50000, "inclusive, calls and self");
            Require(batch.native.Count == 1 && batch.native[0][5] == 1, "Dubs snapshot");
            for (int i = 1; i <= 6; ++i) Advance(p,i,0,1);
            feed.Poll(now+200,"");
            feed.Flush();
            batches[1].Prepare();
            Require(batches[1].lost == 2 && batches[1].frames.Count == 4 &&
                    ((long[])batches[1].frames[0][4])[1] == 3000, "ring wrap");
            Analyzer.CurrentlyPaused = true;
            feed.Poll(now+201, "");
            Require(feed.State == "paused", "pause");
            Analyzer.CurrentlyPaused = false;
            GUIController.CurrentEntry = new Entry { category="Tick", name="Tick", type=typeof(Harness) };
            feed.Poll(now+202, "");
            Advance(p,7,1,1);
            feed.Poll(now+222,"");
            feed.Flush();
            batches[2].Prepare();
            Require(batches[2].area == "tick" && batches[2].frames.Count == 1, "page isolation");
            Require(ProfileController.cycle == 10 && p.times[1] == 7, "no writes to Dubs");
            // A large Tick burst can force a flush while older samples still
            // point into Dubs' circular buffers. The second burst must not shift them.
            ProfileController.rootTimes = new double[400];
            p.times = new double[400]; p.childTimes = new double[400]; p.hits = new int[400];
            GUIController.CurrentEntry = new Entry { category = "Tick", name = "Burst" };
            ProfileController.cycle = 0;
            Analyzer.GetCurrentLogCount = 0;
            feed.Poll(now+400,"");
            for (int i=0;i<190;i++) Advance(p,1,0,1);
            feed.Poll(now+430,"");
            for (int i=0;i<20;i++) Advance(p,2,0,1);
            feed.Poll(now+455,"");
            for (int i=0;i<40;i++) Advance(p,3,0,1);
            feed.Poll(now+475,"");
            feed.Flush();
            batches[3].Prepare(); batches[4].Prepare();
            Require(batches[3].frames.Count==210 && ((long[])batches[3].frames[209][4])[1]==2000 &&
                    ((long[])batches[4].frames[0][4])[1]==3000, "batch boundary alignment");
            var writer = new SessionWriter(args[0]);
            writer.Write(batch);
            var file = Directory.GetFiles(args[0],"*.rcp")[0];
            using var stream = File.OpenRead(file);
            using var input = new BinaryReader(stream);
            Require(new string(input.ReadChars(4)) == "RCD1", "header");
            int size = input.ReadInt32();
            Require(input.ReadInt64() == now+100 && input.ReadInt32() == 69000 && input.ReadInt32() == 1,"index");
            input.ReadBytes(input.ReadUInt16());
            Require(size == stream.Length-stream.Position,"payload");
            using var compressed = new GZipStream(stream,CompressionMode.Decompress);
            using var json = JsonDocument.Parse(compressed);
            Require(json.RootElement.GetProperty("frames")[1][3].GetString() == "thing:Steel","target");
            Console.WriteLine("PASS Dubs rings: 68ms inclusive, 50ms self, 4 calls, wrap, pause, page reset, replay");
        }
    }
}
