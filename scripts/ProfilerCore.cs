// Read completed Dubs samples. This assembly never starts or patches a game method,
// changes the current Dubs tab, or resets Dubs counters.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading;

namespace RimCrowProfiler
{
    // Each compressed block has its own dictionary. Timings are microseconds.
    // entries = package, Dubs label, method, Def, Def package, runtime type, type package, patches.
    // frames = UTC ms, Dubs root us, cycle number, click, flat [id, total us, hits, self us].
    // native = id, avg us, peak us, hits, cycles, Dubs spikes, percent, self us.
    internal sealed class Batch
    {
        public string area { get; set; }
        public string page { get; set; }
        public List<string[]> entries { get; } = new();
        public List<object[]> frames { get; } = new();
        public List<double[]> native { get; } = new();
        public int lost { get; set; }
        public int omitted { get; set; }
        readonly Dictionary<string,int> keys = new();
        internal int peak, clicks;
        internal long end;
        readonly List<Sample> snapshots = new();
        internal readonly Dictionary<string,double[]> rawStats = new();
        internal int Count => frames.Count + snapshots.Count;
        internal void Add(Sample sample)
        {
            snapshots.Add(sample);
            peak = Math.Max(peak, sample.root);
            if (!string.IsNullOrEmpty(sample.click)) clicks++;
            end = sample.at;
        }

        // Run on the writer thread only. No reads from live Dubs arrays here.
        internal void Prepare()
        {
            foreach (var sample in snapshots) Pack(sample);
            snapshots.Clear();
            foreach (var pair in rawStats)
                if (keys.TryGetValue(pair.Key, out int id))
                {
                    pair.Value[0] = id;
                    native.Add(pair.Value);
                }
            rawStats.Clear();
        }

        void Pack(Sample sample)
        {
            const int maxRows = 192;
            if (sample.values.Count > maxRows)
            {
                sample.values.Sort((a,b) => b.time.CompareTo(a.time));
                omitted += sample.values.Count - maxRows;
            }
            var row = new long[Math.Min(sample.values.Count, maxRows)*4];
            int offset = 0;
            foreach (var value in sample.values)
            {
                if (offset == row.Length) break;
                if (!keys.TryGetValue(value.cell.key, out int id))
                {
                    if (entries.Count >= 1024) { omitted++; continue; }
                    keys[value.cell.key] = id = entries.Count;
                    entries.Add(value.cell.identity);
                }
                row[offset++] = id;
                row[offset++] = value.time;
                row[offset++] = value.calls;
                row[offset++] = value.self;
            }
            if (row.Length != offset) Array.Resize(ref row, offset);
            frames.Add(new object[] { sample.at, sample.root, sample.cycle, sample.click, row });
        }
    }

    internal sealed class Row
    {
        internal readonly string key;
        internal readonly string[] identity;
        internal Row(string name, string[] metadata) { key = name; identity = metadata; }
    }

    internal sealed class Cell
    {
        internal Row row;
        internal double[] times, children;
        internal int[] hits;
    }

    internal sealed class Sample
    {
        internal long at, cycle;
        internal int root;
        internal string click;
        internal readonly List<(Row cell, int time, int calls, int self)> values;
        internal Sample(int capacity) { values = new(capacity); }
    }

    // Late binding lets Companion keep working if Dubs is disabled or changes API.
    // Keep all reads of Dubs' rings on the game thread. Only immutable snapshots
    // leave that thread. Do not retain Dubs objects when the user switches tabs.
    internal sealed class DubsFeed
    {
        const BindingFlags Flags = BindingFlags.Static | BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
        readonly Func<Assembly,string> package;
        readonly Func<string,string> defOwner;
        readonly Func<MethodBase,string> patches;
        readonly FieldInfo empty;
        readonly Action<Batch> send;
        readonly PropertyInfo paused, running, entry, count, profiles, logs, sync;
        readonly FieldInfo cycle, rootIndex, rootTimes, name, category, entryType;
        readonly FieldInfo index, times, hits, children, label, key, type, method;
        readonly FieldInfo logKey, logEntries, average, max, calls, spikes, percent, self;
        readonly Dictionary<object,Cell> cached = new();
        readonly List<Sample> pending = new();
        FieldInfo mode;
        object current;
        bool byDef;
        long previous, lastRead, lastEmit;
        int previousCount;
        Batch batch;
        internal string State { get; private set; } = "closed";
        internal string Page { get; private set; } = "";
        internal string Area { get; private set; } = "";

