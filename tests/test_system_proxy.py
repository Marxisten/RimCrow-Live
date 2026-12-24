"""Proxy source changes must affect real routing, previews and subprocesses."""
from dataclasses import asdict
from unittest.mock import patch
import os

import pytest
import requests

from backend.settings import AppConfig, NetworkConfig, ProxyConfig, settings
from backend.utils.system_hosts import SystemHostsService

with patch.object(settings.config, "network", NetworkConfig(github_hosts_enabled=False)), patch.object(SystemHostsService, "submit"):
    from backend.managers.mgr_network import network_mgr


@pytest.fixture
def cfg(monkeypatch):
    network = NetworkConfig(github_hosts_enabled=False, use_proxy_on_ai=True, use_proxy_on_steamcmd=True)
    network.proxy = ProxyConfig(enabled=True, host="manual.invalid", port=8888, username="manual", password="unused")
    monkeypatch.setattr(settings.config, "network", network)
    return network


def test_system_mode_is_optional_and_switching_back_keeps_manual_settings(cfg):
    assert not cfg.proxy.use_system
    manual = network_mgr.get_proxy_url()
    cfg.proxy.use_system = True
    from backend.utils.system_proxy import SystemProxy
    with patch("backend.managers.mgr_network.read_system_proxy", return_value=SystemProxy("127.0.0.1:7897")):
        assert network_mgr.get_proxy_url() == "http://127.0.0.1:7897"
        assert "unused" not in str(network_mgr.system_proxy_status())
        assert asdict(cfg)["proxy"]["use_system"] is True
    cfg.proxy.use_system = False
    assert network_mgr.get_proxy_url() == manual == "http://manual:unused@manual.invalid:8888"


def test_setting_round_trip_does_not_persist_detected_addresses(cfg):
    settings._recursive_update(settings.config, {"network": {"proxy": {"use_system": True}}})
    saved = settings.to_storage_dict()
    assert saved["network"]["proxy"]["use_system"] is True
    assert saved["network"]["proxy"]["host"] == "manual.invalid"
    restored = AppConfig()
    settings._recursive_update(restored, saved)
    assert restored.network.proxy.use_system and restored.network.proxy.port == 8888
    legacy = AppConfig()
    settings._recursive_update(legacy, {"network": {"proxy": {"enabled": True, "host": "old.invalid"}}})
    assert legacy.network.proxy.enabled and not legacy.network.proxy.use_system


def test_form_preview_system_exclusions_and_settings_changes(cfg, monkeypatch):
    from backend.utils.system_proxy import SystemProxy
    monkeypatch.setenv("HTTPS_PROXY", "http://stale.invalid:1234")
    form = asdict(cfg)
    form["proxy"].update(use_system=True, bypass_list=["extra.net"])
    state = SystemProxy("http=127.0.0.1:8000;https=127.0.0.1:9000", "<local>;*.intranet;192.168.*;test.com:443")
    with patch("backend.managers.mgr_network.read_system_proxy", return_value=state) as read:
        with requests.Session() as client:
            def route(url):
                return network_mgr.prepare_session_for_url(client, url, network_override=form)
            assert route("https://example.org")["proxy_url"] == "http://127.0.0.1:9000"
            assert route("http://example.org")["proxy_url"] == "http://127.0.0.1:8000"
            for host in ("localhost", "127.0.0.1", "[::1]", "printer", "site.intranet", "192.168.1.25", "test.com", "sub.extra.net"):
                assert route("https://" + host)["proxy_bypassed"]
                assert not client.trust_env and not client.proxies
            assert route("https://test.com:9443")["route"] == "proxy"
            assert not cfg.proxy.use_system
            read.return_value = SystemProxy("127.0.0.1:7788")
            assert route("https://example.org")["proxy_url"] == "http://127.0.0.1:7788"
            read.return_value = SystemProxy("")
            assert route("https://example.org")["route"] == "direct"
            assert not client.trust_env and not client.proxies


def test_apps_and_download_tunnel_follow_system_without_leaking_manual_or_env(cfg, monkeypatch):
    from backend.ai.ai_gateway import LiteLLMGateway
    from backend.managers.steam_channel import SteamChannel
    from backend.managers.mgr_steamcmd_core import SteamCMDController
    from backend.utils.system_proxy import SystemProxy
    cfg.proxy.use_system = True
    monkeypatch.setenv("ALL_PROXY", "http://stale.invalid:1234")
    gateway = object.__new__(LiteLLMGateway)
    steam = object.__new__(SteamCMDController)
    with patch("backend.managers.mgr_network.read_system_proxy", return_value=SystemProxy("127.0.0.1:7897", "*.internal")) as read:
        snapshot = network_mgr.snapshot_config()
        assert SteamChannel.proxy() == "http://127.0.0.1:7897"
        assert steam._get_clean_env()["HTTPS_PROXY"] == "http://127.0.0.1:7897"
        assert gateway._ai_proxy_url("https://example.org") == "http://127.0.0.1:7897"
        assert gateway._ai_proxy_url("http://localhost:11434") == ""
        assert gateway._requests_proxies("https://models.internal")["no_proxy"] == "*"
        read.return_value = SystemProxy("127.0.0.1:7766", "api.steampowered.com")
        assert not SteamChannel.proxy()
        assert gateway._ai_proxy_url("https://example.org") == "http://127.0.0.1:7766"
        assert network_mgr.request_route("https://example.org", network_override=snapshot)["proxy_url"] == "http://127.0.0.1:7897"
        cfg.use_proxy_on_ai = cfg.use_proxy_on_steamcmd = False
        assert not gateway._ai_proxy_url("https://example.org") and not SteamChannel.proxy()
        assert "ALL_PROXY" not in steam._get_clean_env()
        assert os.environ["ALL_PROXY"] == "http://stale.invalid:1234"


def test_pac_decisions_are_per_destination_and_preview_has_no_private_url(cfg):
    from backend.utils.system_proxy import SystemProxy
    cfg.proxy.use_system = True
    profile = SystemProxy("", "", "http://config.invalid/private.pac")
    with patch("backend.managers.mgr_network.read_system_proxy", return_value=profile), \
         patch("backend.utils.system_proxy._automatic_route", side_effect=[("proxy.lan:3128", ""), ("", "")]) as auto:
        assert "private.pac" not in str(network_mgr.system_proxy_status())
        assert network_mgr.request_route("https://example.org/a")["proxy_url"] == "http://proxy.lan:3128"
        assert network_mgr.request_route("https://example.net/b")["route"] == "direct"
        assert auto.call_count == 2
