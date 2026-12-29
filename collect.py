"""Bound the model input. Only fetch configured public feeds, not article bodies."""
import concurrent.futures as cf
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import html
import json
import os
from pathlib import Path
import re
import source_pool
import shutil
import subprocess
import tempfile
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
CODING = re.compile(r'coding.agent|agentic.cod|claude.code|codex|opencode|code.review|codebase|code.search|swe.bench|worktree|编程智能体|代码检索|代码审查|自动编程', re.I)
MATCH = re.compile(r'agent|harness|token|cache|context|codex|claude code|tool call|inference|MCP|\brag\b|\beval(?:s|uation)?\b|retrieval|routing|tool.use|memory|embedding|路由|检索|记忆|工具调用|沙箱|工作流|提示词|sandbox|orchestrat|智能体|压缩|上下文|推理|缓存|编排|评测', re.I)


def parse(raw, name, now):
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
            if not stamp and not read('pubDate') and name=='美团技术团队':
                match = re.match(r'https://tech\.meituan\.com/(\d{4}/\d{2}/\d{2})/',read('link'))
                if match:
                    stamp = match[1].replace('/','-')+'T00:00:00+08:00'
            dt = datetime.fromisoformat(stamp) if stamp else parsedate_to_datetime(read('pubDate'))
            if not dt.tzinfo or not now-timedelta(hours=48) <= dt <= now:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        link = entry.find('{*}link')
        url = link.get('href') or link.text if link is not None else ''
        title = ' '.join(read('title').split())[:135]
        if not url or not url.startswith('https://') or len(url) > 300:
            continue
        if re.fullmatch(r'[\w.-]+/[\w.-]+',name):
            if re.search(r'alpha|nightly|canary', title, re.I):
                continue
        elif not CODING.search(title) and not MATCH.search(title + read('description')[:240] + read('summary')[:240]):
            continue
        rows.append([dt.astimezone(now.tzinfo).isoformat(timespec='minutes'), name, title, url])
    return sorted(rows, reverse=True)[:2 if '/' in name else 4]


def trending(raw, period):
    """Use the period-specific count only. Never substitute total stars."""
    page = raw.decode('utf-8',errors='replace')
    rows = []
    for block in re.findall(r'<article\b[^>]*>(.*?)</article>', page, re.S|re.I):
        project = re.search(r'<h[23]\b.*?href="/([\w.-]+/[\w.-]+)"',block,re.S)
        label = 'today' if period=='daily' else 'this week'
        text = html.unescape(re.sub('<[^>]+>',' ',block))
        growth = re.search(r'([\d,]+)\s+stars?\s+'+label,text,re.I)
        if not project or not growth:
            continue
        desc = re.search(r'<p\b[^>]*>(.*?)</p>',block,re.S)
        summary = ' '.join(html.unescape(re.sub('<[^>]+>', ' ', desc[1])).split()) if desc else ''
        if CODING.search(project[1]+' '+summary) or MATCH.search(project[1]+' '+summary):
            anchor = re.search(r'href="/[^"]+/stargazers"[^>]*>(.*?)</a>',block,re.S)
            count = re.sub(r'<[^>]+>', '', anchor[1]).strip().replace(',','') if anchor else ''
            rows.append([int(growth[1].replace(',','')),project[1],summary[:140],int(count) if count.isdigit() else 0])
    if 'stars '+('today' if period=='daily' else 'this week') not in page and not rows:
        raise ValueError('unrecognized trending layout')
    def trend_rank(row):
        gain, name, desc, total = row
        rate = gain/(total-gain) if total>gain else 0
        return bool(CODING.search(name+' '+desc)), rate, gain
    return sorted(rows,key=trend_rank,reverse=True)[:8]


MECHANISM = re.compile(r'harness|tool[- ]?(?:use|call)|orchestrat|sandbox|context|memory|token|rout(?:ing|er)|cache|retriev|eval|benchmark|observabil|runtime|workflow|上下文|压缩|评测|路由|记忆|编排|沙箱',re.I)


def show_hn(now):
    url = 'https://hn.algolia.com/api/v1/search_by_date?tags=show_hn&hitsPerPage=50'
    with urllib.request.urlopen(url, timeout=10) as res:
        hits = json.load(res)['hits']
    rows = []
    for hit in hits:
        title = ' '.join((hit.get('title') or '').split())[:135]
        dt = datetime.fromisoformat(hit['created_at'])
        if now-timedelta(hours=48) <= dt <= now and MATCH.search(title):
            url = 'https://news.ycombinator.com/item?id='+str(int(hit['objectID']))
            rows.append([dt.astimezone(now.tzinfo).isoformat(timespec='minutes'),'Show HN',title,url])
    return sorted(rows, reverse=True)[:4]


def projects(raw):
    rows = []
    for repo in json.loads(raw)['items']:
        name = repo['full_name']
        desc = ' '.join((repo.get('description') or '').split())
        if not CODING.search(desc) and not MECHANISM.search(' '.join([name,desc,*repo.get('topics',[])])):
            continue
        rows.append(dict(repo=name, total_stars=repo['stargazers_count'],
                         created=repo['created_at'], summary=desc[:140]))
    return rows


def diverse(rows, limit):
    # Take one article per source before a second article from the same feed.
    counts, ranked, urls = {}, [], set()
    for row in sorted(rows,reverse=True):
        name, url = row[1], row[-1]
        if url in urls:
            continue
        urls.add(url)
        ranked.append((counts.get(name,0),row))
        counts[name] = counts.get(name,0)+1
    return [row for _, row in sorted(ranked,key=lambda pair:pair[0])[:limit]]


