"""Public Steam links in AI briefs. Network and model calls are replaced with local fakes."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import json

import pytest

from backend.ai.brief_links import SteamBriefLinks, extract_links, parse_item, parse_topic, item_url
from backend.ai.mod_briefs import BriefLibrary, model_request


A, B, ROOT = "3823345404", "12345678", "1966995052"
TOPIC = "https://steamcommunity.com/workshop/filedetails/discussion/1966995052/2447091420213612747/"
HEAD = f'[h1]Supported mods[/h1]\n[url={item_url(A)}]Old title[/url]\n{TOPIC}'
THREAD = f"""
<div class="forum_op"><div class="authorline"><a data-miniprofile="123">Writer</a></div>
  <div class="topic">Supported mods list</div><div class="content">These are the supported mods.</div></div>
<div class="commentthread_comment"><a class="commentthread_author_link" data-miniprofile="123">Writer</a>
  <div class="commentthread_comment_text">v1.7.4<br><a href="{item_url(B)}">Magic pack</a><br>
  <div class="bb_quote">Incompatible with Troll.</div>Incompatible with Old UI.</div></div>
<div class="commentthread_comment"><a class="commentthread_author_link" data-miniprofile="456">Writer</a>
  <div class="commentthread_comment_text">Incompatible with Guest.<a href="{item_url('66666666')}">Guest</a></div></div>
