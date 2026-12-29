"""Bound the model input. Only fetch configured public feeds, not article bodies."""
import concurrent.futures as cf
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import source_pool

ROOT = Path(__file__).resolve().parent

CORE_INFRA = re.compile(
    r'multi[- ]?agent|agent[- ]?(?:orchestrat|harness|runtime|framework|sandbox|memory|eval|gateway|workflow|ide)'
    r'|llm[- ]?rout(?:ing|er)|model[- ]?rout(?:ing|er)|ai[- ]?gateway|auto[- ]?rout(?:ing|er)'
    r'|context[- ]?(?:engineering|compress|compact|manag|window)|token[- ]?(?:optim|reduc|sav|compress|budget)'
    r'|prompt[- ]?cach|kv[- ]?cach|prefill[- ]?decode|speculative|cascade|tool[- ]?(?:use|call|search)'
    r'|\bmcp\b|\ba2a\b|orchestrat|sandbox|sub[- ]?agent|worktrees?|\bswarm\b|fleet of (?:bots|agents)|remote runtime|control[- ]?plane|guardrail|observabil'
    r'|多智能体|多\s*agent|编排|模型路由|任务调度|任务路由|路由|网关|上下文|压缩|缓存|降本|省\s*token|沙箱|底座|评测',
    re.I,
)
CODING = re.compile(
    r'coding[- ]?agent|agentic[- ]?cod|claude[- ]?code|codex|opencode|code[- ]?review|codebase|code[- ]?search|swe[- ]?bench|编程智能体|代码检索|代码审查|自动编程',
    re.I,
)
MATCH = re.compile(
    r'agent|harness|token|cache|context|codex|claude code|tool call|inference|mcp|\brag\b|\beval(?:s|uation)?\b'
    r'|retrieval|rout(?:ing|er)|gateway|tool[- ]?use|memory|sandbox|orchestrat|workflow|multi[- ]?agent'
    r'|智能体|路由|调度|检索|记忆|工具调用|沙箱|工作流|压缩|上下文|推理|缓存|编排|评测|底座',
    re.I,
)
NOISE_REPO = re.compile(
    r'\bawesome[- _]|cursor[- ]?rules|skills?[- ]?(?:pack|collection|list|library|for coding agents)'
    r'|slash-command workflows|design vocabulary|ai slop|deslop|microcopy|linkedin|wechat|sprite[- ]?forge'
    r'|game art|launch films|vibe[- ]?trading|trading agent|hacking agent|red team|cats at the bottom|design\.md',
    re.I,
)
STRONG_INFRA = re.compile(
    r'orchestrat|harness|runtime|framework|rout(?:ing|er)|gateway|sandbox|context[- ]?(?:compress|compact|engine)'
    r'|token[- ]?(?:optim|compress)|kv[- ]?cach|prompt[- ]?cach|\bmcp\b|\ba2a\b|eval(?:uation)?|benchmark|observabil|memory',
    re.I,
)

NEWS_DAYS = 7
ROOKIE_DAYS = 30
VALID_LICENSES = {
    'MIT', 'Apache-2.0', 'BSD-2-Clause', 'BSD-3-Clause', 'ISC', '0BSD',
    'MPL-2.0', 'GPL-2.0', 'GPL-3.0', 'LGPL-2.1', 'LGPL-3.0', 'AGPL-3.0', 'Unlicense',
}


def github_headers():
    headers = {'User-Agent': 'AgentDaily/1.0'}
    token = os.environ.get('GITHUB_TOKEN', '').strip()
    if token:
        headers['Authorization'] = 'Bearer ' + token
    return headers


def is_noise_repo(name, desc, topics=()):
    text = ' '.join([name, desc, *topics])
    if NOISE_REPO.search(text) and not STRONG_INFRA.search(text):
        return True
    repo_part = name.split('/')[-1]
    if re.match(r'^awesome[-_.]', repo_part, re.I):
        return True
    if re.fullmatch(r'(?:[\w-]*[-_])?skills?$', repo_part, re.I) and not STRONG_INFRA.search(desc):
        return True
    return False