        public DubsFeed(Assembly asm, Func<Assembly,string> package, Func<string,string> defOwner, Action<Batch> send,
                        Func<MethodBase,string> patches = null)
        {
            this.package = package;
            this.defOwner = defOwner;
            this.send = send;
            this.patches = patches;
            Type Dubs(string n) => asm.GetType("Analyzer.Profiling." + n, true);
            PropertyInfo P(Type t, string n) => t.GetProperty(n, Flags) ?? throw new MissingMemberException(n);
            FieldInfo F(Type t, string n) => t.GetField(n, Flags) ?? throw new MissingMemberException(n);
            var analyzer = Dubs("Analyzer");
            paused = P(analyzer,"CurrentlyPaused");
            running = P(analyzer,"CurrentlyProfiling");
            count = P(analyzer,"GetCurrentLogCount");
            logs = P(analyzer,"Logs");
            sync = P(analyzer,"LogicLock");
            entry = P(Dubs("GUIController"),"CurrentEntry");
            var controller = Dubs("ProfileController");
            profiles = P(controller,"Profiles");
            cycle = F(controller,"cycle");
            rootIndex = F(controller,"rootIndex");
            rootTimes = F(controller,"rootTimes");
            var e = Dubs("Entry");
            name = F(e,"name"); category = F(e,"category"); entryType = F(e,"type");
            var p = Dubs("Profiler");
            empty = p.GetField("Empty",Flags);
            index = F(p,"currentIndex"); times = F(p,"times"); hits = F(p,"hits");
            children = F(p,"childTimes"); label = F(p,"label"); key = F(p,"key");
            type = F(p,"type"); method = F(p,"meth");
            var l = Dubs("ProfileLog");
            logKey = F(l,"key"); logEntries = F(l,"entries"); average = F(l,"average");
            max = F(l,"max"); calls = F(l,"calls"); spikes = F(l,"spikes");
            percent = F(l,"percent"); self = F(l,"self");
        }

        static string Clean(string s, int length = 180)
        {
            if (string.IsNullOrEmpty(s)) return "";
            if (s.Length > length) s = s.Substring(0,length);
            for (int i=0;i<s.Length;i++)
                if (char.IsControl(s[i])) return Regex.Replace(s, @"[\p{Cc}]+", " ").Trim();
            return s.Trim();
        }

        static int Micros(double ms) => !double.IsFinite(ms) || ms <= 0 ? 0 :
            (int)Math.Min(int.MaxValue, Math.Round(ms*1000));

        Cell Resolve(object obj)
        {
            if (cached.TryGetValue(obj,out var cell)) return cell;
            string k = (string)key.GetValue(obj) ?? "";
            var runtime = type.GetValue(obj) as Type;
            var m = method.GetValue(obj) as MethodBase;
            var declaring = m?.DeclaringType;
            string full = declaring == null ? "" : declaring.FullName + "." + m.Name;
            // A Def's owner is not necessarily responsible for drawing or ticking it.
            string def = "";
            if (byDef)
            {
                int n = 0;
                while (n < k.Length && n < 128 && (char.IsLetterOrDigit(k[n]) ||
                       k[n] == '_' || k[n] == '.' || k[n] == '-')) n++;
                if (n > 0) def = k.Substring(0,n);
            }
            var owner = declaring?.Assembly ?? runtime?.Assembly;
            var text = Clean((string)label.GetValue(obj));
            cell = new Cell {
                times = (double[])times.GetValue(obj), hits = (int[])hits.GetValue(obj),
                children = (double[])children.GetValue(obj),
                row = new Row(k, new[] { owner == null ? "" : Clean(package(owner),128),
                    text.Length > 0 ? text : Clean(k), Clean(full), def,
                    def.Length == 0 ? "" : Clean(defOwner(def),128), Clean(runtime?.FullName),
                    runtime == null ? "" : Clean(package(runtime.Assembly),128),
                    m == null || patches == null ? "" : Clean(patches(m),192) })
            };
            if (cached.Count < 8192) cached[obj] = cell;
            return cell;
        }

        void ReadPending(int newer = 0)
        {
            if (pending.Count == 0) return;
            var source = (IDictionary)profiles.GetValue(null);
            var iter = source.GetEnumerator();
            try
            {
                while (iter.MoveNext())
                {
                    var obj = iter.Value;
                    if (obj == null || empty?.GetValue(obj) is true) continue;
                    var cell = Resolve(obj);
                    int capacity = cell.times.Length;
                    if (capacity == 0 || cell.hits.Length != capacity || cell.children.Length != capacity)
                        throw new InvalidDataException("Dubs ring layout");
                    int end = (int)(uint)index.GetValue(obj);
                    int n = Math.Min(capacity - newer, pending.Count);
                    for (int ago = 1; ago <= n; ago++)
                    {
                        int i = (end + capacity - newer - ago) % capacity;
                        if (cell.hits[i] <= 0) continue;
                        int us = Micros(cell.times[i]);
                        int own = Math.Max(0, us - Micros(cell.children[i]));
                        pending[pending.Count-ago].values.Add((cell.row,us,cell.hits[i],own));
                    }
                }
            }
            finally { (iter as IDisposable)?.Dispose(); }
            foreach (var sample in pending) batch.Add(sample);
            lastRead = pending[pending.Count-1].at;
            pending.Clear();
        }