<a href="{item_url('77777777')}">More discussions</a>"""


def page(wid, title='HTML title', app=294100):
    return f"""<a href="https://store.steampowered.com/app/{app}">Game</a>
    <div class="workshopItemTitle">{title}</div>
    <div id="highlightContent" class="workshopItemDescription">Body<br>
    <a href="{item_url(B)}">Magic pack</a><script>Bad()</script></div>"""


def details(wid, name='API title', desc='Details', **extra):
    return dict(workshop_id=wid, title=name, description=desc, consumer_app_id=294100, item_type='mod', **extra)


def test_strict_routes_filters_navigation_and_uses_only_author_replies():
    urls = HEAD + '\n' + TOPIC + '?l=schinese\n' + item_url(A) + '\n' + item_url(ROOT)
    urls += '\nhttps://steamcommunity.com.evil.invalid/sharedfiles/filedetails/?id=00000000'
    urls += '\nhttps://notsteamcommunity.com/sharedfiles/filedetails/?id=22222222'
    assert extract_links(urls, ROOT) == ([A], [TOPIC])
    post = parse_topic(THREAD)
    assert 'Magic pack' in post and item_url(B) in post and 'Old UI' in post
    assert 'Guest' not in post and 'More discussions' not in post and 'Troll' not in post
    assert parse_topic('<title>Please sign in</title>') == ''
    item = parse_item(page(A), A)
    assert item['title'] == 'HTML title' and item_url(B) in item['description']
    assert 'Bad()' not in item['description']
    assert not parse_item(page(A,app=234), A)
    assert not parse_item('<title>Steam Community :: Error</title>', A)


def test_api_primary_individual_fallback_durable_upgrade_and_no_downgrade(tmp_path):
    cache = tmp_path / 'links.sqlite'
    api = Mock(return_value={A:details(A)})
    web = Mock(return_value=page(B))
    links = SteamBriefLinks(cache, api, web)
    rows = links.items([A,B,A])
    api.assert_called_once_with([A,B])
    web.assert_called_once_with(item_url(B))
    assert [rows[i]['source'] for i in (A,B)] == ['api','http']
    assert SteamBriefLinks(cache).cached([B])[B]['title'] == 'HTML title'
    api.return_value = {B:details(B, 'New name', 'New description')}
    assert links.items([B], refresh=True)[B]['title'] == 'New name'
    assert SteamBriefLinks(cache).cached([B])[B]['description'] == 'New description'
    api.side_effect = TimeoutError()
    web.return_value = page(B, 'old fallback')
    assert links.items([B], refresh=True)[B]['title'] == 'New name'
    assert SteamBriefLinks(cache).cached([B])[B]['source'] == 'api'


def test_missing_detail_or_bad_html_never_replaces_valid_cache(tmp_path):
    api, web = Mock(side_effect=TimeoutError()), Mock(return_value=page(A))
    links = SteamBriefLinks(tmp_path/'x', api, web)
    assert links.items([A])[A]['source']=='http'
    api.side_effect = None
    api.return_value = {A:details(A,'', ''), B:dict(details(B), consumer_app_id=730)}
    web.return_value = '<html>Please sign in</html>'
    rows = links.items([A,B],refresh=True)
    assert rows[A]['title']=='HTML title' and B not in rows
    assert links.cached([A])[A]['title']=='HTML title'


def test_explicit_relationships_only_one_hop_and_no_api_for_discussion_ids(tmp_path):
    api = Mock(side_effect=lambda ids:{wid:details(wid,'Resolved '+wid, 'Related content ' + item_url('987654321')) for wid in ids})
    web = Mock(return_value=THREAD)
    links = SteamBriefLinks(tmp_path/'x',api,web)
    result = links.resolve(HEAD, ROOT)
    web.assert_called_once_with(TOPIC)
    assert [row['workshop_id'] for row in result['items']]==[A,B]
    assert 'Old UI' in result['context'] and 'Guest' not in result['context']
    assert '987654321' not in result['context']
    assert set(i for args in api.call_args_list for i in args.args[0])=={A,B}
    again = links.resolve(HEAD,ROOT)
    assert again['digest']==result['digest'] and web.call_count==1


def test_cached_translation_survives_upgraded_links_only_relationships_sent(tmp_path):
    mod = dict(package_id='test.example',name='Example',path_hash='asset',workshop_id=ROOT,description=HEAD)
    lib = BriefLibrary(tmp_path/'lib.sqlite')
    original = lib.generate(mod, {}, lambda text: dict(translation='已翻译',related=[],conflicts=[]))
    assert original['state']=='ready'
    links = SteamBriefLinks(tmp_path/'links.sqlite', lambda ids:{i:details(i, 'Mod '+i) for i in ids}, lambda url:THREAD)
    report = links.resolve(HEAD,ROOT)
    info = {'_brief_links':report}
    def complete(messages, llm_kwargs):
        assert 'Old UI' in messages[1]['content'] and 'Guest' not in messages[1]['content']
        assert '"translation"' not in messages[0]['content']
        answer = json.dumps(dict(conflicts=['Old UI','Guest','Magic pack'],related=['Magic pack']))
        return NS(choices=[NS(message=NS(content=answer),finish_reason='stop')])
    llm=Mock(side_effect=complete)
    manager=NS(_get_llm_kwargs=lambda _: {}, llm=NS(completion=llm),_message_text=str,
               _split_inline_reasoning_from_content=lambda text:(text,None))
    request = model_request(manager, links=report)
    reviewed = lib.generate(mod,info,request)
    assert reviewed['state']=='ready' and reviewed['translation']==original['translation']
    assert [item['name'] for item in reviewed['conflicts']]==['Old UI']
    assert reviewed['related'][0]['workshop_id']==B
    lib.generate(mod,info,request)
    assert llm.call_count==1
    assert lib.status(mod,{})['links']['digest']==report['digest']


def test_request_threads_are_not_support_lists_and_unknown_labels_keep_their_links(tmp_path):
    api = Mock(return_value={})
    forums = [THREAD, THREAD.replace("Supported mods list","Icon Request thread").replace(B,"99999999")]
    web = Mock(side_effect=lambda url: forums.pop(0) if '/discussion/' in url else '')
    links = SteamBriefLinks(tmp_path/'cache',api,web)
    second = TOPIC.replace('2447091420213612747','1743390429216631696')
    result = links.resolve(TOPIC+'\n'+second, ROOT)
    assert result['topics'][1]['excluded'] is True
    assert '99999999' not in result['original']
    assert [item['name'] for item in result['unresolved']] == ['Magic pack']
    api.assert_called_once_with([B])


def test_429_suppresses_extra_page_calls_and_keeps_original(tmp_path):
    web=Mock(side_effect=OSError('blocked'))
    links=SteamBriefLinks(tmp_path/'links.sqlite',lambda _: {},web)
    result=links.resolve(HEAD,ROOT)
    assert result['incomplete'] and not result['items']
    assert not result['context']
    assert 'blocked' not in str(result)
