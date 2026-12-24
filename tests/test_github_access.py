"""GitHub 订阅。只在 HTTP 边界模拟响应，不访问在线凭据或真实订阅。"""
import json
import time
from unittest.mock import Mock
from urllib.parse import urlparse

import pytest
import requests

from backend.managers import mgr_github as gh
from backend.settings import AppConfig, settings
from backend.utils.secret_store import SecretStore, SecretStoreError
from backend.utils.redaction import redact_sensitive_data

URL = "https://github.com/team/mod"
API = "https://api.github.com/repos/team/mod"
KEY = "test-only-placeholder"
SHA = "a" * 40
TAG = "b" * 40


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    monkeypatch.setattr(settings, "config", AppConfig())


def reply(code=200, body=None, headers=None):
    r = requests.Response()
    r.status_code = code
    r._content = (json.dumps(body) if not isinstance(body, str) else body).encode()
    r._content_consumed = True
    r.headers.update(headers or {})
    return r


def refs():
    lines = ["# service=git-upload-pack", f"{SHA} HEAD\0symref=HEAD:refs/heads/main",
             f"{SHA} refs/heads/main", f"{TAG} refs/tags/main", f"{SHA} refs/tags/main^{{}}"]
    return "".join(f"{len(line)+5:04x}{line}\n" for line in lines) + "0000"


@pytest.fixture
def library(monkeypatch, tmp_path):
    monkeypatch.setattr(settings.config, "github_token", "", raising=False)
    monkeypatch.setattr(settings.config, "github_mirror_id", "direct")
    monkeypatch.setattr(gh, "GITHUB_SUBSCRIPTION_CACHE", tmp_path, raising=False)
    monkeypatch.setattr(gh.GithubManager, "_response_cache", {})
    monkeypatch.setattr(gh.GithubModRecord, "get_or_none", lambda **kwargs: None)
    calls = []
    responses = {}

    def get(_session, url, **kw):
        calls.append((url, kw))
        if urlparse(url).hostname != "api.github.com":
            assert "Authorization" not in kw.get("headers", {})
        if url in responses:
            value = responses[url]
            if isinstance(value, Exception):
                raise value
            return value
        if url == URL:
            return reply(body='{"defaultBranch":"main"}')
        if url.endswith(".git/info/refs"):
            return reply(body=refs())
        if url.endswith("/commits/main.atom"):
            return reply(body=f'<feed xmlns="http://www.w3.org/2005/Atom"><entry><link href="{URL}/commit/{SHA}"/></entry></feed>')
        if url.startswith("https://raw.githubusercontent.com/") and url.endswith("/README.md"):
            return reply(body="read me")
        return reply(404, {})

    monkeypatch.setattr(requests.Session, "get", get)
    return gh.GithubManager(), calls, responses


def test_token_uses_only_secure_storage_and_explicit_clear(monkeypatch):
    assert hasattr(settings.config, "github_token")
    backend = Mock()
    backend.get_password.return_value = KEY
    vault = SecretStore(service_name="test", backend=backend)
    monkeypatch.setattr(settings.config, "github_token", "")
    incoming = {"github_token": KEY}
    assert vault.apply_secret_inputs(settings.config, incoming)
    backend.set_password.assert_called_once_with("test", "github.token", KEY)
    assert not incoming
    assert KEY not in json.dumps(settings.to_storage_dict())
    assert KEY not in str(redact_sensitive_data({"github_token": KEY}))
    assert not vault.apply_secret_inputs(settings.config, {"github_token": ""})
    assert settings.config.github_token == KEY
    assert vault.apply_secret_inputs(settings.config, {"_clear_secret_keys": ["github.token"]})
    assert not settings.config.github_token
    backend.set_password.side_effect = OSError("vault unavailable")
    with pytest.raises(SecretStoreError):
        vault.apply_secret_inputs(settings.config, {"github_token": KEY})
    assert not settings.config.github_token


def test_anonymous_browse_download_and_persistent_cache(library, tmp_path):
    mgr, calls, _ = library
    result = mgr.fetch_repo_browser_info(URL, source_branch="main")
    assert not [u for u, _ in calls if "api.github.com" in u]
    assert result["readme"]["content"] == "read me"
    assert result["info"]["source_status"] == "available"
    assert result["info"]["latest_source_commit_sha"] == SHA
    gh.GithubManager._response_cache.clear()
    calls.clear()
    again = gh.GithubManager().fetch_repo_browser_info(URL, source_branch="main")
    assert not calls and again["cache_hit"]
    assert again["readme"]["content"] == "read me"
    mgr.fetch_repo_browser_info(URL, source_branch="main", force_refresh=True)
    assert calls
    assert mgr.fetch_repo_branches(URL) == ["main"]
    assert mgr.fetch_repo_branches(URL, ref_type="tag") == ["main"]
    identity = mgr.parse_git_repo_url(URL)
    assert mgr.fetch_ref_commit(identity, "main", "tag")["sha"] == SHA
    assert mgr.fetch_ref_commit(identity, "unknown", "branch") is None
    request = gh.GithubInstallRequest(repo_url=URL, owner="team", repo="mod",
                                      artifact=gh.GithubArtifactRequest(source_ref="main"))
    assert mgr._resolve_source_archive(request).download_url.endswith(f"/archive/{SHA}.zip")
    assert all("api.github.com" not in u for u, _ in calls)


