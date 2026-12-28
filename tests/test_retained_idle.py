"""Silent mode must keep the actual application alive, including manual wake."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from backend.managers import mgr_game_monitor as gm
from backend.api import API


@pytest.fixture
def idle(monkeypatch, tmp_path):
    game = tmp_path / 'ModsConfig.xml'
    game.write_text('<ModsConfigData><activeMods><li>one</li><li>two_steam</li></activeMods></ModsConfigData>')
    api = API.__new__(API)
    api.active_context = SimpleNamespace(profile_id='a', mods_config_file=str(game))
    api.scanner = Mock()
    api.get_window = Mock()
    api.is_browser_runtime = lambda: False
    api.wait_for_api_idle = Mock()
    bus = Mock()
    monkeypatch.setattr(gm, 'EventBus', bus)
    monkeypatch.setattr(gm.GameMonitor, '_create_idle_pages', Mock())
    monitor = api.game_monitor = gm.GameMonitor(api)
    monitor._trim_memory = Mock()
    monitor._load_url_deferred = Mock()
    monitor.is_game_running = True
    monitor.running = True
    monitor.retain_inventory = True
    return api, monitor, bus, game


@pytest.mark.parametrize("change", ["unchanged", "touched", "reordered", "reset", "unreadable"])
def test_recovery_does_not_navigate_or_modify_game(idle, change):
    api, monitor, bus, game = idle
    monitor._enter_idle_mode()
    assert monitor.retained_idle
    api.scanner.stop_scan.assert_called_once()
    assert '<html' in api.monitor_silent_page('home')['data']['html']
    assert 'read_log_page' in api.monitor_silent_page('logs')['data']['html']
    if change == 'touched':
        game.write_text(game.read_text().replace('<li>', '\n  <li>'))
    if change == 'reordered':
        game.write_text('<ModsConfigData><activeMods><li>two_steam</li><li>one</li></activeMods></ModsConfigData>')
    if change == 'reset':
        game.write_text('<ModsConfigData><activeMods><li>ludeon.rimworld</li></activeMods></ModsConfigData>')
    if change == 'unreadable':
        game.write_text('<bad')
    before = game.read_bytes()
    monitor.is_game_running = False
    monitor._exit_idle_mode()
    assert not monitor.retained_idle and game.read_bytes() == before
    assert not monitor._load_url_deferred.called and not api.get_window.called
    events = {call.args[0]: call.args[1] for call in bus.emit.call_args_list}
    assert events['app-suspending']['retained']
    assert events['app-resuming']['config_changed'] == (change in ('reordered','reset'))
    assert events['app-resuming']['config_unavailable'] == (change == 'unreadable')
    assert not events['game-status-changed']['running']
    assert not api.scanner.scan_mods.called
    bus.pause.assert_called_once()
    bus.resume.assert_called_once()


def test_manual_wake_and_sleep_do_not_reset_the_application(idle):
    api, monitor, bus, game = idle
    monitor._enter_idle_mode()
    monitor.force_wake()
    assert monitor.manual_override_idle and not monitor.retained_idle
    monitor.force_sleep()
    assert not monitor.manual_override_idle and monitor.retained_idle
    monitor.is_game_running = False
    monitor._exit_idle_mode()
    assert bus.resume.call_count == 2
    assert not monitor._load_url_deferred.called
    assert api.monitor_silent_page('logs')['status'] == 'error'


def test_frontend_opts_in_before_the_game_monitor_starts(idle, monkeypatch):
    from backend import api as module
    api, monitor, bus, game = idle
    monkeypatch.setattr(module, 'EventBus', bus)
    monitor.retain_inventory = False
    monitor.running = False
    seen = []
    monitor.start = lambda: seen.append(monitor.retain_inventory)
    api.monitor_frontend_ready(True)
    assert seen == [True]


def test_static_page_and_progress_requests_do_not_unpause_silent_mode(idle, monkeypatch):
    from backend import api as module
    api, monitor, bus, _ = idle
    monkeypatch.setattr(module, 'EventBus', bus)
    monitor._enter_idle_mode()
    assert 'html' in api.monitor_silent_page('home')['data']
    assert 'html' in api.monitor_silent_page('logs')['data']
    bus.resume.assert_not_called()
    api.monitor_force_wake()
    bus.resume.assert_called_once()
    bus.mark_ready.assert_called_once()
    assert not monitor.retained_idle
