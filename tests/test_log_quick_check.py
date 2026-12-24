"""Exercise a complete log request, with no provider, network or real profile."""
from pathlib import Path
from types import SimpleNamespace
import json

import pytest

from tests.test_platform_order import context
from tests.test_diagnosis_reports import env
from tests.test_crash_evidence import crash, STAMP, RESET
from backend.ai.ai_definitions import AIDefinitionManager
from backend.ai.assistant_runtime import AssistantRuntime
from backend.managers.mgr_rules import RuleManager
from backend.utils.event_bus import EventBus


class Offline:
    def __init__(self):
        self.calls = []
        self.answer = json.dumps({'analysis':'先检查 SkyAddon。','actions':[],'log_issues':[]},ensure_ascii=False)

    def build_kwargs(self, override_config=None):
        self.mode = (override_config or {}).get('reasoning_mode')
        return {'model':'offline-test','max_output_tokens':8000}

    def estimate_text_tokens(self,text,model_name):
        return len(str(text))//3

    def estimate_messages_tokens(self,messages,model_name):
        return sum(self.estimate_text_tokens(m.get('content',''),model_name) for m in messages)

    def _message_text(self,content):
        return str(content or '')

    def completion(self,messages=None,llm_kwargs=None,stream=False,tools=None,**kwargs):
        self.calls.append(('\n'.join(str(m.get('content','')) for m in messages),llm_kwargs,tools))
        part = SimpleNamespace(content=self.answer,reasoning_content='NOISY_PROVIDER_TRACE'*800,tool_calls=None)
        item = SimpleNamespace(choices=[SimpleNamespace(delta=part,message=part,finish_reason='stop')])
        return iter([item]) if stream else item


@pytest.fixture
def check(env,tmp_path,monkeypatch):
    env.path.write_text(STAMP+RESET,encoding='utf8')
    (Path(env.assets[0]['path'])/'pixels_native.dll').touch()
    crash(env)
    llm = Offline()
    events = []
    monkeypatch.setattr(EventBus,'emit',lambda topic,payload,*a,**kw:events.append((topic,payload)))
    client = AssistantRuntime(AIDefinitionManager(str(tmp_path/'rules'/'defs.json')),llm)
    env.manager.diagnosis_rules=RuleManager(env.ctx)
    attachment = dict(kind='diagnosis_context',source=dict(source_type='game',filename='Player.log',owner_type='log_viewer'),
                      selector=dict(mode='all'))

    def send(question,**flags):
        req=dict(assistant_id='assistant.log_game',owner_type='log_viewer',question=question,
                 override_config=dict(reasoning_mode='xhigh'),request_payload=dict(attachments=[attachment],**flags))
        return client.run_session(dict(session_id='check',assistant_context=req),active_context=env.ctx,reader=env.reader)
    return send,llm,events


@pytest.mark.parametrize('question,flags',[('检查就行',{}),('分析日志问题',{'diagnose':True}),('那下一个呢',{'followup':True})])
def test_check_is_one_short_request_and_only_returns_result(check,env,question,flags):
    send,llm,events=check
    raw=env.manager.platform_path.read_bytes()
    result=send(question,**flags)
    assert result['log_issues'][0]['event']=='fatal_exit'
    assert not result['actions']
    assert not result.get('reasoning_content') and 'NOISY_PROVIDER_TRACE' not in result['analysis']
    assert not [e for e in events if e[0]=='ai-chat-stream']
    assert llm.mode=='off' and len(llm.calls)==1
    prompt,options,tools=llm.calls[0]
    assert not tools and options['max_output_tokens']<=1800
    assert 'recommendation' in prompt and 'pixels_native.dll' in prompt and 'example.source' in prompt
    assert 'get_active_mod_list' not in prompt and 'NEVER_SEND' not in prompt
    assert env.manager.platform_path.read_bytes()==raw


def test_quiet_check_does_not_start_a_live_mod_inventory_tool(check,monkeypatch):
    send,llm,events=check
    def reject(*args,**kwargs):
        raise AssertionError('Historical check must not inspect the post-reset game list via AI tools')
    monkeypatch.setattr('backend.ai.assistant_runtime.AIToolExecutor',reject)
    result=send('检查就行')
    assert len(llm.calls)==1 and result['log_issues']


def test_save_local_matches_beyond_the_prompt_budget(check,env):
    send,llm,_=check
    env.path.write_text(''.join(STAMP+f'ERROR [Verse] Fault_{chr(65+i%26)}{chr(65+i//26)} {"A"*180}\n'
                               for i in range(110)),encoding='utf8')
    result=send('分析日志问题',diagnose=True)
    assert len(result['log_issues'])==80
    assert llm.calls[0][0].count('Fault_')<=18


def test_only_reasoning_still_gets_local_cards(check):
    send,llm,events=check
    llm.answer=''
    r=send('分析日志问题',diagnose=True)
    assert 'NOISY_PROVIDER_TRACE' not in str(r)
    assert '本地' in r['analysis'] and r['log_issues'][0]['event']=='fatal_exit'


def test_chat_and_explicit_deep_dive_retain_user_settings(check):
    send,llm,events=check
    result=send('翻译这条报错')
    assert not result.get('log_issues') and llm.mode=='xhigh'
    assert llm.calls[0][2] and llm.calls[0][1]['max_output_tokens']==8000
    result=send('请详细排查并列出原始证据')
    assert result.get('log_issues') and llm.calls[1][2] and llm.mode=='xhigh'


def test_brief_prompt_retains_line_zero_and_asked_issue_without_losing_local_rows():
    from backend.ai.log_check import compact_evidence
    rows=[dict(target_line=0,event='fatal_exit',message_preview='native.dll',crash_owner='mod.source')]
    rows += [dict(target_line=i,level='ERROR',message_preview=('Repeated noise '+str(i))*50,stack_preview='trace'*100)
             for i in range(1,2000)]
    rows[-1]['matched_mods']=[dict(package_id='mod.needed',name='Needed item')]
    facts=dict(errors=rows,source_type='game',filename='Player.log')
    value=compact_evidence(facts,'那 Needed item 呢？')
    assert len(json.dumps(value,ensure_ascii=False))<14000
    assert any(i['target_line']==0 for i in value['errors'])
    assert any(i['target_line']==1999 for i in value['errors'])
    assert len(facts['errors'])==2000 and len(facts['errors'][-1]['stack_preview'])==500
