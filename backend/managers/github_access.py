"""GitHub 订阅的认证、额度保护及公开仓库的浏览缓存。"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit

import requests

from backend.utils.json_io import write_json_atomic
from backend.utils.redaction import fingerprint_secret


class GithubApiError(RuntimeError):
    """GitHub 远端访问失败。"""


class GithubRateLimitError(GithubApiError):
    """GitHub API 限流。"""


class GithubUnavailable(GithubApiError):
    """此次请求应使用公开网页。"""


def _number(value):
    text = str(value).strip()
    return int(text) if re.fullmatch(r"\d{1,12}", text) else None


def _retry_at(headers, now):
    retry = headers.get("Retry-After")
    seconds = _number(retry)
    if seconds is not None:
        return now + seconds
    if isinstance(retry, str):
        try:
            return int(parsedate_to_datetime(retry).timestamp())
        except (ValueError, TypeError, OverflowError):
            pass
    return 0


class GithubAccess:
    """同一客户端共享状态。每次只在官方 API 请求上附加凭据，不在 Session 上设置。"""

    _send_lock = threading.Lock()
    _state_lock = threading.RLock()
    _states = {}
    _fields = ("authenticated", "login", "limit", "remaining", "reset_at", "retry_at", "checked_at", "state")

    def __init__(self, root: Path, token: str, *, preview=False):
        self._token = str(token or "").strip()
        self._path = root / ("quota-" + fingerprint_secret(self._token, length=24) + ".json")
        self._preview = preview

    def status(self):
        if not self._token:
            return {"mode": "web", "state": "missing", "authenticated": False}
        with self._state_lock:
            if self._path not in self._states:
                data = {}
                try:
                    obj = json.loads(self._path.read_text(encoding="utf-8"))
                    if isinstance(obj, dict):
                        data = {k: obj[k] for k in self._fields if k in obj}
                except (OSError, ValueError):
                    pass
                self._states[self._path] = data
            data = self._states[self._path].copy()
        now = int(time.time())
        if data.get("retry_at") and (_number(data["retry_at"]) or 0) <= now:
            data.update(state="unchecked", retry_at=None)
        if data.get("reset_at") and (_number(data["reset_at"]) or 0) <= now:
            data.update(remaining=None, reset_at=None)
        data.setdefault("state", "unchecked")
        data.setdefault("authenticated", False)
        data["mode"] = "web" if data.get("retry_at") or data["state"] == "invalid" else "api"
        return data

    def _save(self, status):
        data = {k: status[k] for k in self._fields if k in status}
        data["checked_at"] = int(time.time())
        with self._state_lock:
            self._states[self._path] = data
            if not self._preview:
                try:
                    write_json_atomic(self._path, data)
                except OSError:
                    pass  # 只读目录仍有内存保护。

    def request(self, session, url, *, headers, probe=False, **kwargs):
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc.lower() != "api.github.com":
            raise GithubUnavailable("GitHub 认证仅用于官方 API")
        with self._send_lock:
            status = self.status()
            if status["state"] == "limited":
                raise GithubRateLimitError("GitHub API 限流，已转到网页")
            if not self._token or (status["mode"] != "api" and not probe):
                raise GithubUnavailable("GitHub 订阅使用网页和直链")
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,512}", self._token):
                self._save({"state": "invalid", "authenticated": False})
                raise GithubUnavailable("GitHub Token 格式错误")
            auth_headers = {**headers, "Authorization": "Bearer " + self._token}
            try:
                response = session.get(url, headers=auth_headers, allow_redirects=False, **kwargs)
            except requests.RequestException:
                self._save({**status, "state": "offline", "retry_at": int(time.time()) + 60})
                raise GithubUnavailable("无法连接 GitHub API") from None
            now = int(time.time())
            fields = getattr(response, "headers", {}) or {}
            for key, field in [("limit", "Limit"), ("remaining", "Remaining"), ("reset_at", "Reset")]:
                value = _number(fields.get("X-RateLimit-" + field))
                if value is not None:
                    status[key] = value
            code = response.status_code
            if code == 401:
                self._save({"state": "invalid", "authenticated": False})
                raise GithubUnavailable("GitHub Token 无效或已过期")
            if 200 <= code < 300:
                if probe:
                    try:
                        login = response.json().get("login")
                    except (ValueError, AttributeError):
                        login = None
                    if not isinstance(login, str) or not re.fullmatch(r"[\w.-]{1,100}", login) or login == self._token:
                        self._save({"state": "offline", "authenticated": False, "retry_at": now + 60})
                        raise GithubUnavailable("GitHub 身份响应异常")
                    status["login"] = login
                status.update(state="ok", authenticated=True, retry_at=None)
            retry_at = _retry_at(fields, now)
            exhausted = status.get("remaining") == 0
            limited = exhausted or code == 429 or (code == 403 and (
                retry_at or "rate limit" in str(getattr(response, "text", ""))[:1024].lower()))
            if limited:
                reset = (status.get("reset_at") or 0) if exhausted else 0
                until = max(retry_at, reset)
                status.update(state="limited", retry_at=until if until > now else now + 60)
                self._save(status)
                if code >= 400:
                    raise GithubRateLimitError("GitHub API 限流，已转到网页")
            elif code == 403 or code >= 500 or 300 <= code < 400 or (probe and code >= 400):
                status.update(state="forbidden" if code == 403 else "offline", retry_at=now + 60)
                self._save(status)
                raise GithubUnavailable("GitHub API 暂不可用")
            else:
                self._save(status)
            return response


class GithubBrowserCache:
    """仅持久化公开仓库展示数据。下载、分支校验及更新检查不读取此缓存。"""

    FRESH = 900
    MAX_AGE = 7 * 86400
    MAX_BYTES = 2 * 1024 * 1024
    _lock = threading.Lock()
    _next_cleanup = 0

    def __init__(self, root, *parts):
        key = hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()
        self.path = root / "browse" / (key + ".json")

    def read(self):
        try:
            if self.path.stat().st_size > self.MAX_BYTES:
                return None
            data = json.loads(self.path.read_text(encoding="utf-8"))
            age = time.time() - data["cached_at"]
            if not 0 <= age <= self.MAX_AGE or not isinstance(data["info"], dict) or not isinstance(data["readme"], dict):
                return None
            data.update(cache_hit=True, stale=age >= self.FRESH)
            return data
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def save(self, result):
        data = {**result, "cached_at": int(time.time())}
        if len(json.dumps(data, ensure_ascii=False).encode()) > self.MAX_BYTES:
            return
        try:
            write_json_atomic(self.path, data, indent=None)
            with self._lock:
                if time.monotonic() < type(self)._next_cleanup:
                    return
                type(self)._next_cleanup = time.monotonic() + 900
                entries = sorted(self.path.parent.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                size = 0
                for path in entries:
                    if not re.fullmatch(r"[a-f0-9]{64}\.json", path.name):
                        continue
                    stat = path.stat()
                    size += stat.st_size
                    if time.time() - stat.st_mtime > self.MAX_AGE or size > 64 * 1024 * 1024:
                        path.unlink(missing_ok=True)
        except OSError:
            pass