def test_preview_auth_and_rate_headers(library):
    mgr, calls, responses = library
    assert mgr.github_status()["mode"] == "web" and not calls
    responses["https://api.github.com/user"] = reply(body={"login": "sample"}, headers={
        "X-RateLimit-Limit": "5000", "X-RateLimit-Remaining": "4912",
        "X-RateLimit-Reset": str(int(time.time())+300)})
    status = mgr.github_status(probe=True, token=KEY)
    assert status["authenticated"] and status["remaining"] == 4912 and status["limit"] == 5000
    assert status["login"] == "sample"
    assert KEY not in str(status) and not settings.config.github_token
    assert calls[0][1]["headers"]["Authorization"] == "Bearer " + KEY
    assert calls[0][1]["allow_redirects"] is False
    assert mgr.github_status()["mode"] == "web"


@pytest.mark.parametrize("code", [401, 403, 429])
def test_blocked_calls_switch_to_web_and_do_not_retry(library, code, tmp_path):
    mgr, calls, responses = library
    settings.config.github_token = KEY
    headers = {"Retry-After": "90"} if code == 429 else {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(time.time())+180)}
    responses[API] = reply(code, {"message": "limited"}, headers)
    result = mgr.fetch_repo_browser_info(URL, source_branch="main")
    assert result["info"]["info_source"] == "web" and result["info"]["source_status"] == "available"
    assert result["readme"]["content"] == "read me"
    assert mgr.github_status()["mode"] == "web"
    assert mgr.github_status()["state"] == ("invalid" if code == 401 else "limited")
    mgr.fetch_repo_info(URL, source_branch="main", force_refresh=True)
    assert [u for u, _ in calls if "api.github.com" in u] == [API]
    assert next(kw for u, kw in calls if u == API)["headers"]["Authorization"] == "Bearer " + KEY
    assert all(KEY not in f.read_text(encoding="utf-8") for f in tmp_path.rglob("*.json"))
    settings.config.github_token = KEY + "-new"
    assert mgr.github_status()["mode"] == "api"


def test_success_with_zero_remaining_blocks_next_request_and_expires(library, monkeypatch):
    mgr, calls, responses = library
    settings.config.github_token = KEY
    now = int(time.time())
    responses[API] = reply(body={"default_branch": "main"}, headers={
        "X-RateLimit-Remaining": "0", "X-RateLimit-Limit": "5000", "X-RateLimit-Reset": str(now+120)})
    assert mgr.fetch_repo("team", "mod")["default_branch"] == "main"
    assert mgr.github_status()["remaining"] == 0 and mgr.github_status()["mode"] == "web"
    monkeypatch.setattr(time, "time", lambda: now + 124)
    assert mgr.github_status()["mode"] == "api"


def test_owner_html_fallback_recognises_only_owner_mod(library):
    mgr, calls, responses = library
    responses["https://github.com/team"] = reply(body="""<div id="user-repositories-list"><ul>
      <li class="public"><a itemprop="name codeRepository" href="/team/mod">mod</a>
      <p itemprop="description">Repository for the Rimworld mod 1</p></li>
      <li><a itemprop="name codeRepository" href="/other/name">name</a></li></ul></div>""")
    items = mgr._fetch_github_owner_catalog("team", gh.BUILTIN_GITHUB_OWNER_SOURCES[0])
    assert [x["url"] for x in items] == [URL]
    assert all("api.github.com" not in u for u, _ in calls)


def test_ui_bridge_empty_saved_and_unsaved(library):
    from backend.api import API
    mgr, calls, responses = library
    api = API.__new__(API)
    api.github_mgr = mgr
    assert api.github_auth_status({})["data"]["state"] == "missing"
    assert not calls
    responses["https://api.github.com/user"] = reply(body={"login": "demo"}, headers={"X-RateLimit-Remaining": "4220"})
    preview = api.github_auth_status({"probe": True, "github_token": KEY})
    assert preview["data"]["remaining"] == 4220 and not settings.config.github_token
    assert KEY not in str(preview)
    settings.config.github_token = KEY
    assert api.github_auth_status({})["data"]["login"] == "demo"
    assert len(calls) == 1
    assert api.github_auth_status({"github_token": ""})["data"]["state"] == "missing"


