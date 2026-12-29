"""Bound the model input. Only fetch configured public feeds, not article bodies."""
import concurrent.futures as cf
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
MATCH = re.compile(r'agent|harness|token|cache|context|codex|claude code|tool call|inference|MCP|rag\b|evals?|sandbox|orchestrat|智能体|压缩|上下文|推理|缓存|编排|评测', re.I)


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
        if '/' in name:
            if re.search(r'alpha|nightly|canary', title, re.I):
                continue
        elif not MATCH.search(title + read('description')[:240] + read('summary')[:240]):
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
        if MATCH.search(project[1]+' '+summary):
            rows.append([int(growth[1].replace(',','')),project[1],summary[:140]])
    if 'stars '+('today' if period=='daily' else 'this week') not in page and not rows:
        raise ValueError('unrecognized trending layout')
    return sorted(rows,reverse=True)[:8]


def collect(cfg, now):
    feeds = {**cfg['feeds'], **{repo: f'https://github.com/{repo}/releases.atom'
                              for repo in cfg['releases']}}

    feeds.update({period: 'https://github.com/trending?since='+period for period in ('daily','weekly')})

    def get(name):
        try:
            req = urllib.request.Request(feeds[name], headers={'User-Agent': 'AgentDaily/1.0 RSS reader'})
            with urllib.request.urlopen(req, timeout=10) as res:
                raw = res.read(2500000)
                if name in ('daily','weekly'):
                    return name, trending(raw,name)
                return name, parse(raw, name, now)
        except Exception as exc:
            return name, type(exc).__name__

    with cf.ThreadPoolExecutor(6) as pool:
        results = dict(pool.map(get, feeds))
    failures = {k: v for k, v in results.items() if isinstance(v, str)}
    growth = {k:results.pop(k) for k in ('daily','weekly')}
    rows = [r for v in results.values() if isinstance(v, list) for r in v]
    return sorted(rows, reverse=True)[:40], failures, growth


def research(now, history):
    cfg = json.loads((ROOT/'sources.json').read_text())
    rows, failures, growth = collect(cfg, now)
    data = dict(start=(now-timedelta(hours=48)).isoformat(), end=now.isoformat(),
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
    report['feed_errors'] = failures
    report['feed_total'] = len(cfg['feeds']) + len(cfg['releases']) + 2
    report['trending'] = growth
    report['candidate_count'] = len(rows)
    return report
