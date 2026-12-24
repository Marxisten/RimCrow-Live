"""Compile the optional 1.7 frame listener locally. Only the RimCrow DLL is bundled."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def dotnet_folder(mode):
    values = subprocess.check_output(["dotnet", "--list-" + mode], encoding="utf8")
    matches = re.findall(r"^" + ("Microsoft.NETCore.App " if mode == "runtimes" else "")
                         + r"(\d+\.\d+\.\d+) \[(.+?)\]$", values, re.MULTILINE)
    version, base = max(matches, key=lambda x: tuple(map(int, x[0].split("."))))
    return Path(base) / version


def compile_timing(folder, output, test=False):
    compiler = dotnet_folder("sdks") / "Roslyn/bincore/csc.dll"
    refs = ["System.Private.CoreLib", "System.Runtime", "System.Collections", "System.Collections.Concurrent",
            "System.Console", "System.Threading", "System.Threading.Thread", "System.Threading.ThreadPool",
            "System.Text.Json", "System.Text.RegularExpressions", "System.Memory", "System.Runtime.Extensions",
            "System.IO.FileSystem", "System.Text.Encoding.Extensions", "System.Diagnostics.Process", "netstandard"]
    if not test:
        refs += ["Assembly-CSharp", "UnityStubs", "Waylith", "Waylith.UnityCompat"]
    output.parent.mkdir(exist_ok=True, parents=True)
    subprocess.run(["dotnet", str(compiler), "-nologo", "-noconfig", "-nostdlib+", "-optimize+", "-deterministic+",
                    "-target:" + ("exe" if test else "library"), "-out:" + str(output),
                    *["-r:" + str(folder / (name + ".dll")) for name in refs if (folder / (name + ".dll")).is_file()],
                    str(ROOT / "scripts/RimCrowTiming.cs"),
                    *([str(ROOT / "tests/timing_harness.cs")] if test else [])], check=True)


def test():
    runtime = dotnet_folder("runtimes")
    with tempfile.TemporaryDirectory() as home:
        runner = Path(home) / "Harness.dll"
        compile_timing(runtime, runner, True)
        runner.with_suffix(".runtimeconfig.json").write_text(json.dumps({"runtimeOptions": {
            "tfm": "net" + runtime.name.rsplit(".", 1)[0],
            "framework": {"name": "Microsoft.NETCore.App", "version": runtime.name}}}), "utf8")
        for flag in ("off", "on"):
            subprocess.run(["dotnet", str(runner), str(Path(home) / flag), flag], check=True, timeout=15)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true")
    parser.add_argument("--game-dir", type=Path)
    args = parser.parse_args()
    if args.test:
        test()
    if args.game_dir:
        compile_timing(args.game_dir, ROOT / "build/sampling/RimCrowTiming.dll")
    if not (args.test or args.game_dir):
        parser.error("Pass --test or --game-dir <RimWorld 1.7 directory>")