def news_start(now):
    # Publication dates use the Shanghai calendar, including the issue date.
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=NEWS_DAYS - 1)


def parse(raw, name, now):
    release = bool(re.fullmatch(r'[\w.-]+/[\w.-]+', name))
    start = now - timedelta(hours=48) if release else news_start(now)
    if b'<!ENTITY' in raw.upper():
        raise ValueError("entity")
    tree = ET.fromstring(raw)
    entries = tree.findall('.//{*}item') + tree.findall('.//{*}entry')
    if not entries:
        raise ValueError("empty feed")
    rows = []
    for entry in entries:
        def read(tag):
            return (entry.findtext('{*}' + tag) or '').strip()
        try:
            stamp = read('published') or read('updated') or read('date')
            if not stamp and not read('pubDate') and name == '美团技术团队':
                match = re.match(r'https://tech\.meituan\.com/(\d{4}/\d{2}/\d{2})/', read('link'))
                if match:
                    stamp = match[1].replace('/', '-') + 'T00:00:00+08:00'
            dt = datetime.fromisoformat(stamp) if stamp else parsedate_to_datetime(read('pubDate'))
            if not dt.tzinfo or not start <= dt <= now:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        link = entry.find('{*}link')
        url = link.get('href') or link.text if link is not None else ''
        title = ' '.join(read('title').split())[:135]
        if not url or not url.startswith('https://') or len(url) > 300:
            continue
        if release:
            if re.search(r'alpha|nightly|canary', title, re.I):
                continue
        else:
            snippet = title + ' ' + read('description')[:240] + ' ' + read('summary')[:240]
            if not CORE_INFRA.search(snippet) and not CODING.search(title) and not MATCH.search(snippet):
                continue
        rows.append([dt.astimezone(now.tzinfo).isoformat(timespec='minutes'), name, title, url])
    return sorted(rows, reverse=True)[:2 if '/' in name else 4]


def trending(raw, period):
    """Use the period-specific count only. Never substitute total stars."""
    page = raw.decode('utf-8', errors='replace')
    rows = []
    for block in re.findall(r'<article\b[^>]*>(.*?)</article>', page, re.S | re.I):
        project = re.search(r'<h[23]\b.*?href="/([\w.-]+/[\w.-]+)"', block, re.S)
        label = 'today' if period == 'daily' else 'this week'
        text = html.unescape(re.sub('<[^>]+>', ' ', block))
        growth = re.search(r'([\d,]+)\s+stars?\s+' + label, text, re.I)
        if not project or not growth:
            continue
        desc = re.search(r'<p\b[^>]*>(.*?)</p>', block, re.S)
        summary = ' '.join(html.unescape(re.sub('<[^>]+>', ' ', desc[1])).split()) if desc else ''
        combined = project[1] + ' ' + summary
        if is_noise_repo(project[1], summary):
            continue
        if CORE_INFRA.search(combined) or CODING.search(combined) or MATCH.search(combined):
            anchor = re.search(r'href="/[^"]+/stargazers"[^>]*>(.*?)</a>', block, re.S)
            count = re.sub(r'<[^>]+>', '', anchor[1]).strip().replace(',', '') if anchor else ''
            rows.append([int(growth[1].replace(',', '')), project[1], summary[:140], int(count) if count.isdigit() else 0])
    if 'stars ' + ('today' if period == 'daily' else 'this week') not in page and not rows:
        raise ValueError('unrecognized trending layout')

    def trend_rank(row):
        gain, name, desc, total = row
        rate = gain / (total - gain) if total > gain else 0
        text = name + ' ' + desc
        hot_abs = gain >= (300 if period == 'daily' else 1000)
        return bool(CORE_INFRA.search(text)), bool(CODING.search(text)), hot_abs, gain if hot_abs else 0, rate, gain

    return sorted(rows, key=trend_rank, reverse=True)[:10]


