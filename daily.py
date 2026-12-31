#!/usr/bin/env python3
import argparse
from collections import Counter
from itertools import combinations
import base64
from datetime import date, datetime, timedelta
import fcntl
import hmac
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo
from collect import NEWS_DAYS, ROOKIE_DAYS, ROOT, _infer_platform, is_noise_repo, is_self_hosted_inference, research
import source_pool

TZ = ZoneInfo("Asia/Shanghai")
STATE = ROOT / 'state'
HOOK = r'https://open\.feishu\.cn/open-apis/bot/v2/hook/[a-zA-Z0-9_-]{16,100}'

DEDUP_DAYS = 7
WEEKLY_STARS_MAX = 5
WEEKLY_STAR_TAGS = {'ADE工作台', '多Agent编排', '路由与网关', '上下文与记忆', '工具与沙箱', '评测与可观测'}
SOL_EXECBENCH_MAX = 5
SOL_METHOD_STATUSES = {'已公开方案', '部分披露', '未公开细节'}
SOL_LEADERBOARD_URL = 'https://research.nvidia.com/benchmarks/sol-execbench/leaderboard'
PROJECTS_MIN, PROJECTS_MAX = 3, 4
RSI_NEWS_MIN, RSI_NEWS_MAX = 4, 4
NEWS_MIN, NEWS_MAX = RSI_NEWS_MIN, RSI_NEWS_MAX
EXTRA_SCORE_FLOOR = 80
AXIS_SEED_FLOOR = 76
CODING_PROJ_MAX = 2
CODING_NEWS_MAX = 2
CODING_TOTAL_MAX = 3
UX_WORKFLOW_DOMAIN = '人机协同与工作流体验'
TRUSTED_AUTHOR_TIERS = {'官方一手', '知名作者'}
CORE_AXES = ('省Token', '降耗时', '提质量', '优体验')
SYNERGY_BONUS = {1: 0.0, 2: 2.0, 3: 3.5, 4: 4.5}
S_TIER_BACKFILL_FLOOR = 85
S_TIER_BACKFILL_DAYS = 14
S_TIER_EVIDENCE = {'独立实测', '官方实测'}
EMPIRICAL_EVIDENCE = {'独立实测', '官方实测', '作者自测'}
NEWS_EVIDENCE_BONUS = {
    '独立实测': 6.0,
    '官方实测': 4.0,
    '作者自测': 2.0,
    '功能发布': 0.0,
    '社区实践': -2.0,
}
PROJECT_EVIDENCE_BONUS = {
    '独立实测': 4.0,
    '官方实测': 3.0,
    '作者自测': 1.0,
    '功能发布': 0.0,
    '社区实践': -2.0,
}
HOT = {'成熟底座', '飙升热项', '新锐工具'}
RISING = {'飙升热项', '新锐工具'}
RSI_SECTIONS = ('RSI机制', 'RSI评测', '打榜实战')
INFRA = set(RSI_SECTIONS)
PLATFORMS = {'HN', 'Reddit', 'X', 'GitHub', 'HF', '论坛'}
CREDIBILITY = {
    '独立实测': '★★★ 独立实测',
    '官方实测': '★★☆ 官方实测',
    '作者自测': '★★☆ 作者自测',
    '功能发布': '★☆☆ 功能发布',
    '社区实践': '★☆☆ 社区实践',
}


def config():
    data = {}
    path = ROOT / '.env'
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise RuntimeError("请执行 chmod 600 .env")
        for line in path.read_text().splitlines():
            k, _, v = line.partition('=')
            if k in ('FEISHU_WEBHOOK', 'FEISHU_SECRET'):
                data[k] = v.strip()
    data.update({k: v for k, v in os.environ.items() if k in ('FEISHU_WEBHOOK', 'FEISHU_SECRET')})
    if not re.fullmatch(HOOK, data.get('FEISHU_WEBHOOK', '')):
        raise RuntimeError("请检查 .env 中的 FEISHU_WEBHOOK")
    return data


def clean(text, limit):
    if not isinstance(text, str) or re.search(r'https?://|<at|@all|open\.feishu|[\u202a-\u202e]', text, re.I):
        return ''
    return ' '.join(text.split())[:limit]


def link(value):
    if not isinstance(value, str) or not re.fullmatch(r'https://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(?:/[^\s<>]{0,330})?', value):
        return ''
    u = urllib.parse.urlsplit(value)
    if u.hostname in ('open.feishu.cn', 'localhost') or '/bot/v2/hook/' in value:
        return ''
    query = [(k, v) for k, v in urllib.parse.parse_qsl(u.query) if not k.lower().startswith(('utm_', 'fbclid', 'gclid'))]
    return urllib.parse.urlunsplit(('https', u.hostname, u.path.rstrip('/') or '/', urllib.parse.urlencode(query), ''))


def eligible_topic(item):
    # Release notes and tickets can help discovery, but cannot stand in for a design.
    url = urllib.parse.urlsplit(item['url'])
    if url.hostname in ('github.com', 'www.github.com') and re.match(
            r'^/[^/]+/[^/]+/(issues|pull|releases|commit|compare)(/|$)', url.path, re.I):
        return False
    combined = ' '.join(item.get(k, '') for k in ('source', 'title', 'summary', 'change', 'impact'))
    if is_self_hosted_inference(combined):
        return False
    if re.search(r'修复了|修复.{0,28}(问题|异常|错误|崩溃|丢失|故障|漏洞|缺陷)|故障报告|异常排查|兼容性补丁|版本更新|\b(?:bugfix|hotfix|fixes|patch notes|release notes)\b',
                 item['title'], re.I):
        return False
    return not re.search(r'本次修复|修复了|修正了|解决了.{0,18}(崩溃|报错|异常)|\b(?:fixed a bug|hotfix)\b',
                         item['change'], re.I)


def popularity(raw):
    """Count only signals accompanied by a public evidence link."""
    if not isinstance(raw, dict):
        raw = {}
    discussion_url = link(raw.get('discussion_url'))
    author_url = link(raw.get('author_url'))

    def count(key, url):
        value = raw.get(key)
        return value if url and type(value) is int and value >= 0 else -1

    comments = count('comments', discussion_url)
    score = count('score', discussion_url)
    raw_platform = raw.get('platform', '')
    platform = raw_platform if discussion_url and raw_platform in PLATFORMS else (
        _infer_platform(discussion_url) if discussion_url else ''
    )
    followers = count('followers', author_url)
    official = bool(author_url) and raw.get('official') is True
    return dict(
        platform=platform,
        score=score,
        comments=comments,
        discussion_url=discussion_url,
        official=official,
        followers=followers,
        author_url=author_url,
    )


