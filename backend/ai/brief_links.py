"""Read public Steam metadata and author posts for one description. Never follow arbitrary URLs."""
import json
import re
import sqlite3
import threading
import time
from contextlib import closing
from hashlib import sha256
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

_HOST = r"(?<![\w./@-])(?:https?://)?(?:www\.)?steamcommunity\.com/"
_ITEM = re.compile(_HOST + r"(?:sharedfiles|workshop)/filedetails/?\?(?:[^\s<>[\]#?]*?&)?id=(\d{6,20})(?![\w-])", re.I)
_TOPIC = re.compile(_HOST + r"(?:sharedfiles|workshop)/filedetails/discussion/(\d{6,20})/(\d{6,21})(?![\w-])", re.I)
_ID = re.compile(r"\d{6,20}")
_RELEVANT = re.compile(r"compatib|conflict|supported\s+mods|mod\s+list|兼容|相容|冲突|衝突|支持.{0,8}(?:mod|模组)", re.I)
_SKIP_TOPIC = re.compile(r"request|suggestion|feedback|(?:back|buck)[ _-]?up|mirror|download|changelog|申请|建议|请求|备份|下載|下载", re.I)
_LIMIT = 300
_TTL = 86400
_LOCKS = [threading.Lock() for _ in range(32)]
_PAUSED = {}
_GATE = threading.Lock()


def item_url(wid):
    return "https://steamcommunity.com/sharedfiles/filedetails/?id=" + wid


def extract_links(text, owner=""):
    text = unescape(str(text or ""))
    ids = dict.fromkeys(_ITEM.findall(text))
    ids.pop(str(owner), None)
    topics = dict.fromkeys(f"https://steamcommunity.com/workshop/filedetails/discussion/{wid}/{tid}/"
                           for wid, tid in _TOPIC.findall(text))
    # Check support threads before generic requests or feedback threads.
    priority = set()
    for m in _TOPIC.finditer(text):
        if _RELEVANT.search(text[max(0, m.start()-170):m.start()]):
            priority.add(f"https://steamcommunity.com/workshop/filedetails/discussion/{m[1]}/{m[2]}/")
    return list(ids), sorted(topics, key=lambda url: url not in priority)


def _text(node):
    """Keep workshop anchor identity when converting Steam HTML back to plain data."""
    if not node:
        return ""
    for child in node.select("script, style, form, iframe, .bb_quote, blockquote, .commentthread_comment_actions"):
        child.decompose()
    for anchor in node.select("a[href]"):
        match = _ITEM.fullmatch(anchor["href"].split("#")[0]) or _ITEM.match(anchor["href"])
        topic = _TOPIC.match(anchor["href"])
        label = anchor.get_text(" ", strip=True)
        if match:
            anchor.replace_with(f'[url={item_url(match[1])}]{label or match[1]}[/url]')
        elif topic:
            anchor.replace_with(f'{label} https://steamcommunity.com/workshop/filedetails/discussion/{topic[1]}/{topic[2]}/')
    for img in node.select("img"):
        src = img.get("src", "")
        if src.startswith("https://") and "emoticon" not in src:
            img.replace_with("[img]" + src + "[/img]")
    for br in node.select("br"):
        br.replace_with("\n")
    for tag in node.select("li, p, h1, h2, h3, .bb_h1, .bb_h2, .bb_h3"):
        tag.insert_after("\n")
    return re.sub(r"\n{3,}", "\n\n", node.get_text().replace("\r","")).strip()[:65000]