        void NativeSnapshot()
        {
            // Dubs replaces this rolling table from a worker. Never wait for it,
            // never recompute its spike heuristic, and never mix windows.
            object gate = sync.GetValue(null);
            if (gate == null || !Monitor.TryEnter(gate)) return;
            try
            {
                foreach (object log in (IEnumerable)logs.GetValue(null))
                {
                    string key = (string)logKey.GetValue(log);
                    if (string.IsNullOrEmpty(key)) continue;
                    double pct = (float)percent.GetValue(log)*100.0;
                    batch.rawStats[key] = new double[] { 0, Micros((double)average.GetValue(log)),
                        Micros((float)max.GetValue(log)), (float)calls.GetValue(log),
                        (int)logEntries.GetValue(log), (int)spikes.GetValue(log),
                        double.IsFinite(pct) ? pct : 0, Micros((double)self.GetValue(log)) };
                    if (batch.rawStats.Count >= 512) break;
                }
            }
            finally { Monitor.Exit(gate); }
        }

        void Emit(bool native)
        {
            if (batch != null && batch.Count != 0)
            {
                if (native) NativeSnapshot();
                send(batch);
                lastEmit = batch.end;
            }
            batch = null;
        }

        internal void Flush()
        {
            ReadPending();
            Emit(true);
        }

        internal void Stop(string state)
        {
            // A closed or changed Dubs tab clears its arrays. Do not read new
            // contents under the previous tab's title.
            if (batch != null) batch.lost += pending.Count;
            pending.Clear();
            Emit(false);
            cached.Clear();
            current = null;
            State = state;
            Page = Area = "";
        }

        internal bool Poll(long now, string click)
        {
            if ((bool)paused.GetValue(null))
            {
                if (current != null) Flush();
                Stop("paused"); return false;
            }
            if (!(bool)running.GetValue(null)) { Stop("closed"); return false; }
            object e = entry.GetValue(null);
            if (e == null) { Stop("select"); return false; }
            long next = (long)cycle.GetValue(null);
            int recorded = (int)count.GetValue(null);
            if (e != current)
                mode = (entryType.GetValue(e) as Type)?.GetField("ByDef",Flags | BindingFlags.IgnoreCase);
            bool useDef = mode?.IsStatic == true && mode.FieldType == typeof(bool) && (bool)mode.GetValue(null);
            if (current != e || byDef != useDef || next < previous || recorded < previousCount)
            {
                Stop("waiting");
                current = e; byDef = useDef;
                var t = entryType.GetValue(e) as Type;
                string cat = category.GetValue(e)?.ToString();
                Area = cat == "Tick" ? "tick" : cat == "GUI" ? "gui" : cat == "Patches" ? "patch" :
                       cat == "Update" ? (t?.Name.Contains("Draw") == true ? "draw" : "update") : "other";
                Page = Clean((string)name.GetValue(e), 96);
                if (Page.Length == 0) Page = Clean(t?.Name ?? cat,96);
                if (byDef) Page += " · By Def";
                previous = next;
                previousCount = recorded;
                lastEmit = lastRead = now;
                return false;
            }
            if (next == previous) return false;
            var roots = (double[])rootTimes.GetValue(null);
            int end = (int)(uint)rootIndex.GetValue(null);
            int n = (int)Math.Min(Math.Min(next-previous,recorded),Math.Min(roots.Length,240));
            // If Dubs wrapped while this observer was suspended, old pending
            // indices no longer belong to their original cycles. Drop them.
            if (pending.Count + (next-previous) > roots.Length && pending.Count != 0)
            {
                batch.lost += pending.Count;
                pending.Clear();
            }
            if (batch != null && batch.Count + pending.Count + n > 240)
            {
                // The Dubs cursor is already past the newly completed cycles.
                // Align the older pending values before splitting this block.
                ReadPending(n);
                Emit(false);
            }
            batch ??= new Batch { area=Area, page=Page };
            batch.lost += (int)Math.Min(100000000,next-previous-n);
            bool urgent = !string.IsNullOrEmpty(click);
            for (int ago= n; ago>0; --ago)
            {
                int us = Micros(roots[(end+roots.Length-ago)%roots.Length]);
                pending.Add(new Sample(Math.Min(cached.Count,2048)) { at=now, root=us, cycle=next-ago+1, click=ago==1 ? click ?? "" : "" });
                urgent |= us >= 50000;
            }
            previous = next;
            previousCount = recorded;
            if (now-lastRead >= (cached.Count > 400 ? 50 : 120) || urgent || pending.Count >= 64) ReadPending();
            if (now-lastEmit >= 1000 || batch.Count >= 200) Flush();
            State = "active";
            return n != 0;
        }
    }

