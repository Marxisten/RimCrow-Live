"""Steam subscription dates are user events, independent of download and file times."""
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from backend.managers.workshop_subscriptions import SubscriptionHistory, annotate


def ms(text):
    return int(datetime.fromisoformat(text).timestamp() * 1000)


def event(action, at='2026-12-27 13:46:52', app=294100):
    return f'[{at}] [AppID {app}] {action}\n'


def test_exact_date_wins_over_detection_download_and_sync(tmp_path):
    log = tmp_path / 'workshop_log.txt'
    log.write_text(
        event('Subscribed to item 100 @ Sun Dec 27 13:46:41 2026')
        + event('Detected workshop change : added subscribed item 100')
        + event('Detected workshop change (latest from server) : changed cached item 100, new manifest 555')
        + event('Download item 200 result : OK') + event('Subscribed to item 300 @ Sun Dec 27 13:46:42 2026', app=123)
        + event('added subscribed item 400') + event('added subscribed item 400', at='2026-12-27 15:12:59')
        + event('Subscribed to item 500 @ Mon Jul  6 03:22:02 2026')
        + event('Subscribed to item 600 @ Sun Foo 33 23:59:59 2026')
        + event('Subscribed to item 0') + event('Subscribed to item 777', at='bad')
        + event('Failed to update subscribed items (No Connection)'), encoding='utf8')
    dates = SubscriptionHistory(log, tmp_path / 'cache').read()
    assert dates == {'100': (ms('2026-12-27 13:46:41'), 'steam'),
                     '400': (ms('2026-12-27 13:46:52'), 'observed'),
                     '500': (ms('2026-07-06 03:22:02'), 'steam'),
                     '600': (ms('2026-12-27 13:46:52'), 'observed')}


def test_rotation_restart_resubscription_and_log_cache(tmp_path, monkeypatch):
    log = tmp_path / 'workshop_log.txt'
    prev = tmp_path / 'workshop_log.previous.txt'
    prev.write_text(event('Subscribed to item 11 @ Tue Dec 15 23:36:38 2026', '2026-12-15 23:36:39') +
                    event('Subscribed to item 12 @ Tue Dec 15 23:36:38 2026', '2026-12-15 23:36:39'))
    cache = tmp_path / 'cache'
    h = SubscriptionHistory(log, cache)
    first = h.read()
    assert set(first) == {'11', '12'}
    log.write_text(event('Unsubscribed from item 11') + event('Detected workshop change : removing unsubscribed item 12')
                   + event('Subscribed to item 12 @ Sun Dec 27 13:58:00 2026', '2026-12-27 13:58:04')
                   + event('Detected workshop change : added subscribed item 12', '2026-12-27 13:58:04'))
    actual = h.read()
    assert actual == {'12': (ms('2026-12-27 13:58:00'), 'steam')}
    with monkeypatch.context() as m:
        m.setattr(Path, 'open', lambda *a, **kw: (_ for _ in ()).throw(AssertionError('warm lookup reread log')))
        assert h.read() is actual
    prev.write_text(event('Subscribed to item 13 @ Sat Dec 26 11:25:45 2026', '2026-12-26 11:25:45'))
    assert set(h.read()) == {'12', '13'}
    prev.unlink()
    log.write_text(event('changed cached item 12, new manifest 888', '2026-12-27 18:00:00'))
    reopened = SubscriptionHistory(log, cache).read()
    assert reopened['12'] == actual['12'] and set(reopened) == {'12', '13'}
    assert not SubscriptionHistory(tmp_path / 'different' / log.name, cache).read()


def test_missing_log_or_unwritable_cache_is_nonfatal(tmp_path):
    log = tmp_path / 'workshop_log.txt'
    cache = tmp_path / 'no-directory'
    cache.write_text('not a directory')
    h = SubscriptionHistory(log, cache)
    assert h.read() == {}
    log.write_bytes(b'\xfe\n' + event('Subscribed to item 33 @ Sun Dec 27 13:45:45 2026').encode())
    assert h.read()['33'] == (ms('2026-12-27 13:45:45'), 'steam')


