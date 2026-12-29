"""Rebuild the source overlay from dated reports. Never edit the seed list."""
from collections import Counter, defaultdict
from datetime import timedelta
import json
import re
from urllib.parse import urlsplit


def identify(url):
    """Keep identifiers only. Never use a discovered URL as a feed endpoint."""
    if not isinstance(url, str) or not re.fullmatch(r'https://[A-Za-z0-9.-]+/[^\s<>\\]{1,400}', url):
        return None
    u = urlsplit(url)
    host = u.hostname.removeprefix('www.')
    parts = u.path.strip('/').split('/')
    if host == 'github.com':
        if len(parts) < 2 or parts[0].lower() in ('topics','orgs','users','features','collections','marketplace'):
            return None
        owner, repo = parts[:2]
        if (re.fullmatch(r'[\w-]{1,39}',owner,re.ASCII) and
                re.fullmatch(r'[\w.-]{1,100}',repo,re.ASCII) and repo.strip('.')):
            return 'repo:'+owner.lower()+'/'+repo.lower()
        return None
    if host in ('x.com','twitter.com'):
        if (len(parts)>=3 and parts[1]=='status' and parts[2].isdigit()
                and re.fullmatch(r'[A-Za-z0-9_]{1,15}',parts[0])):
            return 'x:'+parts[0].lower()
        return None
    if (re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,24}',host)
            and not host.endswith(('.local','.internal','.test','.invalid','.localhost','.onion'))
            and host not in ('arxiv.org','huggingface.co','open.feishu.cn','t.co','bit.ly')):
        return 'site:'+host
    return None


def nominations(values):
    result = {}
    for url in values:
        key = identify(url)
        if key:
            result[key] = url
        if len(result) == 5:
            break
    return list(result.values())


def plan(cfg, day, state):
    web = cfg['web']
    pinned = {'repo:'+r.lower() for r in cfg['releases']}
    pinned.update('x:'+x.lower() for x in web.get('X 公开索引', []))
    pinned.update('site:'+v.split('/')[0].lower().removeprefix('www.')
                  for urls in web.values() for v in urls if '.' in v)
    pinned.update('site:'+urlsplit(url).hostname.removeprefix('www.') for url in cfg['feeds'].values())
    blocked = {v.lower() for v in cfg.get('exclude_dynamic', [])}
    scores = Counter()
    tried = defaultdict(list)
    previous = set()
    review = True
    for age in range(1,31):
        path = state/f'{day-timedelta(days=age)}.json'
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
        # Never treat a mere appearance in the active pool as an endorsement.
        picked = {identify(i.get('url')) for i in report.get('items',[]) if i.get('kind')!='论文'}
        proposed = {identify(url) for url in report.get('discoveries',[])}
        for key in (picked | proposed) - pinned - blocked - {None}:
            if key in picked:
                scores[key] += 4 if age <= 7 else 2 if age <= 14 else 1
            elif age <= 14:
                scores[key] += 2 if age <= 7 else 1

    failing = {name:obs[0][0] for name, obs in tried.items()
               if len(obs)>=3 and all(failed for _,failed in obs[:3])}
    active = []
    paused = []
    slots = {'repo': 10, 'x': 15, 'site': 10}
    for key in sorted(scores, key=lambda k: (-scores[k], k)):
        kind,value = key.split(':',1)
        if kind=='repo' and failing.get(value,99)<7:
            paused.append(key)
            continue
        if slots[kind] > 0:
            active.append(key)
            slots[kind] -= 1
            if kind=='repo':
                cfg['releases'].append(value)
            elif kind=='x':
                web['X 公开索引'].append(value)
            else:
                web.setdefault('近期活跃站点',[]).append(value)
    # Keep the original feeds running even when a proxy outage affects all of them.
    return dict(active=active, added=sorted(set(active)-previous),
                removed=sorted(previous-set(active)), paused=paused, scores=dict(scores),
                failing=sorted(failing), review=review or any(age==1 and len(tried[name])>=3
                    and (len(tried[name])==3 or not tried[name][3][1]) for name,age in failing.items()),
                checked=list(cfg['feeds'])+cfg['releases'])