def engagement_value(heat):
    comments = heat.get('comments', -1)
    score = heat.get('score', -1)
    if comments >= 0 and score >= 0:
        return round(comments + 0.25 * score, 4)
    if comments >= 0:
        return float(comments)
    if score >= 0:
        return round(0.25 * score, 4)
    return -1


def percentile_ranks(values):
    """Normalize average ranks from 0 to 1. Unknown counts are excluded upstream."""
    ranks = {}
    below = 0
    for value, tied in sorted(Counter(values).items()):
        if value == 0:
            ranks[value] = 0.0
        elif len(values) == 1:
            ranks[value] = 0.5
        else:
            ranks[value] = (below + (tied - 1) / 2) / (len(values) - 1)
        below += tied
    return ranks


def item_axes(item):
    raw = item.get('axes')
    if isinstance(raw, list):
        seen = []
        for a in raw:
            if a in CORE_AXES and a not in seen:
                seen.append(a)
        if seen:
            return seen
    axis = item.get('axis', '')
    return [axis] if axis in CORE_AXES else []


def synergy_points(item):
    n = len(item_axes(item))
    return SYNERGY_BONUS.get(n, 4.5 if n > 4 else 0.0)


def workflow_paradigm_bonus(item, *, is_project=False):
    """Give fair scoring headroom to benchmark-free ADE / workflow UX paradigms with strong ecosystem or founder backing."""
    if item.get('evidence') in EMPIRICAL_EVIDENCE:
        return 0.0
    if item.get('technical_score', 0) < 78:
        return 0.0
    is_ux = item.get('domain') == UX_WORKFLOW_DOMAIN or '优体验' in item_axes(item)
    if not is_ux:
        return 0.0
    if is_project and (item.get('stars', 0) >= 10000 or item.get('source_tier') in TRUSTED_AUTHOR_TIERS):
        return 2.0
    if not is_project and item.get('source_tier') in TRUSTED_AUTHOR_TIERS:
        return 2.0
    return 0.0


def score_news(news):
    """Score news with technical depth + evidence credibility + multi-axis synergy dominating, plus log-saturated heat."""
    engagements = [engagement_value(i['popularity']) for i in news]
    valid_eng = sorted(v for v in engagements if v >= 0)
    followers_vals = [i['popularity']['followers'] for i in news]
    valid_followers = sorted(v for v in followers_vals if v >= 0)

    pool = {
        'size': len(news),
        'engagement': valid_eng,
        'comments': sorted(i['popularity']['comments'] for i in news if i['popularity']['comments'] >= 0),
        'scores': sorted(i['popularity']['score'] for i in news if i['popularity']['score'] >= 0),
        'followers': valid_followers,
    }
    for item, eng in zip(news, engagements):
        heat = item['popularity']
        heat['discussion_points'] = 0.0 if eng <= 0 else min(7.0, round(2.5 * math.log10(1 + eng), 4))
        followers = heat['followers']
        heat['author_points'] = 0.0 if followers <= 0 else min(2.5, round(0.55 * math.log10(1 + followers), 4))
        heat['official_points'] = 2.5 if heat['official'] else 0.0
        heat['evidence_points'] = NEWS_EVIDENCE_BONUS.get(item.get('evidence', ''), 0.0)
        heat['synergy_points'] = synergy_points(item)
        heat['paradigm_points'] = workflow_paradigm_bonus(item, is_project=False)
        item['importance'] = round(
            min(
                100.0,
                max(
                    0.0,
                    0.80 * item['technical_score']
                    + heat['evidence_points']
                    + heat['synergy_points']
                    + heat['paradigm_points']
                    + heat['discussion_points']
                    + heat['author_points']
                    + heat['official_points'],
                ),
            ),
            4,
        )
    return pool


def score_projects(projects):
    for item in projects:
        bonus = PROJECT_EVIDENCE_BONUS.get(item.get('evidence', ''), 0.0)
        paradigm = workflow_paradigm_bonus(item, is_project=True)
        item['importance'] = round(min(100.0, max(0.0, item['technical_score'] + bonus + synergy_points(item) + paradigm)), 4)


def rank(item):
    official = item.get('popularity', {}).get('official', False)
    return (-item['importance'], -date.fromisoformat(item['date']).toordinal(), -official, item['event'])


def keys(item):
    result = {item[k].casefold() for k in ('event', 'url', 'title')}
    for url in (item['url'], item.get('reference', '')):
        ident = source_pool.identify(url)
        if ident and ident.startswith('repo:'):
            result.add(ident)
    return result


def use_snapshot(i, report, day):
    # A changing repository counter is not a valid base for a different snapshot.
    if i['section'] != '飙升热项' or i['period'] not in ('daily', 'weekly'):
        return
    rows = report.get('trending', {}).get(i['period'])
    if not isinstance(rows, list):
        return
    for row in rows:
        if len(row) == 4 and i['url'].casefold() == 'https://github.com/' + row[1].casefold() and row[3] > 0:
            i.update(
                stars=row[3],
                gain=row[0],
                date=day.isoformat(),
                backfill=False,
                reference='https://github.com/trending?since=' + i['period'],
            )
            return


def rookie_valid(i, report, day):
    """Verify open-source newcomers within ROOKIE_DAYS with real traction and license proof."""
    try:
        observed = datetime.fromisoformat(report['observed_at'])
        opened = datetime.fromisoformat(i['opened_at'])
        created = date.fromisoformat(i['created'])
    except (KeyError, ValueError, TypeError):
        return False
    if not observed.tzinfo or not opened.tzinfo or observed.astimezone(TZ).date() != day:
        return False
    start = observed - timedelta(days=ROOKIE_DAYS)
    if not start <= opened <= observed or created > opened.astimezone(TZ).date():
        return False
    if not i['reference'] or i['reference'] == i['url']:
        return False
    for hit in report.get('new_projects', {}).get('新锐', []):
        if i['url'].casefold() == 'https://github.com/' + hit['repo'].casefold():
            timestamp = datetime.fromisoformat(hit['created'])
            if not timestamp.tzinfo or not start <= timestamp <= opened:
                return False
            i['created'] = timestamp.astimezone(TZ).date().isoformat()
            i['stars'] = hit['total_stars']
            if i['gain'] <= 0:
                i['gain'] = hit['total_stars']
            break
    else:
        if created > start.astimezone(TZ).date() and i['gain'] <= 0:
            i['gain'] = i['stars']
    if i['stars'] < 20:
        return False
    i.update(date=day.isoformat(), backfill=False)
    return 0 <= i['gain'] <= i['stars']