def test_match_by_workshop_id_preserves_files_order_and_separate_variants():
    dates = {'59': (1700000000000, 'steam'), '86': (1800000000000, 'observed')}
    items = [
        dict(name='A', store='local', file_create_time=9000, file_modify_time=12345,
             coexist_workshop_variant=dict(store='workshop', workshop_id=59)),
        dict(name='A', store='local', workshop_id='86', coexist_workshop_variant=dict(store='workshop', workshop_id='59')),
        dict(name='A', store='local', workshop_id='59', coexist_workshop_variant=dict(store='workshop', workshop_id='111')),
        dict(name='A', store='local', workshop_id='', file_modify_time=22222),
        dict(name='A', store='workshop', workshop_id='59', disabled=True),
    ]
    annotate(items, dates)
    assert [m.get('time_subscribed', 0) for m in items] == [1700000000000, 1800000000000, 1700000000000, 0, 1700000000000]
    assert items[1]['coexist_workshop_variant']['time_subscribed'] == dates['59'][0]
    assert items[1]['subscription_time_source'] == 'observed'
    assert items[2]['coexist_workshop_variant']['time_subscribed'] == 0
    assert items[0]['file_create_time'] == 9000 and items[0]['file_modify_time'] == 12345
    annotate(items, {})
    assert not any(m.get('time_subscribed') for m in items)


def test_actual_steam_directory_beats_stale_published_id_only_for_its_pair():
    from backend.api import _attach_subscription_times
    dates = {'29': (1700000000000, 'steam'), '87': (1730000000000, 'observed')}
    mgr = SimpleNamespace(workshop_subscription_times=lambda: dates)
    online = dict(store='workshop', package_id='mod.base', workshop_id='87',
                  path=r'D:\Steam\SteamApps\Workshop\Content\294100\29')
    copy = dict(store='local', package_id='Mod.Base', workshop_id='87', path='Mods/87')
    paired = dict(copy, coexist_workshop_variant=online.copy())
    other = dict(copy, package_id='different')
    unrelated = dict(online, package_id='unrelated', path='/steamapps/workshop/content/123456/29')
    local_only = dict(copy, package_id='mine', path='/steamapps/workshop/content/294100/29')
    _attach_subscription_times(mgr, [paired, online], [copy, other, unrelated, local_only])
    for mod in [paired, paired['coexist_workshop_variant'], online, copy]:
        assert mod['time_subscribed'] == dates['29'][0]
        assert mod['workshop_id'] == '87'
    assert all(m['time_subscribed'] == dates['87'][0] for m in (other, unrelated, local_only))
    conflict = dict(online, path='/steamapps/workshop/content/294100/30')
    _attach_subscription_times(mgr, [online, conflict], [copy])
    assert not copy['time_subscribed']
    assert not conflict['time_subscribed']


def test_one_lookup_per_inventory_including_disabled_and_locked_variants():
    from backend.api import _attach_subscription_times
    calls = []
    mgr = SimpleNamespace(workshop_subscription_times=lambda: calls.append(1) or {'11': (123456, 'steam')})
    active = [{'workshop_id': '11', 'version_lock': {'id': 'local'},
               'coexist_workshop_variant': {'workshop_id': '11'}}]
    disabled = [{'workshop_id': '11'}]
    _attach_subscription_times(mgr, active, disabled)
    assert calls == [1]
    assert active[0]['time_subscribed'] == active[0]['coexist_workshop_variant']['time_subscribed'] == 123456
    assert disabled[0]['time_subscribed'] == 123456
    _attach_subscription_times(None, active, disabled)
    assert active[0]['version_lock'] == {'id': 'local'}


def test_steam_manager_uses_same_history_for_main_list_and_workspace(tmp_path, monkeypatch):
    from backend.managers import mgr_steam
    log = tmp_path / 'logs' / 'workshop_log.txt'
    log.parent.mkdir()
    log.write_text(event('Subscribed to item 99 @ Sun Dec 27 13:46:41 2026')
                   + event('Detected workshop change : added subscribed item 99'))
    manager = object.__new__(mgr_steam.SteamManager)
    manager.steam_dir = str(tmp_path)
    manager._cached_ws_map = None
    monkeypatch.setattr(mgr_steam, 'CACHE_DIR', tmp_path / 'cache')
    monkeypatch.setattr(manager, '_get_acf_path', lambda: None)
    monkeypatch.setattr(manager, 'get_acf_json', lambda: {})
    monkeypatch.setattr(manager, 'parse_acf_data', lambda data: {'99': {'is_subscribed': True}})
    stamp = ms('2026-12-27 13:46:41')
    assert manager.workshop_subscription_times()['99'] == (stamp, 'steam')
    assert manager.workshop_merged_data()['99']['time_subscribed'] == stamp
    log.write_text(event('Unsubscribed from item 99', '2026-12-27 13:49:00'))
    assert manager.workshop_subscription_times() == {}
    assert not manager.workshop_merged_data()['99'].get('time_subscribed')