def show_hn(now):
    url = 'https://hn.algolia.com/api/v1/search_by_date?tags=show_hn&hitsPerPage=50'
    with urllib.request.urlopen(url, timeout=10) as res:
        hits = json.load(res)['hits']
    rows = []
    for hit in hits:
        title = ' '.join((hit.get('title') or '').split())[:135]
        dt = datetime.fromisoformat(hit['created_at'])
        if news_start(now) <= dt <= now and (CORE_INFRA.search(title) or MATCH.search(title)):
            item_url = 'https://news.ycombinator.com/item?id=' + str(int(hit['objectID']))
            rows.append([dt.astimezone(now.tzinfo).isoformat(timespec='minutes'), 'Show HN', title, item_url])
    return sorted(rows, reverse=True)[:5]


def projects(raw, *, rookie=False):
    rows = []
    for repo in json.loads(raw)['items']:
        name = repo['full_name']
        desc = ' '.join((repo.get('description') or '').split())
        topics = repo.get('topics') or []
        if is_noise_repo(name, desc, topics):
            continue
        spdx = (repo.get('license') or {}).get('spdx_id')
        if rookie and spdx not in VALID_LICENSES:
            continue
        text = ' '.join([name, desc, *topics])
        if not CORE_INFRA.search(text) and not CODING.search(text):
            continue
        row = dict(
            repo=name,
            total_stars=repo['stargazers_count'],
            created=repo['created_at'],
            summary=desc[:140],
        )
        if spdx:
            row['license'] = spdx
        rows.append(row)
    return rows


def diverse(rows, limit):
    # Take one article per source before a second article from the same feed.
    counts, ranked, urls = {}, [], set()
    for row in sorted(rows, reverse=True):
        name, url = row[1], row[-1]
        if url in urls:
            continue
        urls.add(url)
        ranked.append((counts.get(name, 0), row))
        counts[name] = counts.get(name, 0) + 1
    return [row for _, row in sorted(ranked, key=lambda pair: pair[0])[:limit]]


def rookie_pool(hits, now):
    """Keep verified, license-backed new agent infra repos created within ROOKIE_DAYS."""
    unique = {}
    for hit in hits:
        created = datetime.fromisoformat(hit['created'])
        if not created.tzinfo or not now - timedelta(days=ROOKIE_DAYS) <= created <= now:
            continue
        key = hit['repo'].casefold()
        if key not in unique or hit['total_stars'] > unique[key]['total_stars']:
            unique[key] = hit
    return sorted(unique.values(), key=lambda h: (-h['total_stars'], h['repo']))[:20]