def parse_item(html, wid):
    doc = BeautifulSoup(html, "lxml")
    title = doc.select_one(".workshopItemTitle")
    body = doc.select_one(".workshopItemDescription, #highlightContent")
    if not title or not body or doc.select_one(".collectionChildren, .collectionItemDetails"):
        return None
    if not (doc.select_one('a[href*="/app/294100"], [data-appid="294100"]') or
            re.search(r"\b(?:g_nAppID|g_AppID)\s*=\s*['\"]?294100\b", html)):
        return None
    canonical = doc.select_one('link[rel="canonical"][href], meta[property="og:url"][content]')
    if canonical:
        ids, _ = extract_links(canonical.get("href") or canonical.get("content"))
        if ids and ids != [wid]:
            return None
    name, text = title.get_text(" ",strip=True)[:240], _text(body)
    if not name or not text:
        return None
    return dict(workshop_id=wid,title=name,description=text,source="http",consumer_app_id=294100,item_type="mod")


def _author(node):
    anchor = node.select_one('.authorline a[data-miniprofile], a.author, a.commentthread_author_link, '
                             '.authorline a[href*="/id/"], .authorline a[href*="/profiles/"], '
                             '.commentthread_comment_author a[data-miniprofile], .forum_op_avatar a')
    if not anchor:
        return set()
    keys = set()
    mini = anchor.get("data-miniprofile", "")
    if mini.isdigit():
        keys.add("mini:" + mini)
    href = anchor.get("href", "").split("?")[0].rstrip("/")
    if re.fullmatch(r"https?://steamcommunity\.com/(?:id|profiles)/[^/]+", href):
        keys.add(href.casefold())
    return keys


def parse_topic(html):
    doc = BeautifulSoup(html, 'lxml')
    op = doc.select_one(".forum_op, [id^='forum_op_'], .forumtopic_op")
    if not op:
        return ""
    writer = _author(op)
    title = op.select_one(".topic, .topic_title, .forum_topic_title")
    content = op.select_one(".content, .topiccontent, .topic_content, .forum_op_content")
    if not content:
        return ""
    parts = [title.get_text(" ", strip=True)[:220] if title else "", _text(content)]
    for comment in doc.select(".commentthread_comment")[:100]:
        if writer and writer.intersection(_author(comment)):
            parts.append(_text(comment.select_one(".commentthread_comment_text")))
    return "\n".join(filter(None,parts)).strip()[:78000]


def _request(method, url, data=None):
    from backend.managers.mgr_network import build_retry_session
    from backend.managers.mgr_steam_api import SteamWebAPI
    domain = urlsplit(url).hostname
    with _GATE:
        if time.monotonic() < _PAUSED.get(domain, 0):
            raise OSError("Steam is cooling down")
    with build_retry_session(total=0, connect=0, read=0, redirect=0) as session:
        opts = SteamWebAPI._build_request_kwargs(timeout=(3.5, 7))
        with session.request(method,url,data=data,stream=True,allow_redirects=False,**opts) as response:
            if response.status_code == 429:
                wait = response.headers.get("Retry-After", "")
                with _GATE:
                    _PAUSED[domain] = time.monotonic() + max(90, int(wait) if wait.isdigit() else 180)
            if response.status_code != 200:
                raise OSError("Steam response unavailable")
            raw = bytearray()
            for chunk in response.iter_content(64 * 1024):
                raw.extend(chunk)
                if len(raw) > 6 * 1024**2:
                    raise OSError("Steam response too large")
    return raw.decode("utf-8-sig", errors="replace")


def _api(ids):
    from backend.managers.mgr_steam_api import SteamWebAPI
    data = {"itemcount":len(ids), **{f"publishedfileids[{i}]":wid for i,wid in enumerate(ids)}}
    payload = json.loads(_request("POST", SteamWebAPI.PUBLISHED_FILE_DETAILS_URL, data))
    rows = {}
    for item in payload["response"]["publishedfiledetails"]:
        if not isinstance(item, dict) or item.get("result") != 1:
            continue
        row = SteamWebAPI._normalize_published_file_item(item, source="legacy")
        if row["workshop_id"] in ids:
            rows[row["workshop_id"]] = row
    return rows


