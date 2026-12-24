"""Runtime badges are evidence from one launch, never an intersection of arbitrary inventories."""
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from backend.managers import diagnosis_history as history, runtime_issues as runtime
from tests.test_diagnosis_reports import env
from tests.test_platform_order import context, CORE
from backend.managers import trial_lab
from backend.managers.game_log_archive import _capture, history_files


def card(line=2, pid='a', **changes):
    row = dict(target_line=line, title='启动失败', evidence='Could not start game', level='ERROR',
               key='log-'+str(line), mods=[dict(package_id=pid, name=pid.upper(), role='suspect')],
               owner=pid, basis='initialization', confidence='suspected', cause='other', repeat_count=3)
    row.update(changes)
    return row


def conflict(line=3, **changes):
    data = dict(cause='conflict', conflict_pairs=[['a','b'], ['a','c']],
                confidence='confirmed', basis='incompatibility', owner='',
                mods=[dict(package_id=p,name=p.upper(),role='conflict') for p in ('a','b','c','other')])
    return card(line, **{**data,**changes})


def report(*issues, **changes):
    return {**dict(id='original', created=99, profile='default', source='assistant', filename='Player.log',
                   base=[CORE,'a','b','c','other'], log_sha256='f'*64, checks=[], issues=list(issues)), **changes}


def run(ids=('a','b','c','other'), digest='f', date=1, **changes):
    return {**dict(id='run'+str(date), date=date, ended=date+1, ids=[CORE,*ids],
                   logs=['History_20261223-100000-'+digest*16+'_Player.log'],
                   files={t:[t+'hash','1','123','44',''] for t in ids}), **changes}


def collect(reports, runs, files=(), ignored=()):
    return runtime.collect(reports, runs, files, ignored)['rows']


def test_pairs_require_same_launch_no_transitive_edges_or_unscored_mentions():
    r = report(conflict(), card(4, basis='trace'), card(5, event='after_reset'),
               card(6, basis='order'), card(7, evidence='Missing icon', repeat_count=100000))
    assert not collect([r],[run(('a',)), run(('b','c'), 'e', 2)])
    assert not collect([r],[run(('a','a_steam','b'))])
    rows=collect([r],[run(('a','b','c'))])
    assert [row['kind'] for row in rows]==['conflict','conflict']
    assert {tuple(p['pid'] for p in row['members']) for row in rows}=={('a','b'),('a','c')}
    assert all(row['score']==90 and row['status']=='matching' for row in rows)
    assert len(collect([r],[run()],ignored=[['b','a']]))==1
    assert not collect([r],[run(('a','b'),digest='0')])  # no matching log
    assert not collect([r],[run(),run(date=10)])  # ambiguous run
    assert not collect([r],[run(logs=['History_20261223-100000-'+'f'*16+'_RimCrow_Realtime.log'])])


def test_score_is_per_branch_and_not_frequency_or_global_max():
    data=report(card(1,evidence='Failed to initialize mod',repeat_count=100000),
                card(2,evidence='Exception ticking'), card(3), card(4,basis='trace'),
                card(5,basis='assessment',explicit_mods=['a'],trial=['a']),
                conflict(6,basis='message',confidence='suspected',evidence='Exception ticking'),
                conflict(7,basis='message',confidence='suspected',conflict_pairs=[['a','b']]),
                card(8,basis='assessment',trial=['a'],explicit_mods=[]))
    rows=collect([data],[run()])
    assert [(row['line'],row['score']) for row in rows]==[(3,90),(2,72),(5,60),(7,60),(1,45)]
    assert [row['kind'] for row in rows]==['self','self','related','related','self']
    assert rows[-1]['repeats']==100000
    assert all(row['source']=='snapshot' for row in rows)


def test_newer_run_beats_reanalysis_of_old_log_and_checks_must_be_comparable():
    old=run()
    new=run(digest='e',date=3)
    old_report=report(card(),created=300)
    newer_report=report(card(8,key='log-2',repeat_count=2),id='new',created=30,log_sha256='e'*64)
    dup=report(card(),created=400,id='duplicate')
    row,=collect([dup,newer_report,old_report],[new,old])
    assert (row['report'],row['line'],row['repeats'])==('new',8,2)
    assert collect([old_report],[new,old])[0]['status']=='review'
    check=dict(run=new['id'],outcomes={'2':dict(status='gone')}, verdict='passed')
    old_report['checks']=[check]
    assert collect([old_report],[new,old])[0]['status']=='clear'
    assert collect([old_report],[dict(new,ids=[CORE]),old])[0]['status']=='absent'
    assert collect([old_report],[dict(new,ids=list(reversed(new['ids']))),old])[0]['status']=='review'
    new['files']['a'][1]='2'
    assert collect([old_report],[new,old])[0]['status']=='changed'
    assert collect([old_report],[dict(new,logs=[],ended=None),old])[0]['status']=='unverified'


def test_player_roster_beats_launch_snapshot_and_resets_do_not_cross_sessions(tmp_path):
    path=tmp_path/'Player.log'
    path.write_text('2026-12-23 10:00:03.205  INFO [Verse] Loading game from file 1311 with mods:\n'
                    '  - Ludeon.RimWorld\n  - A (incompatible version)\n  - B\n'
                    '2026-12-23 10:00:04 WARN [Verse] Resetting mods config and trying again.\n'
                    'Initializing new game with mods:\n  - Ludeon.RimWorld\n  - C\n',encoding='utf8')
    sha=hashlib.sha256(path.read_bytes()).hexdigest()
    played=run(digest=sha[0])
    played['logs']=['History_20261223-100000-'+sha[:16]+'_Player.log']
    files=[dict(name=played['logs'][0],path=str(path),original='Player.log',archived=True)]
    r=report(conflict(1),card(6),log_sha256=sha)
    row,=collect([r],[played],files)
    assert [p['pid'] for p in row['members']]==['a','b']
    assert row['source']=='log'
    path.write_text('Initializing new game with mods:\n  - Ludeon.RimWorld\n  - C\n', encoding='utf8')
    assert not collect([r],[played],files)  # replaced archive


