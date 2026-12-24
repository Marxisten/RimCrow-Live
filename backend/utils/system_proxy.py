"""Read the current user's proxy settings. Never alter WinHTTP or the process environment."""
from __future__ import annotations

import ctypes as ct
import ipaddress
import os
import re
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import lru_cache
from urllib.parse import urlsplit
from urllib.request import getproxies


class _UserConfig(ct.Structure):
    _fields_ = [("detect", ct.c_int), ("pac", ct.c_void_p), ("proxy", ct.c_void_p), ("bypass", ct.c_void_p)]


class _AutoOptions(ct.Structure):
    _fields_ = [("flags", ct.c_uint32), ("detect", ct.c_uint32), ("pac", ct.c_wchar_p),
                ("reserved", ct.c_void_p), ("reserved2", ct.c_uint32), ("logon", ct.c_int)]


class _ProxyInfo(ct.Structure):
    _fields_ = [("access", ct.c_uint32), ("proxy", ct.c_void_p), ("bypass", ct.c_void_p)]


@lru_cache(maxsize=1)
def _winhttp():
    api = ct.WinDLL("winhttp", use_last_error=True)
    api.WinHttpGetIEProxyConfigForCurrentUser.argtypes = [ct.POINTER(_UserConfig)]
    api.WinHttpOpen.argtypes = [ct.c_wchar_p, ct.c_uint32, ct.c_wchar_p, ct.c_wchar_p, ct.c_uint32]
    api.WinHttpOpen.restype = ct.c_void_p
    api.WinHttpGetProxyForUrl.argtypes = [ct.c_void_p, ct.c_wchar_p, ct.POINTER(_AutoOptions), ct.POINTER(_ProxyInfo)]
    api.WinHttpCloseHandle.argtypes = [ct.c_void_p]
    return api


def _take_text(pointer):
    if not pointer:
        return ""
    try:
        return ct.wstring_at(pointer).strip()
    finally:
        ct.windll.kernel32.GlobalFree(ct.c_void_p(pointer))


def _automatic_route(url: str, pac: str):
    """A successful DIRECT result is distinct from failing to resolve a PAC file."""
    api = _winhttp()
    session = api.WinHttpOpen("RimCrow", 1, None, None, 0)  # WINHTTP_ACCESS_TYPE_NO_PROXY
    if not session:
        return None
    try:
        # WINHTTP_AUTOPROXY_CONFIG_URL / AUTO_DETECT (DHCP and DNS). No automatic credentials.
        options = _AutoOptions(2 if pac else 1, 0 if pac else 3, pac or None, None, 0, 0)
        info = _ProxyInfo()
        if not api.WinHttpGetProxyForUrl(session, url, ct.byref(options), ct.byref(info)):
            return None
        return _take_text(info.proxy), _take_text(info.bypass)
    finally:
        api.WinHttpCloseHandle(session)


def _endpoint(server: str, scheme: str) -> str:
    """Windows https=host:port specifies the destination protocol, usually over HTTP CONNECT."""
    routes = {}
    for entry in server.split(";"):
        key, equal, value = entry.strip().partition("=")
        key, value = (key.lower().strip(), value.strip()) if equal else ("all", key)
        if value:
            routes.setdefault(key, value)
    address = routes.get(scheme) or routes.get("all")
    if not address and routes.get("socks"):
        address = routes["socks"]
        if "://" not in address:
            address = "socks5://" + address
    if not address:
        return ""
    if "://" not in address:
        address = "http://" + address
    try:
        parsed = urlsplit(address)
        if not parsed.hostname or parsed.scheme not in {"http", "https", "socks5", "socks5h"}:
            return ""
        if parsed.port == 0 or parsed.username is not None or parsed.password is not None:
            return ""
        if parsed.path not in {"", "/"} or parsed.query or parsed.fragment or any(c.isspace() for c in parsed.netloc):
            return ""
        return f"{parsed.scheme}://{parsed.netloc}"
    except ValueError:
        return ""


def _bypassed(parsed, rules: str) -> bool:
    host = (parsed.hostname or "").lower().rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        if ipaddress.ip_address(host).is_loopback:
            return True
    except ValueError:
        pass
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    for rule in re.split(r"[;,\s]+", rules.lower()):
        if not rule:
            continue
        if rule == "<local>" and "." not in host and ":" not in host:
            return True
        if "://" in rule:
            scheme, rule = rule.split("://", 1)
            if parsed.scheme != scheme:
                continue
        rule = rule.replace("[", "").replace("]", "")
        if fnmatchcase(host, rule) or fnmatchcase(f"{host}:{port}", rule):
            return True
    return False


@dataclass(frozen=True)
class SystemProxy:
    server: str = ""
    bypass: str = ""
    pac: str = ""
    detect: bool = False
    readable: bool = True

    def status(self):
        # Do not return bypass domains, configuration script URLs or authentication data to the UI.
        return {"http": _endpoint(self.server, "http"), "https": _endpoint(self.server, "https"),
                "automatic": bool(self.pac or self.detect), "readable": self.readable}

    def resolve(self, url: str) -> tuple[str, bool]:
        parsed = urlsplit(url)
        if _bypassed(parsed, self.bypass):
            return "", True
        server = self.server
        if (self.pac or self.detect) and parsed.hostname and parsed.scheme in {"http", "https"}:
            # Keep query strings and credentials out of auto-configuration requests.
            origin = parsed.netloc.rsplit("@", 1)[-1]
            target = parsed._replace(netloc=origin, query="", fragment="").geturl()
            auto = _automatic_route(target, self.pac)
            if auto is not None:
                server, rules = auto
                if _bypassed(parsed, rules):
                    return "", True
        return _endpoint(server, parsed.scheme or "https"), False


def read_system_proxy() -> SystemProxy:
    if os.name == "nt":
        result = _UserConfig()
        if _winhttp().WinHttpGetIEProxyConfigForCurrentUser(ct.byref(result)):
            return SystemProxy(_take_text(result.proxy), _take_text(result.bypass),
                               _take_text(result.pac), bool(result.detect))
        return SystemProxy(readable=ct.get_last_error() == 2)  # No settings saved yet.
    proxies = getproxies()
    entries = [f"{scheme}={proxies[scheme]}" for scheme in ("http", "https", "all") if proxies.get(scheme)]
    return SystemProxy(";".join(entries), proxies.get("no", ""))