def collect(cfg, now):
    feeds = {**cfg['feeds'], **{repo: f'https://github.com/{repo}/releases.atom'
                              for repo in cfg['releases']}}

    feeds.update({period: 'https://github.com/trending?since='+period for period in ('daily','weekly')})

    searches = cfg.get('github_search',{})
    for name, term in searches.items():
        query = f'{term} archived:false fork:false'
        if name=='高星仓库':
            query += f' pushed:>={(now-timedelta(days=14)).date()}'
        else:
            query += f' created:>={(now-timedelta(days=14)).date()} pushed:>={(now-timedelta(hours=48)).date()}'
        params = dict(q=query,sort='updated' if name=='小型项目' else 'stars',per_page=60)
        feeds[name] = 'https://api.github.com/search/repositories?'+urllib.parse.urlencode(params)

    def get(name):
        try:
            req = urllib.request.Request(feeds[name], headers={'User-Agent': 'AgentDaily/1.0 RSS reader'})
            with urllib.request.urlopen(req, timeout=10) as res:
                raw = res.read(2500000)
                if name in ('daily','weekly'):
                    return name, trending(raw,name)
                if name in searches:
                    return name, projects(raw)
                return name, parse(raw, name, now)
        except Exception as exc:
            if name=='Show HN':
                try:
                    return name, show_hn(now)
                except Exception:
                    pass
            return name, type(exc).__name__

    with cf.ThreadPoolExecutor(6) as pool:
        results = dict(pool.map(get, feeds))
    failures = {k: v for k, v in results.items() if isinstance(v, str)}
    growth = {k:results.pop(k) for k in ('daily','weekly')}
    known = {repo.lower() for repo in cfg['releases']}
    known.update(row[1].lower() for hits in growth.values() if isinstance(hits,list) for row in hits)
    for name in searches:
        hits = results.pop(name)
        choices = []
        if isinstance(hits,list):
            for hit in hits:
                key = hit['repo'].lower()
                if key not in known or name=='高星仓库':
                    known.add(key)
                    choices.append(hit)
                    if len(choices)==4:
                        break
        growth[name] = choices
    rows = [r for v in results.values() if isinstance(v, list) for r in v]
    # Reserve the candidate budget for articles; version feeds are discovery hints.
    articles = [row for row in rows if row[1] in cfg['feeds']]
    releases = [row for row in rows if row[1] not in cfg['feeds']]
    candidates = diverse(articles,35) + diverse(releases,5)
    return candidates, failures, growth


def research(now, history, state=None, retry_exclude=()):
    cfg = json.loads((ROOT/'sources.json').read_text())
    pool = source_pool.plan(cfg, now.date(), state or ROOT/'state')
    rows, failures, growth = collect(cfg, now)
    new_projects = {k:growth.pop(k,[]) for k in cfg.get('github_search',{})}
    # Rotate the search order; keep the complete watchlist available to the editor.
    for group, entries in cfg['web'].items():
        if entries:
            offset = now.date().toordinal() % len(entries)
            cfg['web'][group] = entries[offset:]+entries[:offset]
    data = dict(reserve_start=(now.date()-timedelta(days=29)).isoformat(), retry_exclude=retry_exclude,
                new_projects=new_projects, review_sources=pool['review'], repeatedly_unavailable=pool['failing'],
                start=(now-timedelta(hours=48)).isoformat(), end=now.isoformat(),
                github_period_star_gain_repo_description=growth, sources=cfg['web'], repositories=cfg['releases'], candidates=rows,
                unavailable_feeds=list(failures), recent_sent=history)
    prompt = (ROOT/'editor.md').read_text() + '\n' + json.dumps(data, ensure_ascii=False)
    exe = shutil.which('codex') or str(Path.home()/'.local/bin/codex')
    with tempfile.TemporaryDirectory() as work:
        out = Path(work)/'result.json'
        cmd = [exe, 'exec', '--ephemeral', '--skip-git-repo-check', '--no-subagents',
               '--ignore-user-config', '--no-read-memories', '--sandbox', 'read-only',
               '--disable', 'shell_tool', '--disable', 'unified_exec', '--disable', 'apps',
               '--disable', 'plugins', '--web-search', 'live', '--output-schema',
               str(ROOT/'schema.json'), '-o', str(out), '-']
        env = {k:v for k,v in os.environ.items() if not k.startswith('FEISHU_')}
        result = subprocess.run(cmd, input=prompt, text=True, cwd=work, env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1020)
        if result.returncode or not out.exists():
            reason = next((x for x in ['read-only file system','401','403','429','login','network','timeout','quota',
                                       'unknown feature','invalid schema'] if x in result.stderr.lower()), 'CLI')
            raise RuntimeError(f'Codex 检索失败 ({reason})，检查 codex login status、网络和版本')
        report = json.loads(out.read_text())
    report['source_pool'] = pool
    report['discoveries'] = source_pool.nominations(report.get('discoveries',[]))
    report['feed_errors'] = failures
    report['feed_total'] = len(cfg['feeds']) + len(cfg['releases']) + 2 + len(cfg.get('github_search',{}))
    report['new_projects'] = new_projects
    report['trending'] = growth
    report['candidate_count'] = len(rows)
    return report
