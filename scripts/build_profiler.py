"""Build only the optional RimWorld 1.7 profiler. Game DLLs are references only."""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile

from build_timing import ROOT, dotnet_folder


def compile_profiler(folder, output, test=False):
    refs = ["System.Private.CoreLib", "System.Runtime", "System.Collections", "System.Collections.Concurrent",
            "System.Console", "System.Threading", "System.Threading.Thread", "System.Threading.ThreadPool",
            "System.Text.Json", "System.Text.RegularExpressions", "System.Memory", "System.Runtime.Extensions",
            "System.IO.FileSystem", "System.Text.Encoding.Extensions", "System.Diagnostics.Process", "netstandard",
            "System.Reflection", "System.Reflection.Emit", "System.Reflection.Emit.ILGeneration",
            "System.Reflection.Primitives", "System.IO.Compression", "System.Linq", "System.Buffers"]
    sources = [ROOT / "scripts/ProfilerCore.cs"]
    if not test:
        refs += ["Assembly-CSharp", "UnityStubs", "Waylith", "Waylith.UnityCompat"]
        sources.append(ROOT / "scripts/RimCrowProfiler.cs")
    else:
        sources.append(ROOT / "tests/profiler_harness.cs")
    output.parent.mkdir(exist_ok=True, parents=True)
    subprocess.run(["dotnet", str(dotnet_folder("sdks") / "Roslyn/bincore/csc.dll"),
                    "-nologo", "-utf8output", "-noconfig", "-nostdlib+", "-optimize+", "-deterministic+",
                    "-target:" + ("exe" if test else "library"), "-out:" + str(output),
                    *["-r:" + str(folder / (name + ".dll")) for name in refs if (folder / (name + ".dll")).is_file()],
                    *map(str, sources)], check=True)


def test():
    runtime = dotnet_folder("runtimes")
    with tempfile.TemporaryDirectory() as home:
        runner = Path(home) / "MeterTests.dll"
        compile_profiler(runtime, runner, True)
        runner.with_suffix(".runtimeconfig.json").write_text(json.dumps({"runtimeOptions": {
            "tfm": "net" + runtime.name.rsplit(".", 1)[0],
            "framework": {"name": "Microsoft.NETCore.App", "version": runtime.name}}}), "utf8")
        subprocess.run(["dotnet", str(runner), home], check=True, timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--game-dir", type=Path)
    args = parser.parse_args()
    if args.test:
        test()
    if args.game_dir:
        compile_profiler(args.game_dir, ROOT / "build/sampling/RimCrowProfiler.dll")
    if not (args.test or args.game_dir):
        parser.error("Pass --test or --game-dir <RimWorld 1.7 directory>")
