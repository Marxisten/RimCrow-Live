from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.managers.task_history import TaskHistory, retry_missing


def event(status, targets=(), complete=(), **more):
    return dict(id='batch-secret', type='steamcmd-download', status=status,
                timestamp=5000, message='?secret=secret', metrics=dict(
                    targets=list(targets), completed_targets=list(complete),
                    error='secret', **more))


def test_all_failed_ids_hidden_secrets_and_profile_binding(tmp_path):
    history = TaskHistory(tmp_path)
    ids = [str(i) for i in range(1, 12)]
    history.record(event('running', ids), 'default')
    assert history.busy_ids() == set(ids)
    history.record(event('failed', complete=['4'], target_details={'6': {'failure_reason':'unavailable'}}), 'other')
    assert not history.busy_ids()
    assert not history.list('other')
    [row] = TaskHistory(tmp_path).list('default')
    assert row['failed'] == [i for i in ids if i != '4']
    assert row['completed'] == 1 and row['reasons']['6'] == 'unavailable'
    assert 'secret' not in next(tmp_path.glob('*.json')).read_text('utf8')
    assert history.list('default', dismiss=row['key']) == []


def test_recent_successes_cannot_displace_failed(tmp_path):
    history = TaskHistory(tmp_path)
    history.record(event('failed',['7']), 'p')
    for index in range(105):
        data = event('success', ['8'])
        data['id'] = str(index)
        history.record(data, 'p')
    assert len(history.list('p')) == 101
    assert history.list('p')[-1]['failed'] == ['7']


def test_retry_rechecks_actual_inventory_and_source(tmp_path):
    history = TaskHistory(tmp_path/'history')
    ids = [str(i) for i in range(1,10)]
    data = event('failed', ids, ['9'], target_details={'7':{'failure_reason':'unavailable'}})
    history.record(data,'p')
    [row] = history.list('p')
    (tmp_path/'5').mkdir()
    api = Mock()
    api.active_context.profile_id='p'
    api.steam_mgr.workshop_merged_data.return_value={'6':{'is_subscribed':True}}
    api.collection_resolve_load_order.return_value={'status':'success','data':{'profile_id':'p',
        'skipped':[{'workshop_id':i, 'reason':{'2':'trash','3':'disabled'}.get(i,'missing')} for i in ids if i != '1']}}
    cfg=SimpleNamespace(self_mods_path=str(tmp_path), workshop_mods_path='', steamcmd_mods_path='')
    history.record(dict(event('running',['4']), id='another'), 'p')
    api.steamcmd_download.return_value={'status':'success','data':{'task_id':'new'}}
    result=retry_missing(history,api,cfg,'p',row['key'])
    assert result['retried']==['8']
    api.steamcmd_download.assert_called_once_with(['8'])
    api.steam_subscribe.assert_not_called()
    assert set(result['skipped'])==set('1234567')


def test_subscribe_only_when_confirmed_unsubscribed(tmp_path):
    history=TaskHistory(tmp_path/'history')
    history.record(dict(event('failed',['1','2','3','4']),type='steam-subscribe'),'p')
    [row]=history.list('p')
    api=Mock()
    api.active_context.profile_id='p'
    api.steam_mgr.workshop_merged_data.return_value={}
    api.steam_mgr.query_workshop_item_states.return_value={'ready':True,'states':{
        '1':{'is_subscribed':True}, '2':{'is_subscribed':False,'is_download_pending':True},
        '3':{'is_subscribed':False}}}
    api.collection_resolve_load_order.return_value={'status':'success','data':{'profile_id':'p',
        'skipped':[{'workshop_id':i,'reason':'missing'} for i in '1234']}}
    api.steam_mgr.subscribe_items.return_value='task'
    cfg=SimpleNamespace(self_mods_path='',workshop_mods_path='',steamcmd_mods_path='')
    result=retry_missing(history,api,cfg,'p',row['key'])
    assert result['retried']==['3']
    api.steam_mgr.subscribe_items.assert_called_once_with(['3'])
    assert retry_missing(history,api,cfg,'other',row['key']) is None


def test_event_keeps_failed_workshop_ids(tmp_path):
    from backend.managers.mgr_steam import SteamManager, TaskStatus
    with patch('backend.managers.mgr_steam.EventBus.emit_progress') as send:
        manager=object.__new__(SteamManager)
        manager._emit_progress_event('task','msg',30,TaskStatus.ERROR,targets=['1','2','3'],
            target_details={'1':{'complete_reason':'installed'},'2':{'complete_reason':'request_failed'},'3':{}})
        metrics=send.call_args.kwargs['metrics']
        assert metrics['failed_targets']==['2','3']
        assert metrics['completed_targets']==['1']


def test_steamcmd_failures_reach_history_through_real_progress_pipe(tmp_path):
    from backend.utils.event_bus import EventBus
    from backend.managers.mgr_steam import SteamManager
    from backend.managers.task_history import TaskHistory
    from backend.settings import settings
    import threading

    history = TaskHistory(tmp_path)
    manager = Mock(spec=SteamManager)
    manager._emit_progress_event = SteamManager._emit_progress_event.__get__(manager)
    manager.steamcmd_dir = str(tmp_path)
    manager._steamcmd_lock = threading.Lock()
    manager._steamcmd_processes = {}
    manager._steamcmd_cancelled = set()
    manager._is_steamcmd_task_cancelled.return_value = False
    ids = [str(i) for i in range(1, 10)]
    def batch(**kw):
        kw['completed_ids'].add('1')
        kw['current_item_idx_ref'][0] = 1
        return {'unavailable': {'9'}}
    manager._run_single_steamcmd_batch.side_effect = batch
    with patch.object(EventBus, '_progress_observer', lambda event: history.record(event, 'demo')), \
            patch.object(EventBus, 'emit') as emit, \
            patch('backend.managers.mgr_steam.mod_trash.blocked_paths', return_value=set()), \
            patch.object(settings.config.network, 'steam_download_tunnel', False):
        SteamManager._run_steamcmd_process(manager, ids, 'fake')
        assert emit.call_args.args[1]['metrics']['failed_targets'] == ids[1:]
        assert emit.call_args.args[1]['task_profile'] == 'demo'
        assert not emit.call_args.args[1].get('history_unavailable')
    [row] = history.list('demo')
    assert row['failed'] == ids[1:] and row['reasons']['9'] == 'unavailable'
    assert row['completed'] == 1 and row['total'] == 9