def growth_rate(i):
    return 100 * i['gain'] / (i['stars'] - i['gain'])


def project_valid(i, day, report):
    if i['level'] != '项目' or i['kind'] != '工具' or i['stars'] < 1:
        return False
    if not re.fullmatch(r'https://github\.com/[\w-]+/[\w.-]+', i['url'], re.ASCII):
        return False
    ident = source_pool.identify(i['url']) or ''
    if not ident.startswith('repo:'):
        return False
    repo_slug = i['url'].removeprefix('https://github.com/')
    if is_noise_repo(repo_slug, i['title'] + ' ' + i['summary'] + ' ' + i.get('impact', ''), stars=i['stars']):
        return False
    if i['section'] == '飙升热项':
        if i['period'] not in ('daily', 'weekly') or not i['reference'] or i['reference'] == i['url']:
            return False
        if not 0 < i['gain'] < i['stars']:
            return False
        return growth_rate(i) >= (1 if i['period'] == 'daily' else 5) or i['gain'] >= 300
    if i['section'] == '成熟底座':
        return i['stars'] >= 1000 and bool(i['reference']) and i['reference'] != i['url']
    return rookie_valid(i, report, day)


def news_priority(item):
    score, published, official, event = rank(item)
    if item['backfill']:
        return (1, score, published, official, event)
    return (0, score, published, official, event)


def candidates(report, day, history):
    if not report.get('coverage'):
        raise RuntimeError("未完成实时检索，停止生成")
    spec = json.loads((ROOT / 'schema.json').read_text())['properties']['items']['items']['properties']
    seen = {v.casefold() for row in history for v in row}
    projects, news = [], []
    for item in report['items']:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k, s in spec.items() if s["type"] == "string"):
            continue
        if any('enum' in s and item[k] not in s['enum'] for k, s in spec.items()):
            continue
        if any(type(item.get(k)) is not int or item[k] < 0 for k in ('stars', 'gain')):
            continue
        try:
            age = (day - date.fromisoformat(item['date'])).days
        except ValueError:
            continue
        technical = item.get('technical_score', item.get('importance'))
        if type(technical) is not int or not 1 <= technical <= 100 or type(item.get('backfill')) is not bool:
            continue
        if not 0 <= age < 30 or not re.fullmatch('[a-zA-Z0-9._-]{3,120}', item['event']):
            continue
        max_sum = 115 if item.get('kind') == '论文' else 85
        i = {k: clean(item[k], n) for k, n in [
            ('source', 145), ('title', 70), ('impact', 110), ('test', 100), ('change', 120), ('summary', max_sum + 1),
        ]}
        i['url'] = link(item['url'])
        if not all(i.values()) or len(i['summary']) > max_sum or not eligible_topic(i):
            continue
        i.update({k: item[k] for k in (
            'date', 'axis', 'kind', 'evidence', 'event', 'level', 'section', 'domain',
            'source_tier', 'stars', 'gain', 'period', 'created', 'opened_at',
        )})
        i['axes'] = item_axes(item)
        if len(i['axes']) >= 2:
            i['axis'] = '综合'
        elif len(i['axes']) == 1 and i['axis'] == '综合':
            i['axis'] = i['axes'][0]
        i['technical_score'] = technical
        i['importance'] = technical
        i['reference'] = link(item['reference'])
        if seen & keys(i):
            continue
        if i['section'] in HOT:
            i['backfill'] = item['backfill'] or age > 2
            use_snapshot(i, report, day)
            if project_valid(i, day, report):
                i['source'] = i['url'].removeprefix('https://github.com/')
                projects.append(i)
        elif i['section'] in INFRA and i['level'] in ('架构', '思路'):
            i['popularity'] = popularity(item.get('popularity'))
            i['backfill'] = age >= NEWS_DAYS
            if i['kind'] == '论文' and i['evidence'] not in EMPIRICAL_EVIDENCE:
                continue
            news.append(i)

    # Count each post once, before applying source limits and the four slots.
    unique, used = [], set()
    for item in sorted(news, key=lambda i: news_priority(i)[:-1]):
        identity = {item[k].casefold() for k in ('event', 'title', 'url')}
        if not used.intersection(identity):
            unique.append(item)
            used.update(identity)
    return projects, unique


def _prune_projects(projects, limit=12):
    if len(projects) <= limit:
        return list(projects)
    picked, seen = [], set()

    def add(item):
        key = item['event'].casefold()
        if key not in seen and len(picked) < limit:
            seen.add(key)
            picked.append(item)

    for section in ('成熟底座', '飙升热项', '新锐工具'):
        for item in projects:
            if item['section'] == section:
                add(item)
                break
    for axis in CORE_AXES:
        for item in projects:
            if axis in item_axes(item):
                add(item)
                break
    for item in projects:
        if item.get('domain') == UX_WORKFLOW_DOMAIN:
            add(item)
            break
    for item in projects:
        add(item)
    return picked