def collect(cfg, now, history=()):
    feeds = {**cfg['feeds'], **{repo: f'https://github.com/{repo}/releases.atom'
                              for repo in cfg['releases']}}
    feeds.update({period: 'https://github.com/trending?since=' + period for period in ('daily', 'weekly')})

    seen_repos = set()
    for row in history:
        for val in row:
            ident = source_pool.identify(val)
            if ident and ident.startswith('repo:'):
                seen_repos.add(ident.removeprefix('repo:'))

    searches = cfg.get('github_search', {})
    for name, term in searches.items():
        query = f'{term} archived:false fork:false'
        if name.startswith('新锐') or name.startswith('新秀'):
            start = (now - timedelta(days=ROOKIE_DAYS)).astimezone(timezone.utc)
            query += ' created:>=' + start.strftime('%Y-%m-%dT%H:%M:%SZ')
            per_page = 60
        else:
            query += f' pushed:>={(now - timedelta(days=30)).date()}'
            per_page = 100
        params = dict(q=query, sort='stars', order='desc', per_page=per_page)
        feeds[name] = 'https://api.github.com/search/repositories?' + urllib.parse.urlencode(params)

    search_lock = threading.Lock()
    has_gh_token = bool(os.environ.get('GITHUB_TOKEN', '').strip())

    def get(name):
        try:
            headers = github_headers() if name in searches else {'User-Agent': 'AgentDaily/1.0 RSS reader'}
            req = urllib.request.Request(feeds[name], headers=headers)
            if name in searches and not has_gh_token:
                with search_lock:
                    time.sleep(1.2)
                    with urllib.request.urlopen(req, timeout=10) as res:
                        raw = res.read(2500000)
            else:
                with urllib.request.urlopen(req, timeout=10) as res:
                    raw = res.read(2500000)
            if name in ('daily', 'weekly'):
                return name, trending(raw, name)
            if name in searches:
                return name, projects(raw, rookie=name.startswith(('新锐', '新秀')))
            return name, parse(raw, name, now)
        except Exception as exc:
            if name == 'Show HN':
                try:
                    return name, show_hn(now)
                except Exception:
                    pass
            return name, type(exc).__name__

    with cf.ThreadPoolExecutor(6) as pool:
        results = dict(pool.map(get, feeds))
    failures = {k: v for k, v in results.items() if isinstance(v, str)}
    growth = {k: results.pop(k) for k in ('daily', 'weekly')}
    for name in searches:
        hits = results.pop(name)
        is_new = name.startswith(('新锐', '新秀'))
        if isinstance(hits, list):
            fresh = [h for h in hits if h['repo'].casefold() not in seen_repos]
            growth[name] = fresh[:60 if is_new else 15]
        else:
            growth[name] = []
    rows = [r for v in results.values() if isinstance(v, list) for r in v]
    # Reserve the candidate budget for articles; version feeds are discovery hints.
    articles = [row for row in rows if row[1] in cfg['feeds']]
    releases = [row for row in rows if row[1] not in cfg['feeds']]
    candidates = diverse(articles, 45) + diverse(releases, 8)
    return candidates, failures, growth


def _norm_url(url):
    u = urllib.parse.urlsplit(url.strip())
    host = (u.hostname or '').lower().removeprefix('www.')
    path = u.path.rstrip('/')
    return f'{host}{path}'


def _engagement(score, comments):
    s = score if isinstance(score, int) and score >= 0 else 0
    c = comments if isinstance(comments, int) and comments >= 0 else 0
    return c + 0.25 * s


def _infer_platform(url):
    if not url:
        return ''
    host = (urllib.parse.urlsplit(url).hostname or '').lower().removeprefix('www.')
    if host == 'news.ycombinator.com':
        return 'HN'
    if host.endswith('reddit.com'):
        return 'Reddit'
    if host in ('x.com', 'twitter.com'):
        return 'X'
    if host == 'github.com':
        return 'GitHub'
    return '论坛'