def test_duplicate_ids_and_json_game_roster(tmp_path):
    file=tmp_path/'RimCrow_Realtime.log'
    file.write_text(json.dumps(dict(message='Initializing new game with mods:\n  - ludeon.rimworld\n  - a\n  - A_steam\n  - b'))+'\n')
    digest=hashlib.sha256(file.read_bytes()).hexdigest()
    r=report(card(1),card(2,pid='b'),log_sha256=digest,filename=file.name)
    rows=collect([r],[],[dict(name=file.name,path=str(file))])
    assert len(rows)==1 and rows[0]['members'][0]['pid']=='b'
    assert rows[0]['source']=='log'


def test_api_uses_verified_local_evidence_and_persists_roster_after_rotation(env):
    assert env.call('runtime_issues')['rows']==[]
    assert not history._db(env.ctx).exists()
    initial=env.manager.platform_path.read_bytes()
    env.path.write_text(env.path.read_text(encoding='utf8')+
        '2026-12-22 12:30:06 INFO [Verse] Initializing new game with mods:\n'
        '  - ludeon.rimworld\n  - Example.Source\n',encoding='utf8')
    env.call('local',filename='Player.log')
    assert not env.call('runtime_issues')['rows']
    r=env.call('assistant',filename='Player.log',issues=[dict(target_line=1,evidence='ReflectionTypeLoadException')])
    row,=env.call('runtime_issues')['rows']
    assert row['score']==45 and row['line']==1 and row['report']==r['id']
    assert row['members'][0]['pid']=='example.source'
    assert row['status']=='matching' and row['source']=='log'
    assert 'launch' not in env.call('export',id=r['id'])
    assert env.call('read',id=r['id'],runtime=True)['verified_log']=='Player.log'
    env.path.unlink()
    before=history._db(env.ctx).read_bytes()
    replay=env.call('runtime_issues')
    assert env.call('read',id=r['id'],runtime=True)['verified_log']==''
    assert replay['rows'][0]['status']=='unverified'
    assert str(env.path.parent) not in json.dumps(replay)
    assert env.manager.platform_path.read_bytes()==initial and history._db(env.ctx).read_bytes()==before
    with sqlite3.connect(history._db(env.ctx)) as conn:
        conn.execute('UPDATE reports SET profile=?',('different',))
    assert env.call('runtime_issues')['rows']==[]

@pytest.mark.parametrize('replaced,roster,expected',[(False,True,True),(False,False,True),(True,False,False)])
def test_analysis_during_a_live_launch_binds_only_to_the_verified_prefix(env,replaced,roster,expected):
    trial_lab.start(env.manager,env.assets)
    env.path.touch()
    evidence=env.path.read_bytes()
    r=env.call('assistant',filename='Player.log',issues=[dict(target_line=1,evidence='ReflectionTypeLoadException')])
    assert not env.call('runtime_issues')['rows']
    if replaced:
        evidence=evidence.replace(b'SkyAddon',b'OtherMod')
    if roster:
        evidence+=b'Initializing new game with mods:\n  - ludeon.rimworld\n  - example.source\n'
    env.path.write_bytes(evidence+b'2026-12-22 12:59:00 INFO [Verse] Shutdown\n')
    _capture(Path(env.ctx.backup_dir)/'game-log-history',env.path,'Player.log',[])
    trial_lab.finish(env.ctx)
    env.path.unlink()
    rows=env.call('runtime_issues')['rows']
    assert bool(rows)==expected
    if expected:
        assert rows[0]['status']=='matching'
        assert rows[0]['source']==('log' if roster else 'snapshot')
        assert env.call('read',id=r['id'])['log_sha256']==r['log_sha256']
        env.reader.get_log_files=lambda:history_files(env.ctx)
        del env.reader.resolve_log_file_path  # use the real archive resolver after the live path is gone
        assert env.call('read',id=r['id'],runtime=True)['verified_log']==history_files(env.ctx)[0]['name']
        assert env.call('context',id=r['id'],line=1)['line']==1


def test_trial_without_participant_must_not_borrow_enabled_mods_from_platform(env):
    trial_lab.start(env.manager,env.assets,[CORE])
    env.path.touch()
    _capture(Path(env.ctx.backup_dir)/'game-log-history',env.path,'Player.log',[])
    trial_lab.finish(env.ctx)
    env.reader.get_log_files=lambda:history_files(env.ctx)
    r=env.call('assistant',filename=history_files(env.ctx)[0]['name'],
               issues=[dict(target_line=1,evidence='ReflectionTypeLoadException')])
    assert 'example.source_steam' in r['base']
    assert env.call('runtime_issues')['rows']==[]


def test_explicit_pre_reset_evidence_must_not_be_replaced_by_a_later_empty_retry(tmp_path):
    p=tmp_path/'Player.log'
    p.write_text('Initializing new game with mods:\n  - ludeon.rimworld\n  - a\n'
                 'Initializing new game with mods:\n  - ludeon.rimworld\n  - b\n',encoding='utf8')
    digest=hashlib.sha256(p.read_bytes()).hexdigest()
    r=report(conflict(),log_sha256=digest)
    assert not collect([r],[],[dict(name=p.name,path=str(p))])