    internal sealed class SessionWriter
    {
        readonly string root, session;
        string path;
        int sequence, blocks;
        const int MaxSegment = 8 * 1024 * 1024;
        internal SessionWriter(string folder)
        {
            root = Directory.CreateDirectory(folder).FullName;
            CheckDirectory();
            session = DateTime.UtcNow.ToString("yyyyMMddHHmmssfff", CultureInfo.InvariantCulture) +
                      "-" + Environment.ProcessId.ToString(CultureInfo.InvariantCulture);
        }

        void CheckDirectory()
        {
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0) throw new IOException("link");
        }

        // Limit only RimCrow's own generated binary segments. Never walk subdirectories.
        void Rotate()
        {
            var files = Directory.GetFiles(root, "*.rcp");
            Array.Sort(files, StringComparer.Ordinal);
            int retained = 0;
            for (int i = files.Length - 1; i >= 0; --i)
            {
                try
                {
                    var f = new FileInfo(files[i]);
                    if (!Regex.IsMatch(f.Name, @"^[0-9]{17}-[0-9]{1,12}-[0-9]{6}\.rcp\z") ||
                        (f.Attributes & FileAttributes.ReparsePoint) != 0 || f.Length < 24 ||
                        f.Length > MaxSegment) continue;
                    using (var reader = new BinaryReader(File.Open(f.FullName, FileMode.Open, FileAccess.Read, FileShare.ReadWrite)))
                        if (reader.ReadUInt32() != 0x31444352) continue;
                    if (++retained > 15) f.Delete();
                }
                catch (IOException) {}
                catch (UnauthorizedAccessException) {}
            }
            path = Path.Combine(root, session + "-" + (++sequence).ToString("D6", CultureInfo.InvariantCulture) + ".rcp");
            blocks = 0;
        }

        internal void Status(long at, string state, string area, string page)
        {
            CheckDirectory();
            string live = Path.Combine(root, "bridge.rcstate");
            if (File.Exists(live))
            {
                var f = new FileInfo(live);
                if ((f.Attributes & FileAttributes.ReparsePoint) != 0 || f.Length > 4096 ||
                    !File.ReadAllText(live).StartsWith("RCD1\n", StringComparison.Ordinal)) return;
            }
            string tmp = Path.Combine(root, session + "-" + Guid.NewGuid().ToString("N") + ".tmp");
            bool created = false;
            try
            {
                using (var stream = new FileStream(tmp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    created = true;
                    var bytes = Encoding.UTF8.GetBytes("RCD1\n" + JsonSerializer.Serialize(new { at, session, state, area, page }));
                    stream.Write(bytes,0,bytes.Length);
                }
                File.Move(tmp,live,true);
            }
            catch (IOException) { if (created && File.Exists(tmp)) File.Delete(tmp); }
        }

        internal void Write(Batch data)
        {
            data.Prepare();
            using var compressed = new MemoryStream();
            using (var gzip = new GZipStream(compressed, CompressionLevel.Fastest, true))
                JsonSerializer.Serialize(gzip, data);
            if (compressed.Length > 2 * 1024 * 1024) throw new IOException("oversize block");
            byte[] page = Encoding.UTF8.GetBytes(data.area + "\t" + data.page);
            CheckDirectory();
            if (path == null || blocks >= 60 || new FileInfo(path).Length + 26 + page.Length + compressed.Length > MaxSegment)
                Rotate();
            if (blocks > 0 && (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("link");
            using var file = new FileStream(path, blocks == 0 ? FileMode.CreateNew : FileMode.Append,
                                            FileAccess.Write, FileShare.Read | FileShare.Delete);
            using var header = new BinaryWriter(file);
            header.Write(0x31444352); // RCD1
            header.Write((int)compressed.Length);
            header.Write(data.end);
            header.Write(data.peak);
            header.Write(data.clicks);
            header.Write((ushort)page.Length);
            header.Write(page);
            compressed.Position = 0;
            compressed.CopyTo(file);
            blocks++;
        }
    }
}