def enrich_popularity(items):
    """Verify public counters from GitHub, HN Algolia, and Reddit JSON endpoints."""
    def fetch(url, headers=None):
        req = urllib.request.Request(url, headers=headers or {'User-Agent': 'AgentDaily/1.0'})
        try:
            with urllib.request.urlopen(req, timeout=6) as res:
                return json.loads(res.read(1500000))
        except (OSError, ValueError, http.client.HTTPException):
            return None

    def enrich_project(item):
        if item.get('section') == '飙升热项':
            return
        match = re.fullmatch(r'https://github\.com/([a-zA-Z0-9-]{1,39})/([a-zA-Z0-9._-]{1,100})/?', item.get('url', ''))
        if not match:
            return
        repo = fetch(f'https://api.github.com/repos/{match.group(1)}/{match.group(2)}', github_headers())
        if not isinstance(repo, dict):
            return
        stars = repo.get('stargazers_count')
        if type(stars) is int and stars >= 0:
            item['stars'] = stars
        if not item.get('created') and isinstance(repo.get('created_at'), str):
            try:
                item['created'] = datetime.fromisoformat(repo['created_at']).date().isoformat()
            except ValueError:
                pass

    def enrich_news(item):
        heat = item.get('popularity')
        if not isinstance(heat, dict):
            return
        heat.setdefault('platform', '')
        heat.setdefault('score', -1)
        heat.setdefault('comments', -1)

        # 1. Exact GitHub author/org follower count.
        github = re.fullmatch(r'https://github\.com/([a-zA-Z0-9-]{1,39})/?', heat.get('author_url', ''))
        if github:
            login = github.group(1)
            profile = fetch('https://api.github.com/users/' + login, github_headers())
            if isinstance(profile, dict):
                count = profile.get('followers')
                if str(profile.get('login')).lower() == login.lower() and type(count) is int and count >= 0:
                    heat['followers'] = count

        # If the article URL itself is an HN or Reddit discussion, treat it as the discussion thread.
        if not heat.get('discussion_url'):
            item_url = item.get('url', '')
            if (re.fullmatch(r'https://news\.ycombinator\.com/item\?id=\d+', item_url) or
                    re.match(r'^https://(?:www\.|old\.)?reddit\.com/r/[^/]+/comments/[a-zA-Z0-9]+', item_url)):
                heat['discussion_url'] = item_url

        # 2. Direct HN item verification when discussion_url already points to HN.
        hn_item = re.fullmatch(r'https://news\.ycombinator\.com/item\?id=(\d+)', heat.get('discussion_url', ''))
        if hn_item:
            query = urllib.parse.urlencode(dict(tags='story_' + hn_item.group(1), hitsPerPage=1))
            data = fetch('https://hn.algolia.com/api/v1/search?' + query)
            hits = data.get('hits') if isinstance(data, dict) else []
            if hits and isinstance(hits[0], dict):
                pts = hits[0].get('points')
                cnt = hits[0].get('num_comments')
                if type(pts) is int and pts >= 0:
                    heat['score'] = pts
                if type(cnt) is int and cnt >= 0:
                    heat['comments'] = cnt
                heat['platform'] = 'HN'

        # 3. Direct Reddit thread verification when discussion_url points to Reddit.
        reddit = re.match(r'^(https://(?:www\.|old\.)?reddit\.com/r/[^/]+/comments/[a-zA-Z0-9]+)', heat.get('discussion_url', ''))
        if reddit:
            data = fetch(reddit.group(1) + '.json', {'User-Agent': 'AgentDaily/1.0 (tech-digest)'})
            try:
                post = data[0]['data']['children'][0]['data']
                pts, cnt = post.get('score'), post.get('num_comments')
                if type(pts) is int and pts >= 0:
                    heat['score'] = pts
                if type(cnt) is int and cnt >= 0:
                    heat['comments'] = cnt
                heat['platform'] = 'Reddit'
            except (TypeError, KeyError, IndexError):
                pass

        # 4. Discover HN discussion matching the article URL (including root domains).
        url = (item.get('url') or '').rstrip('/')
        if re.fullmatch(r'https://[a-zA-Z0-9.-]+(?:/[^\s?#]{0,330})?', url):
            norm = _norm_url(url)
            query = urllib.parse.urlencode(dict(
                tags='story',
                restrictSearchableAttributes='url',
                query=norm,
                hitsPerPage=20,
            ))
            results = fetch('https://hn.algolia.com/api/v1/search?' + query)
            for hit in (results.get('hits') if isinstance(results, dict) else []) or []:
                if not isinstance(hit, dict) or _norm_url(str(hit.get('url') or '')) != norm:
                    continue
                cnt = hit.get('num_comments')
                pts = hit.get('points')
                ident = str(hit.get('objectID', ''))
                if not ident.isdigit():
                    continue
                valid_cnt = cnt if type(cnt) is int and cnt >= 0 else -1
                valid_pts = pts if type(pts) is int and pts >= 0 else -1
                if valid_cnt < 0 and valid_pts < 0:
                    continue
                if _engagement(valid_pts, valid_cnt) > _engagement(heat['score'], heat['comments']) or (
                        heat['comments'] < 0 and heat['score'] < 0):
                    heat.update(
                        platform='HN',
                        score=valid_pts,
                        comments=valid_cnt,
                        discussion_url='https://news.ycombinator.com/item?id=' + ident,
                    )

        if heat.get('discussion_url') and not heat.get('platform'):
            heat['platform'] = _infer_platform(heat['discussion_url'])

    def enrich(item):
        if item.get('section') in ('编排', '调度', '底座'):
            enrich_news(item)
        elif item.get('section') in ('成熟底座', '飙升热项', '新锐工具'):
            enrich_project(item)

    with cf.ThreadPoolExecutor(4) as pool:
        list(pool.map(enrich, items))