def _pick_group(pool, used_keys, covered_axes, day, min_count, max_count, coding_budget, *, allow_s_tier_backfill=True):
    fresh = [i for i in pool if not i['backfill']]
    old = [i for i in pool if i['backfill']]
    picked = []
    sources = Counter()
    used = set(used_keys)
    coding_used = 0

    def can_add(item, enforce_coding=True):
        name = item['source'].casefold()
        if sources[name] >= 2 or used & keys(item):
            return False
        if enforce_coding and item.get('domain') == 'Coding Agent' and coding_used >= coding_budget:
            return False
        return True

    def add(item):
        nonlocal coding_used
        picked.append(item)
        sources[item['source'].casefold()] += 1
        used.update(keys(item))
        if item.get('domain') == 'Coding Agent':
            coding_used += 1

    # 1. Seed fresh items to hit each core axis (省Token / 降耗时 / 提质量 / 优体验), enforcing AXIS_SEED_FLOOR.
    for axis in CORE_AXES:
        if len(picked) >= max_count:
            break
        if any(axis in item_axes(i) for i in picked):
            continue
        eligible = [i for i in fresh if axis in item_axes(i) and i['technical_score'] >= AXIS_SEED_FLOOR and can_add(i)]
        if eligible:
            covered_sec = {i['section'] for i in picked}
            best_seed = min(
                eligible,
                key=lambda i: (
                    0 if len(item_axes(i)) >= 2 else 1,
                    0 if i['section'] not in covered_sec else 1,
                    0 if sources[i['source'].casefold()] == 0 else 1,
                    news_priority(i),
                ),
            )
            add(best_seed)

    # 2. Seed uncovered RSI facets (RSI机制 / RSI评测 / 打榜实战) among qualified fresh items.
    for section in RSI_SECTIONS:
        if len(picked) >= max_count:
            break
        if any(i['section'] == section for i in picked):
            continue
        floor = EXTRA_SCORE_FLOOR if len(picked) >= min_count else AXIS_SEED_FLOOR
        eligible = [
            i for i in fresh
            if i['section'] == section and i['technical_score'] >= floor
            and (len(picked) < min_count or i.get('evidence') != '社区实践')
            and can_add(i)
        ]
        if eligible:
            covered_kinds = {i.get('kind') for i in picked}
            best_sec = min(
                eligible,
                key=lambda i: (
                    0 if i.get('kind') not in covered_kinds else 1,
                    0 if len(item_axes(i)) >= 2 else 1,
                    0 if sources[i['source'].casefold()] == 0 else 1,
                    news_priority(i),
                ),
            )
            add(best_sec)

    # 3. Fill remaining fresh slots up to max_count: unique sources first, then up to 2 per source.
    for enforce, max_src in ((True, 1), (True, 2), (False, 2)):
        for item in fresh:
            if len(picked) >= max_count:
                break
            if not enforce and len(picked) >= min_count:
                break
            if sources[item['source'].casefold()] >= max_src or not can_add(item, enforce_coding=enforce):
                continue
            if len(picked) >= min_count and (
                item['technical_score'] < EXTRA_SCORE_FLOOR or item.get('evidence') == '社区实践'
            ):
                continue
            add(item)

    recent_old = [i for i in old if (day - date.fromisoformat(i['date'])).days < S_TIER_BACKFILL_DAYS]
    older_old = [i for i in old if (day - date.fromisoformat(i['date'])).days >= S_TIER_BACKFILL_DAYS]

    if allow_s_tier_backfill:
        missing_axes = [
            a for a in CORE_AXES
            if a not in covered_axes and not any(a in item_axes(i) for i in picked)
        ]
        for axis in missing_axes:
            if len(picked) >= max_count:
                break
            for item in recent_old + older_old:
                if (axis in item_axes(item) and item['technical_score'] >= EXTRA_SCORE_FLOOR
                        and item.get('evidence') in EMPIRICAL_EVIDENCE and can_add(item)):
                    add(item)
                    break

        recent_s_tier = [
            i for i in recent_old
            if i['technical_score'] >= S_TIER_BACKFILL_FLOOR and i.get('evidence') in S_TIER_EVIDENCE
        ]
        s_tier_added = 0
        for axis in CORE_AXES:
            if len(picked) >= max_count or s_tier_added >= 2:
                break
            if any(axis in item_axes(i) for i in picked):
                continue
            for item in recent_s_tier:
                if axis in item_axes(item) and can_add(item):
                    add(item)
                    s_tier_added += 1
                    break
        if len(picked) < max_count and s_tier_added < 2 and not any(i.get('evidence') == '独立实测' for i in picked):
            for item in recent_s_tier:
                if item.get('evidence') == '独立实测' and can_add(item):
                    add(item)
                    s_tier_added += 1
                    break

    # Guarantee minimum min_count using backfill (preferring recent high-score items first).
    for enforce, max_src in ((True, 1), (True, 2), (False, 2)):
        for item in recent_old + older_old:
            if len(picked) >= min_count:
                break
            if sources[item['source'].casefold()] >= max_src or not can_add(item, enforce_coding=enforce):
                continue
            add(item)

    return picked, used, coding_used


def _pick_articles(news, used_keys, covered_axes, day, coding_budget=CODING_NEWS_MAX):
    """Select 4 balanced Harness-RSI / SOL-ExecBench articles (mixing papers & engineering write-ups)."""
    picked, _, _ = _pick_group(
        news, used_keys, covered_axes, day, RSI_NEWS_MIN, RSI_NEWS_MAX, coding_budget,
        allow_s_tier_backfill=True,
    )
    return picked


def select_sol_execbench(report):
    """Validate and lock top-5 SOL-ExecBench leaderboard teams and scores against live official snapshot."""
    raw_list = report.get('sol_execbench')
    if not isinstance(raw_list, list):
        return []
    snap = report.get('sol_execbench_snapshot') or {}
    snap_top = {}
    for entry in (snap.get('top_teams') or [])[:SOL_EXECBENCH_MAX]:
        if isinstance(entry, dict) and entry.get('team') and type(entry.get('rank')) is int:
            snap_top[entry['team'].casefold()] = entry
    picked, seen = [], set()
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        team = clean(item.get('team', ''), 80)
        if not team:
            continue
        norm = team.casefold()
        if norm in seen:
            continue
        status = item.get('method_status', '')
        summary = clean(item.get('method_summary', ''), 76)
        analysis = clean(item.get('method_analysis', ''), 142)
        if status not in SOL_METHOD_STATUSES or not summary or len(summary) > 75 or not analysis or len(analysis) > 140:
            continue
        method_url = link(item.get('method_url', ''))
        if snap_top:
            ref = snap_top.get(norm)
            if not ref:
                continue
            rk = ref['rank']
            team = clean(ref['team'], 80) or team
            sol_score = round(float(ref['sol_score']), 4)
            solved = int(ref['solved'])
            total = int(ref['total'])
            track_summary = clean(ref.get('track_summary', ''), 140)
            latest_date = clean(ref.get('latest_date', ''), 16)
        else:
            rk = item.get('rank')
            sol_score = item.get('sol_score')
            solved = item.get('solved')
            total = item.get('total')
            track_summary = clean(item.get('track_summary', ''), 140)
            latest_date = clean(item.get('latest_date', ''), 16)
            if (type(rk) is not int or not 1 <= rk <= SOL_EXECBENCH_MAX
                    or not isinstance(sol_score, (int, float)) or not 0 <= sol_score <= 1
                    or type(solved) is not int or type(total) is not int or not 0 <= solved <= total or total < 1
                    or not track_summary):
                continue
            sol_score = round(float(sol_score), 4)
        seen.add(norm)
        picked.append(dict(
            rank=rk,
            team=team,
            sol_score=sol_score,
            solved=solved,
            total=total,
            track_summary=track_summary,
            latest_date=latest_date,
            method_status=status,
            method_url=method_url,
            method_summary=summary,
            method_analysis=analysis,
        ))
    picked.sort(key=lambda x: (x['rank'], -x['sol_score'], x['team'].casefold()))
    return picked[:SOL_EXECBENCH_MAX]


