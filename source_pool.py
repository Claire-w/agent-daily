"""Rebuild the dynamic authority-source overlay from dated reports. Never edit the seed list."""
from collections import Counter, defaultdict
from datetime import timedelta
import json
import re
from urllib.parse import urlsplit

GH_RESERVED = {
    'topics', 'orgs', 'users', 'features', 'collections', 'marketplace', 'trending',
    'explore', 'sponsors', 'about', 'pricing', 'enterprise', 'login', 'join', 'signup',
    'settings', 'notifications', 'pulls', 'issues', 'search', 'apps', 'security', 'site',
}
X_RESERVED = {
    'home', 'explore', 'search', 'notifications', 'messages', 'settings', 'i',
    'intent', 'compose', 'login', 'signup', 'tos', 'privacy', 'hashtag', 'share',
}
SITE_IGNORED = {
    'arxiv.org', 'huggingface.co', 'open.feishu.cn', 't.co', 'bit.ly',
    'github.com', 'x.com', 'twitter.com', 'news.ycombinator.com', 'reddit.com',
    'old.reddit.com', 'youtube.com', 'youtu.be', 'medium.com', 'zhihu.com',
    'v2ex.com', 'linux.do', 'qbitai.com', 'infoq.cn', 'oschina.net',
}


def identify(url):
    """Keep canonical identifiers only. Never use a discovered URL as a feed endpoint."""
    if not isinstance(url, str) or not re.fullmatch(r'https://[A-Za-z0-9.-]+(?:/[^\s<>\\]{0,400})?', url):
        return None
    u = urlsplit(url)
    host = (u.hostname or '').lower().removeprefix('www.')
    parts = [p for p in u.path.strip('/').split('/') if p]
    if host == 'github.com':
        if not parts or parts[0].lower() in GH_RESERVED:
            return None
        owner = parts[0]
        if not re.fullmatch(r'[\w-]{1,39}', owner, re.ASCII):
            return None
        if len(parts) == 1:
            return 'gh:' + owner.lower()
        repo = parts[1]
        if re.fullmatch(r'[\w.-]{1,100}', repo, re.ASCII) and repo.strip('.'):
            return 'repo:' + owner.lower() + '/' + repo.lower()
        return None
    if host in ('x.com', 'twitter.com'):
        if not parts:
            return None
        handle = parts[0]
        if handle.lower() in X_RESERVED or not re.fullmatch(r'[A-Za-z0-9_]{1,15}', handle):
            return None
        if len(parts) == 1 or (len(parts) >= 3 and parts[1] == 'status' and parts[2].isdigit()):
            return 'x:' + handle.lower()
        return None
    if (re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,24}', host)
            and not host.endswith(('.local', '.internal', '.test', '.invalid', '.localhost', '.onion'))
            and host not in SITE_IGNORED):
        return 'site:' + host
    return None


def nominations(values, limit=8):
    result = {}
    for url in values:
        key = identify(url)
        if key:
            result[key] = url
        if len(result) == limit:
            break
    return list(result.values())


def plan(cfg, day, state):
    web = cfg['web']
    pinned = {'repo:' + r.lower() for r in cfg['releases']}
    pinned.update('x:' + x.lower() for x in web.get('X 公开索引', []))
    pinned.update('gh:' + g.lower() for g in web.get('GitHub 作者与组织', []))
    pinned.update('site:' + v.split('/')[0].lower().removeprefix('www.')
                  for urls in web.values() for v in urls if '.' in v)
    pinned.update('site:' + (urlsplit(url).hostname or '').lower().removeprefix('www.') for url in cfg['feeds'].values())
    blocked = {v.lower() for v in cfg.get('exclude_dynamic', [])}
    scores = Counter()
    tried = defaultdict(list)
    previous = set()
    review = True
    for age in range(1, 31):
        path = state / f'{day - timedelta(days=age)}.json'
        if not path.exists():
            continue
        try:
            report = json.loads(path.read_text())
        except (ValueError, OSError):
            continue
        pool = report.get('source_pool', {})
        if age == 1:
            previous.update(pool.get('active', []))
        if age < 7 and pool.get('review'):
            review = False
        errors = report.get('feed_errors', {})
        for name in pool.get('checked', []):
            tried[name].append((age, name in errors))
        # Harvest primary URLs, references, and verified author profiles from picked non-paper items.
        picked = set()
        derived_owners = set()
        for item in report.get('items', []):
            if item.get('kind') == '论文':
                continue
            pop = item.get('popularity') or {}
            refs = [item.get('url'), pop.get('author_url')]
            if item.get('section') != '飙升热项':
                refs.append(item.get('reference'))
            for candidate_url in refs:
                key = identify(candidate_url)
                if key:
                    picked.add(key)
                    if key.startswith('repo:'):
                        derived_owners.add('gh:' + key.split(':', 1)[1].split('/', 1)[0])
        proposed = {identify(url) for url in report.get('discoveries', [])}
        for key in (picked | derived_owners | proposed) - pinned - blocked - {None}:
            if key in picked:
                scores[key] += 4 if age <= 7 else 2 if age <= 14 else 1
            elif key in derived_owners:
                scores[key] += 2 if age <= 7 else 1 if age <= 14 else 0
            elif age <= 14:
                scores[key] += 2 if age <= 7 else 1

    failing = {name: obs[0][0] for name, obs in tried.items()
               if len(obs) >= 3 and all(failed for _, failed in obs[:3])}
    active = []
    paused = []
    dynamic_owners = set()
    slots = {'repo': 12, 'gh': 12, 'x': 18, 'site': 12}
    for key in sorted(scores, key=lambda k: (-scores[k], k)):
        if scores[key] <= 0:
            continue
        kind, value = key.split(':', 1)
        if kind == 'repo' and failing.get(value, 99) < 7:
            paused.append(key)
            continue
        if slots[kind] > 0:
            active.append(key)
            slots[kind] -= 1
            if kind == 'repo':
                cfg['releases'].append(value)
                dynamic_owners.add(value.split('/', 1)[0])
            elif kind == 'gh':
                web.setdefault('GitHub 作者与组织', []).append(value)
                dynamic_owners.add(value)
            elif kind == 'x':
                web.setdefault('X 公开索引', []).append(value)
            else:
                web.setdefault('近期活跃站点', []).append(value)
    # Keep the original feeds running even when a proxy outage affects all of them.
    return dict(
        active=active,
        added=sorted(set(active) - previous),
        removed=sorted(previous - set(active)),
        paused=paused,
        dynamic_owners=sorted(dynamic_owners),
        scores={k: v for k, v in scores.items() if v > 0},
        failing=sorted(failing),
        review=review or any(
            age == 1 and len(tried[name]) >= 3 and (len(tried[name]) == 3 or not tried[name][3][1])
            for name, age in failing.items()
        ),
        checked=list(cfg['feeds']) + cfg['releases'],
    )