def test_auth_uses_official_api_only_and_recovers_after_limit(library, monkeypatch):
    mgr, calls, responses = library
    settings.config.github_token = KEY
    now = int(time.time())
    responses[API] = reply(429, {}, {"Retry-After": "50", "X-RateLimit-Remaining": "20"})
    old = mgr.fetch_repo_browser_info(URL, source_branch="main")
    assert old["info"]["info_source"] == "web"
    assert mgr.github_status()["retry_at"] >= now + 50
    assert mgr.fetch_repo_browser_info(URL, source_branch="main").get("cache_hit")
    monkeypatch.setattr(time, "time", lambda: now + 60)
    calls.clear()
    responses[API] = reply(body={"default_branch": "main", "private": False})
    responses[API + "/branches/main"] = reply(body={"commit": {"sha": SHA}})
    responses[API + "/commits/" + SHA] = reply(body={"sha": SHA}, headers={"X-RateLimit-Remaining": "4900"})
    current = mgr.fetch_repo_browser_info(URL, source_branch="main")
    assert current["info"]["info_source"] == "api"
    assert mgr.github_status()["remaining"] == 4900
    assert len([u for u, _ in calls if u.startswith(API)]) == 4
    for url, kwargs in calls:
        if url.startswith(API):
            assert kwargs["allow_redirects"] is False
            assert kwargs["headers"]["Authorization"] == "Bearer " + KEY
    with pytest.raises(gh.GithubApiError):
        mgr._api_get(Mock(), "https://mirror.invalid/api.github.com")


def test_browse_does_not_wait_for_tag_sha_and_uses_direct_refs_on_deploy(library):
    mgr, calls, responses = library
    responses[URL + "/releases/latest"] = reply(302, {}, {"Location": URL + "/releases/tag/main"})
    responses[URL + "/releases/expanded_assets/main"] = reply(body="<html/>")
    result = mgr.fetch_repo_browser_info(URL, source_branch="main")
    assert result["info"]["latest_release_tag"] == "main"
    assert not [u for u, _ in calls if u.endswith("/info/refs")]
    assert mgr.fetch_repo_info(URL, source_branch="main", force_refresh=True)["latest_release_commit_sha"] == SHA


def test_zero_quota_persists_without_storing_token(library, tmp_path):
    mgr, _, responses = library
    settings.config.github_token = KEY
    responses[API] = reply(403, {}, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(int(time.time())+500)})
    mgr.fetch_repo_browser_info(URL, source_branch="main")
    gh.GithubAccess._states.clear()
    assert gh.GithubManager().github_status()["state"] == "limited"
    assert KEY not in "".join(p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.json"))


def test_auth_probe_rejects_html_and_invalid_credentials(library):
    mgr, calls, responses = library
    responses["https://api.github.com/user"] = reply(200, "<html>Login</html>")
    assert mgr.github_status(probe=True, token=KEY)["state"] == "offline"
    responses["https://api.github.com/user"] = reply(401, {"message": "Bad credentials"})
    assert mgr.github_status(probe=True, token=KEY)["state"] == "invalid"
    assert len(calls) == 2


def test_expired_browse_cache_keeps_readme_but_never_offers_old_install(library, monkeypatch):
    mgr, calls, responses = library
    mgr.fetch_repo_browser_info(URL, source_branch="main")
    later = time.time() + 86400
    monkeypatch.setattr(time, "time", lambda: later)
    responses[URL + "/commits/main.atom"] = requests.ConnectionError()
    responses[URL + ".git/info/refs"] = requests.ConnectionError()
    result = mgr.fetch_repo_browser_info(URL, source_branch="main")
    assert result["stale"] and result["readme"]["content"] == "read me"
    assert result["info"]["source_status"] == "stale"
    assert result["info"]["release_status"] == "stale"


def test_export_backup_and_import_do_not_move_github_credentials(monkeypatch):
    from backend.managers import mgr_data_bundle as bundles
    from contextlib import nullcontext
    monkeypatch.setattr(settings.config, "github_token", KEY)
    manager = bundles.DataBundleManager(Mock(), ai_mgr=None, rule_mgr_provider=lambda: None)
    monkeypatch.setattr(manager, "_software_backup_files", lambda: {})
    monkeypatch.setattr(manager, "_BACKUP_MODELS", [])
    monkeypatch.setattr(bundles.db, "atomic", nullcontext)
    backup_keys = list(manager._collect_modules_payload([], is_backup=True)["settings"])
    assert "github_token" not in backup_keys
    assert "github_token" not in list(manager._collect_sanitized_settings())
    applied = []
    monkeypatch.setattr(settings, "update_from_dict", applied.append)
    manager._apply_module_payloads({"settings": {"github_token": KEY, "_clear_secret_keys": ["github.token"], "language": "zh-CN"}}, {})
    assert applied == [{"language": "zh-CN"}]


def test_credential_store_rejects_blank_and_dummy_backend(monkeypatch):
    from keyring.backends.null import Keyring
    vault = SecretStore(service_name="testing", backend=Keyring())
    monkeypatch.setattr(settings.config, "github_token", "")
    with pytest.raises(SecretStoreError):
        vault.apply_secret_inputs(settings.config, {"github_token": KEY})
    assert not settings.config.github_token
    assert "github.token" not in vault.fallback_keys