def select_weekly_stars(report):
    """Validate and rank top-5 GitHub Agent weekly star gainers against real trending snapshots."""
    raw_list = report.get('weekly_stars')
    if not isinstance(raw_list, list):
        return []
    snapshots = {}
    for entry in report.get('weekly_star_pool') or []:
        if isinstance(entry, dict) and entry.get('repo') and type(entry.get('gain')) is int and entry['gain'] > 0:
            snapshots[entry['repo'].casefold()] = dict(
                repo=entry['repo'],
                gain=entry['gain'],
                stars=entry.get('total_stars', 0),
                source_url=link(entry.get('source_url', '')) or 'https://github.com/trending?since=weekly',
            )
    for row in (report.get('trending') or {}).get('weekly') or []:
        if isinstance(row, list) and len(row) == 4 and type(row[0]) is int and row[0] > 0:
            key = str(row[1]).casefold()
            if key not in snapshots:
                snapshots[key] = dict(
                    repo=str(row[1]),
                    gain=row[0],
                    stars=row[3] if type(row[3]) is int else 0,
                    source_url='https://github.com/trending?since=weekly',
                )
    picked, seen = [], set()
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        url = link(item.get('url', ''))
        if not re.fullmatch(r'https://github\.com/[\w-]+/[\w.-]+', url, re.ASCII):
            continue
        repo_slug = url.removeprefix('https://github.com/')
        norm = repo_slug.casefold()
        if norm in seen:
            continue
        tag = item.get('tag', '')
        pitch = clean(item.get('pitch', ''), 62)
        if tag not in WEEKLY_STAR_TAGS or not pitch or len(pitch) > 60:
            continue
        stars = item.get('stars')
        gain = item.get('gain')
        source_url = 'https://github.com/trending?since=weekly'
        if snapshots:
            snap = snapshots.get(norm)
            if not snap or snap['stars'] <= snap['gain']:
                continue
            repo_slug = snap['repo']
            stars = snap['stars']
            gain = snap['gain']
            source_url = snap['source_url']
        else:
            if type(stars) is not int or type(gain) is not int or not 0 < gain < stars:
                continue
        if is_noise_repo(repo_slug, pitch, stars=stars) or is_self_hosted_inference(repo_slug + ' ' + pitch):
            continue
        seen.add(norm)
        picked.append(dict(
            repo=repo_slug,
            url='https://github.com/' + repo_slug,
            stars=stars,
            gain=gain,
            tag=tag,
            pitch=pitch,
            source_url=source_url,
        ))
    picked.sort(key=lambda x: (-x['gain'], -x['stars'], x['repo'].casefold()))
    return picked[:WEEKLY_STARS_MAX]


def select(report, day, history, *, retained=None):
    projects, news = candidates(report, day, history)
    if retained is not None:
        retained.extend(projects + news)
    score_projects(projects)
    report['popularity_pool'] = score_news(news)

    def project_priority(i):
        age = (day - date.fromisoformat(i['date'])).days
        return (0 if not i['backfill'] else 1 if age < 7 else 2, *rank(i))

    projects.sort(key=project_priority)
    news.sort(key=news_priority)
    pool = _prune_projects(projects, 12)
    best, quality = [], ()
    max_proj = min(PROJECTS_MAX, len(pool))
    for count in range(max_proj, -1, -1):
        for group in combinations(pool, count):
            used = set()
            for i in group:
                if used & keys(i):
                    break
                used.update(keys(i))
            else:
                if count > PROJECTS_MIN:
                    sub_floor = [i for i in group if i['technical_score'] < EXTRA_SCORE_FLOOR]
                    # Extra project slots require >=80; allow at most one 76-79 item if it fills the sole 成熟底座 or sole ADE/工作流体验 slot.
                    mature_count = sum(1 for i in group if i['section'] == '成熟底座')
                    ux_count = sum(1 for i in group if i.get('domain') == UX_WORKFLOW_DOMAIN)
                    if len(sub_floor) > 1 or any(
                        i['technical_score'] < AXIS_SEED_FLOOR or not (
                            (i['section'] == '成熟底座' and mature_count == 1)
                            or (i.get('domain') == UX_WORKFLOW_DOMAIN and ux_count == 1 and i['technical_score'] >= 78)
                        )
                        for i in sub_floor
                    ):
                        continue
                proj_coding = sum(1 for i in group if i.get('domain') == 'Coding Agent')
                group_axes = {a for i in group for a in item_axes(i)}
                news_coding_budget = min(CODING_NEWS_MAX, max(0, CODING_TOTAL_MAX - proj_coding))
                rsi_articles = _pick_articles(news, used, group_axes, day, coding_budget=news_coding_budget)
                articles = sorted(rsi_articles, key=rank)
                choice = sorted(group, key=rank) + articles
                complete = (
                    PROJECTS_MIN <= count <= PROJECTS_MAX
                    and RSI_NEWS_MIN <= len(rsi_articles) <= RSI_NEWS_MAX
                )
                min_filled = min(count, PROJECTS_MIN) + min(len(rsi_articles), RSI_NEWS_MIN)
                article_axes = {a for i in articles for a in item_axes(i)}
                total_axes = len((group_axes | article_axes) & set(CORE_AXES))
                section_axes = len(group_axes & set(CORE_AXES)) + len(article_axes & set(CORE_AXES))
                news_sections = len({i['section'] for i in articles})
                news_unique_sources = len({i['source'].casefold() for i in articles})
                mature = sum(1 for i in group if i['section'] == '成熟底座')
                rising = sum(1 for i in group if i['section'] in RISING)
                tier_penalty = (max(0, 1 - mature) + max(0, 2 - rising)) if count >= PROJECTS_MIN else 0
                total_coding = sum(1 for i in choice if i.get('domain') == 'Coding Agent')
                coding_overflow = max(0, proj_coding - CODING_PROJ_MAX) + max(0, total_coding - CODING_TOTAL_MAX)
                has_ux_domain = 1 if any(i.get('domain') == UX_WORKFLOW_DOMAIN for i in choice) else 0
                multi_axis_ratio = round(
                    sum(1 for i in choice if len(item_axes(i)) >= 2) / len(choice), 4
                ) if choice else 0.0
                empirical_ratio = round(
                    sum(1 for i in choice if i.get('evidence') in EMPIRICAL_EVIDENCE) / len(choice), 4
                ) if choice else 0.0
                avg_imp = round(sum(i['importance'] for i in choice) / len(choice), 4) if choice else 0.0
                score = (
                    0 if complete else 1,
                    -min_filled,
                    coding_overflow,
                    -total_axes,
                    -has_ux_domain,
                    -news_sections,
                    -section_axes,
                    tier_penalty,
                    sum(i['backfill'] for i in articles),
                    -len(choice),
                    -multi_axis_ratio,
                    -news_unique_sources,
                    -empirical_ratio,
                    -avg_imp,
                    sum(project_priority(i)[0] for i in group),
                    -round(sum(i['importance'] for i in articles), 4),
                    -round(sum(i['importance'] for i in group), 4),
                    tuple(news_priority(i) for i in articles),
                )
                if not quality or score < quality:
                    best, quality = choice, score
    return best


