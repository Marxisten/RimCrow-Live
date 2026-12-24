"""Test real response bodies and isolate the managed Workshop download route from Steam."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import requests
from urllib3.exceptions import HTTPError as TransportError

from backend.managers.mgr_network import network_mgr, PROXY_ENV_KEYS
from backend.managers.mod_trash import mod_trash, path_key
from backend.settings import settings, TOOLS_DIR

# Public SteamCMD bootstrap, byte range only. Not an assertion about any item's permissions.
SAMPLE_URL = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip"
SAMPLE_BYTES = 65536
# A small public RimWorld item. Used only for an explicit, disposable transfer test.
TEST_ITEM = "3679611484"
# SteamRE DepotDownloader 3.4.0 windows-x64. Always verify before executing a sidecar.
ENGINE_SHA256 = "6281279efce8f1e20db9532a58e42382f81afb9e3827a8b965ffcb43fbe4531f"


class SteamChannel:
    def __init__(self):
        self.engine = TOOLS_DIR / "depotdownloader" / "DepotDownloader.exe"
        self._cache = {}
        self._lock = threading.Lock()
        self._probes = {}
        self._retry_after = {}

    def ready(self):
        try:
            with self.engine.open("rb") as f:
                digest = sha256()
                for data in iter(lambda: f.read(1024 * 1024), b""):
                    digest.update(data)
                return digest.hexdigest() == ENGINE_SHA256
        except OSError:
            return False

    @staticmethod
    def proxy():
        network = settings.config.network
        if not network.use_proxy_on_steamcmd:
            return ""
        hosts = ("steamcdn-a.akamaihd.net", "api.steampowered.com", "steamcontent.com")
        if network_mgr.uses_system_proxy():
            # 下载器只接收一个代理；目标适用不同规则时不能强行覆盖系统直连例外。
            routes = {network_mgr.request_route("https://" + host + "/")["proxy_url"] for host in hosts}
            return routes.pop() if len(routes) == 1 else ""
        url = network_mgr.get_proxy_url()
        if not url or urlsplit(url).username or urlsplit(url).password:
            return ""
        if any(network_mgr._host_matches_bypass(host, network.proxy.bypass_list)
               for host in hosts):
            return ""
        return url

    @staticmethod
    def process_env(proxy):
        env = {k: v for k, v in os.environ.items() if k.lower() not in PROXY_ENV_KEYS}
        # The downloader's HTTPS client opens its own CONNECT tunnel to the configured
        # proxy. No machine-level proxy, certificates, hosts entries or listener changes.
        env.update(HTTP_PROXY=proxy, HTTPS_PROXY=proxy, ALL_PROXY=proxy)
        return env

    @staticmethod
    def _read_sample(proxy):
        start = time.monotonic()
        count = 0
        try:
            with requests.Session() as session:
                session.trust_env = False
                with session.get(SAMPLE_URL, stream=True, allow_redirects=False,
                                 proxies={"https": proxy} if proxy else {}, timeout=(2.5, 3),
                                 headers={"Range": f"bytes=0-{SAMPLE_BYTES-1}", "Accept-Encoding": "identity"}) as r:
                    if r.status_code in (200, 206):
                        data = r.raw.read(SAMPLE_BYTES)
                        if len(data) == SAMPLE_BYTES and data.startswith(b"PK\x03\x04"):
                            count = len(data)
        except (requests.RequestException, TransportError, OSError, ValueError):
            pass
        return count, round((time.monotonic() - start) * 1000)

    def measure(self, proxy, force=False):
        with self._lock:
            lock = self._probes.setdefault(proxy, threading.Lock())
        with lock:
            cached = self._cache.get(proxy)
            if not force and cached and time.monotonic() < cached[0]:
                return cached[1]
            with ThreadPoolExecutor(max_workers=3) as pool:
                pairs = list(pool.map(self._read_sample, [proxy] * 3))
            times = [elapsed for count, elapsed in pairs if count]
            n = len(times)
            state = "unavailable" if not n else "unstable" if n < 3 or max(times) > 3500 else "stable"
            result = dict(state=state, successes=n, samples=len(pairs), bytes=sum(nbytes for nbytes, _ in pairs),
                          avg_ms=round(sum(times) / n) if n else None, worst_ms=max(times, default=None))
            self._cache[proxy] = (time.monotonic() + (120 if n else 20), result)
            return result

    def can_try(self):
        return time.monotonic() >= self._retry_after.get(self.proxy(), 0)

    def preflight(self, force=False, verify_item=False):
        proxy = self.proxy()
        ready = self.ready()
        cooling_down = not self.can_try()
        with ThreadPoolExecutor(max_workers=2) as pool:
            direct = pool.submit(self.measure, "", force)
            proxied = pool.submit(self.measure, proxy, force) if proxy else None
            report = dict(direct=direct.result(), proxy=proxied.result() if proxied else None,
                          engine=ready, enabled=bool(proxy and ready and not cooling_down), cooldown=cooling_down)
        if verify_item and ready and proxy:
            start = time.monotonic()
            with tempfile.TemporaryDirectory(prefix="rimcrow-test-") as temp:
                status = self.transfer(TEST_ITEM, Path(temp) / TEST_ITEM, timeout=55)
            report["workshop"] = dict(status=status, elapsed_ms=round((time.monotonic() - start) * 1000))
            report["cooldown"] = time.monotonic() < self._retry_after.get(proxy, 0)
            report["enabled"] = not report["cooldown"]
        return report

    def transfer(self, wid, destination, cancelled=lambda: False, timeout=180):
        """Publish only a complete, validated, previously absent managed Mod."""
        destination = Path(destination)
        if not wid.isascii() or not wid.isdigit() or not 0 < len(wid) <= 20 or destination.name != wid:
            return "invalid"
        if cancelled():
            return "cancelled"
        if path_key(destination) in mod_trash.blocked_paths():
            return "trash"
        if os.path.lexists(destination):
            return "exists"
        proxy = self.proxy()
        if not proxy or not self.ready():
            return "unavailable"
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".rimcrow-incoming-") as tmp:
                folder = Path(tmp) / "item"
                result = self._run(wid, folder, proxy, cancelled, timeout)
                if result in ("timeout", "failed"):
                    self._retry_after[proxy] = time.monotonic() + 120
                elif result == "ok":
                    self._retry_after.pop(proxy, None)
                if result != "ok":
                    return result
                if cancelled():
                    return "cancelled"
                about = folder / "About"
                xml = about / "About.xml"
                if not xml.is_file() or not xml.resolve().is_relative_to(folder.resolve()):
                    return "invalid"
                root = ET.parse(xml).getroot()
                if root.tag.lower() != "modmetadata" or not any(
                        x.tag.lower() == "packageid" and (x.text or "").strip() for x in root):
                    return "invalid"
                wid_file = about / "PublishedFileId.txt"
                if not wid_file.exists():
                    wid_file.write_text(wid, encoding="ascii")
                # Keep the downloader's metadata out of the user's Mod.
                metadata = folder / ".DepotDownloader"
                if metadata.is_dir() and metadata.resolve().parent == folder.resolve():
                    shutil.rmtree(metadata)
                if path_key(destination) in mod_trash.blocked_paths():
                    return "trash"
                if os.path.lexists(destination):
                    return "exists"
                folder.rename(destination)
                return "ok"
        except (ET.ParseError, ValueError, LookupError):
            return "invalid"
        except OSError:
            return "disk"

    def _run(self, wid, folder, proxy, cancelled, timeout):
        # Anonymous public downloads only. Keep progress private and bound idle time.
        args = [str(self.engine), "-app", "294100", "-pubfile", wid, "-dir", str(folder),
                "-max-downloads", "4", "-validate"]
        with tempfile.TemporaryFile() as output:
            with subprocess.Popen(args, cwd=folder.parent, env=self.process_env(proxy),
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                                  stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT) as proc:
                started = last_progress = time.monotonic()
                last_size, transferring = 0, False
                while proc.poll() is None:
                    now = time.monotonic()
                    size = os.fstat(output.fileno()).st_size
                    if size > last_size:
                        # Connection retries also print output. Only payload progress may
                        # reset the idle timeout. Never read or log client credentials.
                        if not transferring and folder.is_dir():
                            transferring = any(p.name != ".DepotDownloader" for p in folder.iterdir())
                        if transferring:
                            last_progress = now
                        last_size = size
                    stop = cancelled()
                    login_timeout = not transferring and now - started >= min(timeout, 40)
                    if stop or login_timeout or now - last_progress >= timeout:
                        proc.kill()
                        proc.wait()
                        return "cancelled" if stop else "timeout"
                    time.sleep(.25)
                if proc.returncode == 0:
                    return "ok"
                output.seek(max(0, os.fstat(output.fileno()).st_size - 8192))
                tail = output.read().lower()
                if any(reason in tail for reason in (b"access denied", b"accessdenied", b"file not found",
                                                     b"filenotfound", b"not available for download")):
                    return "unavailable_item"
                return "failed"


steam_channel = SteamChannel()
