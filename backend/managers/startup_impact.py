"""Read Loading Progress Scribe reports. All native values are milliseconds."""
from __future__ import annotations

from functools import lru_cache
import math
from pathlib import Path
import re

from .startup_tracking import epoch_ms, limited, live_stage, parse_xml, safe

MAX_REPORTS = 12
_MAX_XML = 16 * 1024 * 1024
_MAX_MS = 7 * 86400000
_ID = re.compile(r"[\w.-]{1,180}", re.UNICODE)


def package(value):
    clean = (value or "").strip().lower().removesuffix("_steam")
    return clean if _ID.fullmatch(clean) else ""


def _ms(value):
    n = float(value or "0")
    if not math.isfinite(n) or not 0 <= n <= _MAX_MS:
        raise ValueError("invalid time")
    return round(n, 3)


def _steps(node, name):
    keys = node.findall(name + "/keys/li")
    values = node.findall(name + "/values/li")
    if len(keys) != len(values) or len(keys) > 512:
        raise ValueError("invalid metric map")
    pairs = [[(key.text or "")[:96], _ms(item.text)] for key, item in zip(keys, values)]
    return sorted(pairs, key=lambda v: -v[1])[:24]


def read_report(path):
    doc = parse_xml(limited(path, _MAX_XML))
    node = doc.find("sessionData")
    if doc.tag != "StartupImpactSession" or node is None:
        raise ValueError("not a startup report")
    get = node.findtext
    saved = epoch_ms(get("savedAtUtcTicks") or "0")
    early = _ms(get("earlyLaunchTime"))
    loading = _ms(get("loadingTime"))
    menu = _ms(get("timeToMenu"))
    if saved <= 0 or loading <= 0 or len(node.findall("mods/li")) > 10000:
        raise ValueError("incomplete report")
    rows = []
    for item in node.iterfind("mods/li"):
        owner = package(item.findtext("modPackageId"))
        name = " ".join((item.findtext("modName") or "").split())[:180]
        rows.append(dict(owner=owner, name=name, ms=_ms(item.findtext("totalImpact")),
                         worker_ms=_ms(item.findtext("offThreadTotalImpact")),
                         steps=_steps(item, "metrics"), worker_steps=_steps(item, "offThreadMetrics")))
    stages = [dict(name=(s.findtext("stage") or "")[:96], ms=_ms(s.findtext("wallMs")),
                   attributed=_ms(s.findtext("attributedMs"))) for s in node.findall("stageTimings/li")[:256]]
    # savedAtUtcTicks is captured at FinishLoading, not at MarkMenuReached.
    started = round(saved - early - loading)
    return dict(id="lp-" + str(saved), started=started, kind="native", early_ms=early,
                loading_ms=loading, menu_ms=menu, elapsed_ms=round(early + max(menu, loading), 3),
                count=int(get("modsLoaded") or len(rows)), base_ms=_ms(get("totalImpact")),
                hooks=(get("harmonyHooksTimed") or "").lower() == "true",
                stages=stages, mods=rows, signals={})


@lru_cache(maxsize=16)
def _cached(path, size, mtime):
    return read_report(path)


def reports(root, *, history_limit=MAX_REPORTS):
    paths = []
    skipped = 0
    try:
        current = safe(root, root / "StartupImpactData.xml")
        if current.is_file():
            paths.append(current)
        folder = safe(root, root / "StartupImpactSessions")
        if folder.is_dir():
            # index.xml includes interrupted starts with no measurements.
            paths.extend(sorted((f for f in folder.glob("*.xml")
                                 if f.name.lower() != "index.xml" and not f.is_symlink()),
                                key=lambda f: (f.stat().st_mtime_ns, f.name), reverse=True)[:history_limit])
    except (OSError, RuntimeError, ValueError):
        skipped += 1
    sessions = {}
    for path in paths:
        try:
            stat = safe(root, path).stat()
            data = _cached(path, stat.st_size, stat.st_mtime_ns)
            sessions[data["id"]] = dict(data)
        except (ValueError, OSError, OverflowError, RuntimeError):
            skipped += 1
    return list(sessions.values()), skipped


def idle_progress(root, process_started):
    """Read just this launch, without scanning the log history or the mod library."""
    if not process_started:
        return None
    root = Path(root)
    live = live_stage(root, True, process_started)
    if live and live["state"] == "loading":
        return live
    try:
        path = safe(root, root / "StartupImpactData.xml")
        stat = path.stat()
        if stat.st_mtime < process_started:
            return None
        report = _cached(path, stat.st_size, stat.st_mtime_ns)
        # Without earlyLaunchTime older builds time the loading part only.
        if abs(report["started"] / 1000 - process_started) > (15 if report["early_ms"] else 120):
            return None
        leaders = sorted((r for r in report["mods"] if r["ms"] > 0 and (r["name"] or r["owner"])),
                         key=lambda r: -r["ms"])[:3]
        return dict(state="ready", elapsed_ms=report["elapsed_ms"], menu=bool(report["menu_ms"]),
                    leaders=[dict(name=(r["name"] or r["owner"])[:86], ms=r["ms"]) for r in leaders])
    except (OSError, ValueError, OverflowError, RuntimeError):
        return None


def idle_display(sample):
    """Small text-only payload shared by the suspended browser and the native idle page."""
    from backend.i18n.messages import tr
    if not sample:
        return None
    if sample["state"] == "loading":
        stage = sample["stage"]
        title = {
            "Initializing": tr("startup.initial", "准备加载"),
            "LoadingModClasses": tr("startup.init", "初始化 Mod"),
            "LoadModXml": tr("startup.xml", "读取 Mod XML"),
            "CombineIntoUnifiedXml": tr("startup.unify", "合并 XML"),
            "ErrorCheckPatches": tr("startup.check", "检查补丁"),
            "ApplyPatches": tr("startup.apply", "应用 XML 补丁"),
            "ParseAndProcessXml": tr("startup.parse", "解析 XML"),
            "XmlInheritanceResolve": tr("startup.inherit", "处理 XML 继承"),
            "LoadingDefs": tr("startup.defs", "处理 Def 定义"),
            "GenerateImpliedDefs": tr("startup.generate", "生成隐式定义"),
            "ErrorCheckAllDefs": tr("startup.defCheck", "检查定义"),
            "StaticConstructorOnStartupCallAll": tr("startup.static", "静态初始化"),
            "AtlasBaking": tr("startup.atlas", "生成纹理图集"),
            "GarbageCollection": tr("startup.gc", "回收内存"),
            "Finished": tr("startup.finished", "完成加载"),
        }.get(stage, stage)
        if "Language" in stage:
            title = tr("startup.language", "加载语言数据")
        elif "CrossReferences" in stage:
            title = tr("startup.refs", "解析跨文件引用")
        elif stage.startswith("ExecuteToExecuteWhenFinished"):
            title = tr("startup.deferred", "执行延后任务")
        title = tr("startup.loading", "游戏启动中") + " · " + title
    else:
        title = tr("startup.menu", "到主菜单") if sample["menu"] else tr("startup.loaded", "主体加载完成")
    minutes, seconds = divmod(int(sample["elapsed_ms"] / 1000), 60)
    return dict(state=sample["state"], title=title, clock=f"{minutes:02d}:{seconds:02d}",
                leaders=[dict(name=r["name"], time=(f'{r["ms"]/1000:.1f} s' if r["ms"] >= 1000
                                                    else f'{r["ms"]:.1f} ms'))
                         for r in sample.get("leaders", ())])