class SteamBriefLinks:
    """This cache is separate from subscription metadata. An HTML fallback cannot replace API data."""
    def __init__(self, path, api=None, page=None):
        self.path = Path(path)
        self.api = api or _api
        self.page = page or (lambda url: _request("GET",url))

    def cached(self, keys):
        if not keys or not self.path.exists():
            return {}
        result = {}
        try:
            with closing(sqlite3.connect(self.path.resolve().as_uri()+'?mode=ro',uri=True,timeout=3)) as db:
                for i in range(0,len(keys),400):
                    part = keys[i:i+400]
                    qs = ','.join('?' for _ in part)
                    for key, raw in db.execute(f'SELECT k, payload FROM links WHERE k IN ({qs})',part):
                        value = json.loads(raw)
                        if isinstance(value,dict):
                            result[key] = value
        except (sqlite3.Error, ValueError, OSError):
            pass
        return result

    def _put(self, values):
        if not values:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path,timeout=5)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS links(k TEXT PRIMARY KEY, source TEXT NOT NULL, payload TEXT NOT NULL)")
            db.executemany("""INSERT INTO links VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET
                            source=excluded.source,payload=excluded.payload
                            WHERE links.source!='api' OR excluded.source='api'""",
                           [(k,v["source"],json.dumps(v,ensure_ascii=False)) for k,v in values.items()])

    def items(self, ids, *, refresh=False):
        ids = list(dict.fromkeys(str(k) for k in ids if _ID.fullmatch(str(k))))[:_LIMIT]
        cache = self.cached(ids)
        now = int(time.time())
        pending = [k for k in ids if refresh or k not in cache or
                   now-cache[k].get('checked',0) >= (_TTL if cache[k].get('source')=='api' else 90)]
        new, rejected, fallback = {}, set(), []
        # Reuse the workshop browser's fresh API records only on a cold lookup. Never let
        # a previous API snapshot mask recovery from an HTML fallback.
        if not refresh and self.api is _api:
            cold = [k for k in pending if k not in cache]
            if cold:
                try:
                    from backend.managers.mgr_steam_api import SteamWebAPI
                    known = SteamWebAPI.fetch_item_details(cold, only_cache=True)[0]
                    for wid, row in known.items():
                        title, desc = row.get("title"), row.get("description")
                        if (title and desc and row.get("item_type") == "mod"
                                and str(row.get("consumer_app_id")) == "294100"
                                and not (row.get("status") or {}).get("banned")):
                            cache[wid] = dict(workshop_id=wid,title=title[:240],description=desc[:65000],source="api",checked=now)
                    pending = [k for k in pending if k not in cold or k not in cache]
                except Exception:
                    pass
        for i in range(0,len(pending),100):
            group = pending[i:i+100]
            try:
                results = self.api(group)
            except (OSError, ValueError, KeyError, TypeError, RuntimeError):
                results = {}
            for wid in group:
                row = results.get(wid) or {}
                if ((row.get("consumer_app_id") and str(row["consumer_app_id"]) != "294100")
                        or row.get("item_type","mod") != "mod" or (row.get("status") or {}).get('banned')):
                    rejected.add(wid)
                    continue
                name = str(row.get("title") or "").strip()
                description = str(row.get("description") or "").strip()
                if name and description and str(row.get("workshop_id",wid)) == wid:
                    new[wid] = dict(workshop_id=wid,title=name[:240],description=description[:65000],
                                    source="api",checked=now)
                elif wid not in cache or cache[wid].get("source") != "api":
                    fallback.append(wid)
        # A failed mass API call must not turn into hundreds of individual page requests.
        for wid in fallback[:4]:
            if wid in cache and not refresh and now-cache[wid].get('checked',0)<_TTL:
                continue
            try:
                row = parse_item(self.page(item_url(wid)),wid)
                if row:
                    new[wid] = dict(row,checked=now)
            except (OSError,ValueError,RuntimeError):
                continue
        self._put(new)
        cache.update(new)
        return {k:dict(cache[k], stale=k in pending and k not in new)
                for k in ids if k in cache and k not in rejected}

    def _topic(self, url, refresh):
        previous = self.cached([url]).get(url,{})
        now = int(time.time())
        if not refresh and previous and now-previous['checked']<_TTL:
            return previous['text'],False
        try:
            text = parse_topic(self.page(url))
            if text:
                self._put({url:dict(source="http",checked=now,text=text)})
                return text,False
        except (OSError,ValueError,RuntimeError):
            pass
        return previous.get('text',''),True

    def resolve(self, text, owner="", *, refresh=False, mod=None):
        direct, topics = extract_links(text,owner)
        lock = _LOCKS[hash((self.path,owner or text[:128])) % len(_LOCKS)]
        with lock:
            return self._resolve(direct,topics,owner,refresh,mod or {})

    def _resolve(self, direct, topics, owner, refresh, mod):
        excerpts, threads = [], []
        ids = dict.fromkeys(direct)
        items = self.items(direct,refresh=refresh) if direct else {}
        truncated = len(topics)>3
        incomplete = False
        for url in topics[:3]:
            content, stale = self._topic(url, refresh)
            incomplete |= stale
            related, _ = extract_links(content,owner)
            title = content.partition("\n")[0][:100]
            excluded = bool(_SKIP_TOPIC.search(title))
            threads.append(dict(url=url,title=title,count=len(related),stale=stale,excluded=excluded))
            if content and not excluded:
                ids.update(dict.fromkeys(related))
                # Preserve original labels and their IDs for validation. No posts by unrelated users.
                excerpts.append(content)
        ids = list(ids)
        truncated |= len(ids)>_LIMIT
        ids = ids[:_LIMIT]
        additional = [wid for wid in ids if wid not in direct]
        if additional:
            items.update(self.items(additional,refresh=refresh))
        mentions, names, evidence, unresolved = [], [], [], []
        labels = {}
        for excerpt in excerpts:
            for url, label in re.findall(r"\[url=([^\]]+)\]([^\[]+)\[/url\]", excerpt, re.I):
                if match := _ITEM.match(url):
                    labels[match[1]] = label.strip()[:240]
        for wid in ids:
            item = items.get(wid)
            if not item:
                incomplete = True
                unresolved.append(dict(workshop_id=wid, name=labels.get(wid) or "Steam #" + wid))
                continue
            incomplete |= item.get('stale',False)
            title = item['title']
            mentions.append(dict(name=title,workshop_id=wid,source=item['source'],stale=item['stale']))
            if wid in direct:
                names.append(f'[url={item_url(wid)}]{title}[/url]')
                # Extract only explicit reciprocal references to this mod. No recursive lookups.
                keys = [str(mod.get(k) or '').strip() for k in ('package_id','name')]
                for line in item['description'].splitlines():
                    if _RELEVANT.search(line) and (owner in extract_links(line)[0] or any(
                            len(k)>=5 and k.casefold() in line.casefold() for k in keys)):
                        evidence.append(title + " — " + line[:400])
                        break
        direct_text = "\n".join(evidence + names)
        # Compact URL markup in long support lists, leaving the validation text unchanged.
        source = "\n".join(excerpts)
        compact = re.sub(r"\[url=[^\]]+\]([^\[]*)\[/url\]",r"\1",source,flags=re.I)
        context = "\n".join(filter(None,[direct_text,compact]))
        truncated |= len(context)>12000
        context = context[:12000]
        signature = json.dumps([context, [(i["workshop_id"],i["name"]) for i in mentions]],ensure_ascii=False)
        return dict(items=mentions,topics=threads,context=context,unresolved=unresolved,
                    original="\n".join([direct_text,source])[:80000],
                    digest=sha256(signature.encode("utf8")).hexdigest() if context else "",
                    incomplete=incomplete,truncated=truncated,checked=int(time.time()))