def require_complete(items):
    hot = [i for i in items if i.get('section') in HOT]
    rsi = [i for i in items if i.get('section') in INFRA]
    if (not (PROJECTS_MIN <= len(hot) <= PROJECTS_MAX)
            or not (RSI_NEWS_MIN <= len(rsi) <= RSI_NEWS_MAX)):
        raise RuntimeError(
            f"开源项目 {len(hot)}/{PROJECTS_MIN}-{PROJECTS_MAX}，"
            f"RSI 资讯 {len(rsi)}/{RSI_NEWS_MIN}-{RSI_NEWS_MAX}，停止发布"
        )
    if items != sorted(hot, key=rank) + sorted(rsi, key=rank):
        raise RuntimeError("日报未按栏目和重要性排序，停止发布")
    used = set()
    for item in items:
        if used & keys(item):
            raise RuntimeError('重复项目或事件，停止发布')
        used.update(keys(item))


def fmt_num(n):
    if n >= 10000:
        return f'{n / 1000:.1f}k'
    return f'{n:,}'


def signal(i):
    if i['section'] == '飙升热项':
        period = '日' if i['period'] == 'daily' else '周'
        return f"飙升热项 · {period}增 +{i['gain']:,} ★（+{growth_rate(i):.1f}%，总 {fmt_num(i['stars'])} ★）"
    if i['section'] == '新锐工具':
        opened = datetime.fromisoformat(i['opened_at']).astimezone(TZ)
        return f"新锐工具 · {opened:%m-%d} 开源 · {fmt_num(i['stars'])} ★"
    return f"成熟底座 · {fmt_num(i['stars'])} ★"


def credibility(evidence):
    return CREDIBILITY.get(evidence, plain(evidence))


def plain(value):
    # Keep formatting, links and mentions under the renderer's control.
    text = ' '.join(value.split()).translate(str.maketrans({
        '<': '＜', '>': '＞', '[': '［', ']': '］', '*': '＊', '`': '｀',
        '\\': '＼', '|': '｜', '~': '～', '@': '＠',
    }))
    return ('＃' + text[1:]) if text.startswith('#') else text


def markdown_link(label, url):
    safe = link(url)
    if not safe:
        return plain(label)
    safe = urllib.parse.quote(safe, safe=':/?&=+%,-._~')
    return f'[{plain(label)}]({safe})'


def news_heat(i):
    heat = i.get('popularity') or {}
    parts = []
    disc_url = heat.get('discussion_url', '')
    if disc_url:
        platform = heat.get('platform') or _infer_platform(disc_url) or '讨论'
        metrics = []
        if type(heat.get('score')) is int and heat['score'] >= 0:
            metrics.append(f"{fmt_num(heat['score'])}赞")
        if type(heat.get('comments')) is int and heat['comments'] >= 0:
            metrics.append(f"{fmt_num(heat['comments'])}评")
        if metrics or link(disc_url) != link(i.get('url', '')):
            label = f"{platform} {'/'.join(metrics)}" if metrics else f"{platform} 讨论"
            parts.append(markdown_link(label, disc_url))
    author_url = heat.get('author_url', '')
    followers = heat.get('followers', -1)
    if author_url and type(followers) is int and followers >= 0:
        host = (urllib.parse.urlsplit(author_url).hostname or '').lower().removeprefix('www.')
        site = 'GitHub' if host == 'github.com' else 'X' if host in ('x.com', 'twitter.com') else '主页'
        parts.append(markdown_link(f"{site} {fmt_num(followers)}关注", author_url))
    return ' · '.join(parts) if parts else '暂无公开讨论热度'


