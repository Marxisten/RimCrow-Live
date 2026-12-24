import os
from pathlib import Path
import time
from unittest.mock import Mock
import pytest
from tests.test_platform_order import context, ORIGINAL, CORE, DLC, disk_ids
from backend.managers import trial_lab as lab
from backend.managers.mgr_platform_order import PlatformLoadOrderManager
from backend.managers.log_delta import compare, context_lines
from backend.managers.game_log_archive import _capture


def test_launch_scope_and_restore(context):
    mgr = PlatformLoadOrderManager(context)
    mgr.save_active_mods(ORIGINAL)
    snapshot = mgr.platform_path.read_bytes()
    ids = ORIGINAL[:-1]
    saved = lab.edit(mgr, "draft", dict(base=ORIGINAL, ids=ids))
    request = dict(profile=context.profile_id,token=saved["draft"]["token"])
    with pytest.raises(ValueError):
        mgr.sync_to_game(dict(request, profile="other"))
    assert disk_ids(context.mods_config_file) == ORIGINAL
    assert mgr.sync_to_game(request)
    assert disk_ids(context.mods_config_file) == ids
    assert mgr.platform_path.read_bytes() == snapshot
    assert mgr.sync_to_game()
    assert disk_ids(context.mods_config_file) == ORIGINAL
    lab.edit(mgr,"discard",{})
    with pytest.raises(ValueError):
        mgr.sync_to_game(request)


def test_no_trial_leak(context,monkeypatch):
    from backend.api import API
    api=API.__new__(API)
    api.active_context=context
    api.load_order_mgr=PlatformLoadOrderManager(context)
    api.load_order_mgr.save_active_mods(ORIGINAL)
    api._get_runtime_session_data=Mock(return_value={})
    api.game_monitor=Mock(is_game_running=False)
    saved=lab.edit(api.load_order_mgr,'draft',dict(base=ORIGINAL,ids=ORIGINAL[:-1]))
    def intercept(profile):
        assert lab.TRIAL.get()['profile']==context.profile_id
        raise RuntimeError("cancel")
    api.game_launch=intercept
    result = api.game_trial_launch(context.profile_id,saved['draft']['token'])
    assert result['status']=='error'
    assert lab.TRIAL.get() is None


@pytest.mark.parametrize("ids",[[CORE],[DLC],ORIGINAL[::-1],ORIGINAL+[CORE],[CORE,DLC,"example.source"]])
def test_invalid_trial(ids):
    with pytest.raises(ValueError):
        lab.validate(ORIGINAL,ids)


def test_delta_and_first_stack(context, tmp_path):
    a,b=tmp_path/'old.log',tmp_path/'new.log'
    msg='2026-10-20 21:20:01 ERROR [Verse] Root level exception in Update(): NullReferenceException\n'
    one=msg+'[Ref 0812AA12]\n at Verse.Root.Call()\n at A.One()\n at A.Two()\n'
    two=msg+'[Ref 0899AA12]\n at Verse.Root.Call()\n at A.One()\n at A.Three()\n'
    gone='2026-10-20 21:20:00 WARN [Verse] old warning\n'
    a.write_text(gone+one,encoding='utf8')
    b.write_text(one+two+msg+'[Ref 0899AA12] Duplicate stacktrace\n',encoding='utf8')
    report=compare(a,b)
    assert report['counts']=={'new':1,'persistent':1,'gone':1}
    assert report['rows'][0]['new']==2
    lines=context_lines(Mock(resolve_log_file_path=lambda name:str(b)), 'new.log',12,'0899AA12')
    assert lines['line']==7 and any('A.Three' in text for i,text in lines['lines'])
    with pytest.raises(ValueError):
        context_lines(Mock(resolve_log_file_path=lambda name:''),'../game.xml',1)
    manager=PlatformLoadOrderManager(context)
    manager.save_active_mods(ORIGINAL)
    for i,f in enumerate((a,b)):
        lab.start(manager,[dict(package_id=CORE,version=str(i))],None if not i else ORIGINAL[:-1])
        _capture(Path(context.backup_dir)/'game-log-history',f,'Player.log',[])
        lab.finish(context)
    log=lab.edit(manager,'inspect',{})
    assert len(log['runs'])==2 and log['runs'][0]['summary']['Player.log']['new']==1
    diff=lab.delta(context,dict(old=log['runs'][1]['logs'][0],new=log['runs'][0]['logs'][0]))
    assert diff['updated']==[CORE] and diff['after']==ORIGINAL[:-1]
    lab.edit(manager,'verdict',dict(id=log['runs'][0]['id'],value='passed'))
    assert lab.edit(manager,'inspect',{})['runs'][0]['verdict']=='passed'