def research(now, history, state=None, retry_exclude=()):
    cfg = json.loads((ROOT / 'sources.json').read_text())
    pool = source_pool.plan(cfg, now.date(), state or ROOT / 'state')
    rows, failures, growth = collect(cfg, now, history)
    new_projects = {k: growth.pop(k, []) for k in cfg.get('github_search', {})}
    rookies = [k for k in new_projects if k.startswith(('新锐', '新秀'))]
    new_projects['新锐'] = rookie_pool([h for k in rookies for h in new_projects.pop(k)], now)
    # Rotate the search order; keep the complete watchlist available to the editor.
    for group, entries in cfg['web'].items():
        if entries:
            offset = now.date().toordinal() % len(entries)
            cfg['web'][group] = entries[offset:] + entries[:offset]
    data = dict(
        rookie_start=(now - timedelta(days=ROOKIE_DAYS)).isoformat(),
        reserve_start=(now.date() - timedelta(days=29)).isoformat(),
        retry_exclude=retry_exclude,
        new_projects=new_projects,
        review_sources=pool['review'],
        repeatedly_unavailable=pool['failing'],
        start=news_start(now).isoformat(),
        end=now.isoformat(),
        github_period_star_gain_repo_description=growth,
        sources=cfg['web'],
        repositories=cfg['releases'],
        candidates=rows,
        unavailable_feeds=list(failures),
        recent_sent=history,
    )
    prompt = (ROOT / 'editor.md').read_text() + '\n' + json.dumps(data, ensure_ascii=False)
    exe = shutil.which('codex') or str(Path.home() / '.local/bin/codex')
    with tempfile.TemporaryDirectory() as work:
        out = Path(work) / 'result.json'
        cmd = [
            exe, 'exec', '--ephemeral', '--skip-git-repo-check', '--no-subagents',
            '--ignore-user-config', '--no-read-memories', '--sandbox', 'read-only',
            '--disable', 'shell_tool', '--disable', 'unified_exec', '--disable', 'apps',
            '--disable', 'plugins', '--web-search', 'live', '--output-schema',
            str(ROOT / 'schema.json'), '-o', str(out), '-',
        ]
        env = {k: v for k, v in os.environ.items() if not k.startswith(('FEISHU_', 'GITHUB_TOKEN'))}
        result = subprocess.run(
            cmd, input=prompt, text=True, cwd=work, env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1020,
        )
        if result.returncode or not out.exists():
            reason = next(
                (x for x in ['read-only file system', '401', '403', '429', 'login', 'network',
                             'timeout', 'quota', 'unknown feature', 'invalid schema']
                 if x in result.stderr.lower()),
                'CLI',
            )
            raise RuntimeError(f'Codex 检索失败 ({reason})，检查 codex login status、网络和版本')
        report = json.loads(out.read_text())
    enrich_popularity(report.get('items', []))
    report['observed_at'] = now.isoformat()
    report['source_pool'] = pool
    report['discoveries'] = source_pool.nominations(report.get('discoveries', []))
    report['feed_errors'] = failures
    report['feed_total'] = len(cfg['feeds']) + len(cfg['releases']) + 2 + len(cfg.get('github_search', {}))
    report['new_projects'] = new_projects
    report['trending'] = growth
    report['candidate_count'] = len(rows)
    return report