def render(report, day):
    items = report['items']
    edition = plain(report.get('edition', ''))
    title = ' · '.join(filter(None, ('Agent 底座与编排技术日报', edition, str(day))))
    blocks = ['# ' + title]
    hot = [i for i in items if i['section'] in HOT]
    rsi_news = [i for i in items if i['section'] in INFRA]
    sol_top = report.get('sol_execbench') or []
    if items:
        axis_counts = Counter(a for i in items for a in item_axes(i))
        multi_hit = sum(1 for i in items if len(item_axes(i)) >= 2)
        axis_parts = [f"{a} {axis_counts[a]}" for a in CORE_AXES]
        empirical = sum(1 for i in items if i.get('evidence') in EMPIRICAL_EVIDENCE)
        sol_part = f" · SOL榜单 Top {len(sol_top)}" if sol_top else ''
        blocks.append(
            f"**关注点命中**：综合命中 {multi_hit}/{len(items)}（{' · '.join(axis_parts)}｜项目 {len(hot)} · RSI资讯 {len(rsi_news)}{sol_part} · 实测依据 {empirical}/{len(items)}）"
        )
    weekly = report.get('weekly_stars') or []
    if weekly:
        blocks.append(f'**GitHub Agent 周涨星榜 · Top {len(weekly)}**')
        rows = []
        for idx, w in enumerate(weekly, 1):
            rate = 100 * w['gain'] / (w['stars'] - w['gain']) if w['stars'] > w['gain'] else 0.0
            repo_link = markdown_link(w['repo'], w['url'])
            gain_text = f"周增 +{w['gain']:,} ★（+{rate:.1f}%，总 {fmt_num(w['stars'])} ★）"
            gain_link = markdown_link(gain_text, w.get('source_url') or 'https://github.com/trending?since=weekly')
            rows.append(
                f"**{idx}. {repo_link}** · {gain_link} · {plain(w['tag'])}<br>\n{plain(w['pitch'])}"
            )
        blocks.extend(rows)
    sections_spec = [
        (hot, '开源底座与热门项目'),
        (rsi_news, 'Harness-RSI 相关资讯'),
    ]
    for group, heading in sections_spec:
        if group:
            blocks.append(f'**{heading} · {len(group)}**')
        for idx, i in enumerate(group, 1):
            summary = i['summary']
            max_sum = 115 if i.get('kind') == '论文' else 85
            if not summary.strip() or len(summary) > max_sum:
                raise RuntimeError(f'摘要应为 1 至 {max_sum} 字的完整短句')
            impact = i.get('impact', '').strip()
            takeaway = i.get('test', '').strip()
            axes = item_axes(i)
            if len(axes) >= 2:
                axis_label = '综合·' + '/'.join(plain(a) for a in axes)
            elif len(axes) == 1:
                axis_label = plain(axes[0])
            else:
                axis_label = plain(i['axis'])
            badge = f"【{axis_label} · {plain(i['section'])}】"
            cred = credibility(i['evidence'])
            tag = ' · 近期补选' if i.get('backfill') else ''
            if i['section'] in HOT:
                source = markdown_link(i['source'], i['url'])
                sig = signal(i)
                if i['section'] in RISING and i.get('reference'):
                    sig = markdown_link(sig, i['reference'])
                elif i['section'] == '成熟底座' and i.get('reference'):
                    source += ' · ' + markdown_link('近期进展', i['reference'])
                meta = f"{source} · {sig} · {plain(i['domain'])} · {cred} · {i['date'][5:]}{tag}"
                title_text = plain(i['title'])
            else:
                tier = plain(i.get('source_tier', '技术社区'))
                orig_label = '论文原文' if i.get('kind') == '论文' else '原文'
                source = f"{plain(i['source'])} · {markdown_link(orig_label, i['url'])}"
                if i.get('reference'):
                    source += ' · ' + markdown_link('佐证', i['reference'])
                heat = news_heat(i)
                meta = f"{tier} · {source} · {cred} · {heat} · {i['date'][5:]}{tag}"
                title_text = markdown_link(i['title'], i['url'])
            lines = [f"**{idx}. {badge}{title_text}**"]
            if takeaway:
                lines.append(plain(takeaway))
            lines.append(meta)
            quote_lines = [f"> 简介：{plain(summary)}"]
            if impact:
                quote_lines.append(f"> 依据：{plain(impact)}")
            blocks.append('<br>\n'.join(lines) + '\n' + '<br>\n'.join(quote_lines))
    if sol_top:
        snap = report.get('sol_execbench_snapshot') or {}
        board_url = link(snap.get('url', '')) or SOL_LEADERBOARD_URL
        gpu = plain(str(snap.get('gpu') or 'B200'))
        stack = plain(str(snap.get('stack_version') or 'v1.1'))
        total_k = snap.get('total_kernels') or sol_top[0].get('total', 235)
        blocks.append(
            f"**SOL-ExecBench 榜单 · Top {len(sol_top)} 及方法分析**<br>\n"
            f"{markdown_link('NVIDIA 官方榜单', board_url)}（{gpu} · {stack} · {total_k} 题四赛道加权 SOL Score）"
        )
        top_names = set()
        for row in sol_top:
            top_names.add(row['team'].casefold())
            header = f"**{row['rank']}. {plain(row['team'])} · SOL {row['sol_score']:.4f}（{row['solved']}/{row['total']}）**"
            meta_parts = [plain(row['track_summary']), plain(row['method_status'])]
            if row.get('method_url'):
                meta_parts.append(markdown_link('方案资料', row['method_url']))
            else:
                meta_parts.append(markdown_link('官方榜单', board_url))
            if row.get('latest_date'):
                meta_parts.append(plain(row['latest_date'][5:] if len(row['latest_date']) == 10 else row['latest_date']))
            blocks.append(
                '<br>\n'.join([header, plain(row['method_summary']), ' · '.join(meta_parts)])
                + f"\n> 方法分析：{plain(row['method_analysis'])}"
            )
        extra_leaders = [
            f"{plain(tl['track'])} #1 {plain(tl['team'])}（{tl['sol_score']:.4f}）"
            for tl in (snap.get('track_leaders') or [])
            if isinstance(tl, dict) and tl.get('team') and tl['team'].casefold() not in top_names
        ]
        if extra_leaders:
            blocks.append('单赛道榜首速览：' + ' · '.join(extra_leaders))
    return '\n\n'.join(blocks)


def payload(message, secret='', timestamp=None):
    title, _, content = message.partition('\n\n')
    elements = [{'tag': 'markdown', 'content': chunk.replace('<br>\n', '\n')}
                for chunk in content.split('\n\n') if chunk]
    card = {
        'schema': '2.0',
        'config': {'update_multi': True},
        'header': {'template': 'blue', 'title': {'tag': 'plain_text', 'content': title.removeprefix('# ')}},
        'body': {'elements': elements},
    }
    body = {'msg_type': 'interactive', 'card': card}
    if secret:
        stamp = str(timestamp or int(time.time()))
        sig = hmac.digest((stamp + '\n' + secret).encode(), b'', 'sha256')
        body.update(timestamp=stamp, sign=base64.b64encode(sig).decode())
    raw = json.dumps(body, ensure_ascii=False).encode()
    if len(raw) > 19000:
        raise RuntimeError("日报超过消息大小限制")
    return raw


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


SEND_RETRY_DELAYS = (30, 60, 180)
RETRYABLE_CODES = {'19006', '11232', '429'}


class RetryableSendError(RuntimeError):
    """The server explicitly rejected the message or no connection was made."""


def rejection_detail(result, cfg):
    detail = str(result.get('msg') or result.get('StatusMessage') or '')
    for value in (cfg['FEISHU_WEBHOOK'], cfg['FEISHU_WEBHOOK'].rsplit('/', 1)[-1], cfg.get('FEISHU_SECRET')):
        if value:
            detail = detail.replace(value, '[已隐藏]')
    detail = re.sub(r'https?://\S+|[a-zA-Z0-9_+/=-]{24,}', '[已隐藏]', detail, flags=re.I)
    return ' '.join(detail.split())[:300]


def post_once(message, cfg):
    # Rebuild the timestamp and signature for each attempt.
    raw = payload(message, cfg.get('FEISHU_SECRET'))
    req = urllib.request.Request(cfg['FEISHU_WEBHOOK'], data=raw, headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as res:
            log_id = getattr(res, 'headers', {}).get('X-Tt-Logid', '')
            result = json.load(res)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 429:
            raise RetryableSendError('飞书限流 HTTP 429') from None
        raise RuntimeError(f'飞书返回 HTTP {exc.code}，未确认送达，请先核对群消息') from None
    except Exception as exc:
        cause = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        if isinstance(cause, (socket.gaierror, ConnectionRefusedError)):
            raise RetryableSendError('飞书连接未建立 ' + type(cause).__name__) from None
        raise RuntimeError('飞书请求结果不明，先查群消息再决定是否重试：' + type(cause).__name__) from None
    if not isinstance(result, dict):
        raise RuntimeError('飞书响应格式异常，未确认送达，请先核对群消息')
    code = str(result.get('code', result.get('StatusCode')))
    if code == '0':
        return
    if not re.fullmatch(r'-?\d{1,12}', code):
        raise RuntimeError('飞书响应缺少有效状态码，未确认送达，请先核对群消息')
    error = RetryableSendError if code in RETRYABLE_CODES else RuntimeError
    trace = f' LogID={log_id}' if re.fullmatch(r'[A-Za-z0-9_-]{1,128}', log_id) else ''
    raise error(f'飞书拒绝，错误码 {code}{trace} {rejection_detail(result, cfg)}'.rstrip())


def post(message):
    cfg = config()
    attempts = len(SEND_RETRY_DELAYS) + 1
    for attempt in range(1, attempts + 1):
        try:
            post_once(message, cfg)
            return
        except RuntimeError as exc:
            stamp = datetime.now(TZ).isoformat(timespec='seconds')
            info = f'{stamp} 飞书发送第 {attempt}/{attempts} 次失败，{exc}'
            if not isinstance(exc, RetryableSendError) or attempt == attempts:
                raise RuntimeError(info + '，停止发送') from None
            delay = SEND_RETRY_DELAYS[attempt - 1]
            print(f'{info}，{delay} 秒后重试', file=sys.stderr, flush=True)
            time.sleep(delay)


def save(path, data):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(data)
    temp.replace(path)


def archive(report, day, history):
    retained = []
    report['items'] = select(report, day, history, retained=retained)
    report['weekly_stars'] = select_weekly_stars(report)
    report['sol_execbench'] = select_sol_execbench(report)
    hot = [i for i in report['items'] if i.get('section') in HOT]
    rsi = [i for i in report['items'] if i.get('section') in INFRA]
    if len(hot) < PROJECTS_MIN or len(rsi) < RSI_NEWS_MIN:
        save(STATE / f'{day}.pending', json.dumps(retained, ensure_ascii=False))
    require_complete(report['items'])
    save(STATE / f'{day}.md', render(report, day) + '\n')
    save(STATE / f'{day}.json', json.dumps(report, ensure_ascii=False, indent=2))


def history(day):
    rows = []
    for ago in range(1, DEDUP_DAYS + 1):
        d = day - timedelta(days=ago)
        marker = STATE / f'{d}.sent'
        if marker.exists():
            rows.extend(json.loads(marker.read_text()))
    return rows


def run(mode, now):
    day = now.date()
    target = STATE / f'{day}.json'
    sent = STATE / f'{day}.sent'
    if mode == 'sources':
        pool = source_pool.plan(json.loads((ROOT / 'sources.json').read_text()), day, STATE)
        print(json.dumps(pool, ensure_ascii=False, indent=2))
        return
    if sent.exists():
        print("今日已推送，跳过")
        return
    if mode == 'prepare':
        prev = history(day)
        # Keep valid candidates if a scheduled retry is needed.
        pending = STATE / f'{day}.pending'
        retained = json.loads(pending.read_text()) if pending.exists() else []
        exclude = [[i['event'], i['title'], i['url'], i.get('section', '')] for i in retained]
        report = research(now, prev[:36], STATE, retry_exclude=exclude)
        report['items'].extend(retained)
        archive(report, day, prev)
        pending.unlink(missing_ok=True)
        print(render(report, day))
        return
    if not target.exists():
        raise RuntimeError("今日采集未完成，拒绝发送旧稿")
    report = json.loads(target.read_text())
    message = render(report, day)
    if mode == 'preview':
        print(message)
        return
    require_complete(report['items'])
    post(message)
    save(sent, json.dumps([[i['event'], i['title'], i['url']] for i in report['items']], ensure_ascii=False))
    print("飞书已确认接收")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['prepare', 'preview', 'send', 'check', 'sources'])
    mode = parser.parse_args().mode
    if mode == 'check':
        config()
        print("飞书配置格式正确，未发送")
        return
    STATE.mkdir(exist_ok=True)
    with (STATE / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        run(mode, datetime.now(TZ))


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        msg = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        print(msg, file=sys.stderr)
        sys.exit(1)
