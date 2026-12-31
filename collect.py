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
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import source_pool

ROOT = Path(__file__).resolve().parent

RSI_OR_SOL_HARNESS = re.compile(
    r'harness[- ]?rsi|recursive[- ]?self[- ]?improv|self[- ]?improv(?:ing|ement)\s+(?:agent|harness|prompt|skill|workflow)'
    r'|self[- ]?evolv(?:ing|e)\s+(?:agent|harness|workflow)|meta[- ]?harness|harness[- ]?(?:optimiz|evol|search|compil)'
    r'|\brsibench\b|\brsi[- ]?galaxy\b|\brrsi\b|\bpluginrsi\b|\bgepa\b|harness2'
    r'|sol[- ]?execbench|kernelbench|flashinfer[- ]?bench|kernel[- ]?agent|gpu[- ]?kernel[- ]?(?:optimiz|agent|evol)'
    r'|递归自我改进|自我改进|自演化|底座演化|算子打榜|算子优化\s*agent',
    re.I,
)
CORE_INFRA = re.compile(
    r'multi[- ]?agent|agent[- ]?(?:orchestrat|harness|runtime|framework|sandbox|memory|eval|gateway|workflow|ide|workspace|scheduling)'
    r'|harness[- ]?rsi|recursive[- ]?self[- ]?improv|self[- ]?evolv(?:ing|e)\s+agent|meta[- ]?harness|\brsibench\b|\brrsi\b|sol[- ]?execbench|kernel[- ]?agent'
    r'|llm[- ]?rout(?:ing|er)|model[- ]?rout(?:ing|er)|ai[- ]?gateway|auto[- ]?rout(?:ing|er)|step[- ]?level rout|model[- ]?cascade'
    r'|context[- ]?(?:engineering|compress|compact|manag|window|compil)|token[- ]?(?:optim|reduc|sav|compress|budget)'
    r'|prompt[- ]?cach|prefix[- ]?cach|session[- ]?affinity|failover|hedg(?:ing|ed)|fallback|latency|parallel[- ]?tool'
    r'|human[- ]?in[- ]?the[- ]?loop|checkpoint|crash[- ]?recovery|interrupt|steering|session[- ]?continuity|workflow[- ]?ux'
    r'|\bade\b|agentic[- ]?development|skills?[- ]?framework|superpowers|\bgstack\b|\bt3code\b|triage'
    r'|tool[- ]?(?:use|call|search|consolidat|load)|\bmcp\b|\ba2a\b|orchestrat|sandbox|microvm|sub[- ]?agent|worktrees?|\bswarm\b|handoff'
    r'|fleet of (?:bots|agents)|remote runtime|control[- ]?plane|guardrail|observabil|state[- ]?machine|\bdag\b|agent[- ]?as[- ]?a[- ]?judge'
    r'|多智能体|多\s*agent|编排|模型路由|任务调度|任务路由|路由|网关|上下文|压缩|提示词缓存|前缀缓存|降本|省\s*token|降耗时|并发|并行|延迟|沙箱|微虚机|底座|评测|护栏|人机协同|断点续跑|崩溃恢复|工作流体验|工作台|交互范式|自演化|递归自我改进',
    re.I,
)
CODING = re.compile(
    r'coding[- ]?agent|agentic[- ]?cod|claude[- ]?code|codex|opencode|code[- ]?review|codebase|code[- ]?search|swe[- ]?bench|编程智能体|代码检索|代码审查|自动编程',
    re.I,
)
MATCH = re.compile(
    r'agent|harness|token|prompt[- ]?cache|context|codex|claude code|tool call|mcp|\brag\b|\beval(?:s|uation)?\b'
    r'|retrieval|rout(?:ing|er)|gateway|tool[- ]?use|memory|sandbox|microvm|orchestrat|workflow|multi[- ]?agent|latency|parallel'
    r'|智能体|路由|调度|检索|记忆|工具调用|沙箱|工作流|压缩|上下文|缓存|编排|评测|底座|延迟|并发',
    re.I,
)
SELF_HOSTED_INFERENCE = re.compile(
    r'\b(?:vllm|vllm-omni|vllm-ascend|sglang|llm-d|tensorrt[- ]?llm|trt[- ]?llm|llama\.cpp|lmcache|mlx[- ]?lm|airllm|exllamav2|ktransformers)\b'
    r'|prefill[- /]?decode|\b1p1d\b|\btepd\b|disaggregat(?:ed|ion)\s+(?:serv|infer|prefill|moe)'
    r'|\b(?:nvfp4|fp8|fp4|int4|awq|gptq|gguf)\b'
    r'|cuda\s*graph|aclgraph|pagedattention|flashattention|speculative\s+decod'
    r'|expert\s+parallel|\beplb\b|tensor\s+parallel|pipeline\s+parallel'
    r'|\b(?:h100|h200|b200|gb200|gb300|ironwood|tpu|ascend|npu)\b'
    r'|kv[- ]?cache\s+(?:offload|evict|layout|tier|compress|quant|resilien|transfer|pool)'
    r'|training\s+control\s+plane|asymmetric\s+self-play|\b(?:rlhf|grpo|dpo)\b|pre-?training\s+cluster|post-?training'
    r'|自部署推理|推理引擎|推理框架|多卡集群|算子优化|量化解码|专家并行|预填充分离|显存管理|模型训练框架',
    re.I,
)
HARD_NOISE_REPO = re.compile(
    r'\bawesome[- _]|free-model|freellmapi|free tokens a month|9router|uncensored-ai|free chatbot'
    r'|short drama|motion comic|stop-motion|gamedev|blender-anything|3d modeling|video editor|images and videos'
    r'|launch films|vibe[- ]?trading|trading agent|hacking agent|red team|pentest|sprite[- ]?forge|game art'
    r'|paper acceptance|\bpcb\b|i-have-adhd|javaguide|prompt-and-agent-engineering|security-audit-skill|freefall|sculta|worldmonitor',
    re.I,
)
NOISE_REPO = re.compile(
    r'cursor[- ]?rules|skills?[- ]?(?:pack|collection|list|library|for coding agents)'
    r'|slash-command workflows|design vocabulary|ai slop|deslop|microcopy|linkedin|wechat'
    r'|cats at the bottom|design\.md',
    re.I,
)
STRONG_INFRA = re.compile(
    r'orchestrat|harness|runtime|framework|rout(?:ing|er)|gateway|sandbox|microvm|context[- ]?(?:compress|compact|engine|compil)'
    r'|token[- ]?(?:optim|compress)|prompt[- ]?cach|\bmcp\b|\ba2a\b|eval(?:uation)?|benchmark|observabil|memory',
    re.I,
)
NOISY_FEEDS = {
    'OpenAI Forum', 'LangChain Forum', 'Hugging Face Forum',
    'V2EX', 'InfoQ 中文', '开源中国', '量子位',
}
FORUM_SPAM = re.compile(
    r'\[推广\]|support case #|quota consumed|is that a record\?|unpredictable usage spikes'
    r'|free ai kanban|best ai agents for|防封|专属福利|minibook|图库|vibephotos|马斯克|code2video|permission to share',
    re.I,
)

NEWS_DAYS = 7
PAPER_POOL_DAYS = 30
ROOKIE_DAYS = 30
VALID_LICENSES = {
    'MIT', 'Apache-2.0', 'BSD-2-Clause', 'BSD-3-Clause', 'ISC', '0BSD',
    'MPL-2.0', 'GPL-2.0', 'GPL-3.0', 'LGPL-2.1', 'LGPL-3.0', 'AGPL-3.0', 'Unlicense',
}


def github_token():
    token = os.environ.get('GITHUB_TOKEN', '').strip()
    if token:
        return token
    path = ROOT / '.env'
    if path.exists() and not (path.stat().st_mode & 0o077):
        for line in path.read_text().splitlines():
            k, _, v = line.partition('=')
            if k.strip() == 'GITHUB_TOKEN':
                return v.strip()
    return ''


def github_headers():
    headers = {'User-Agent': 'AgentDaily/1.0'}
    token = github_token()
    if token:
        headers['Authorization'] = 'Bearer ' + token
    return headers


def is_self_hosted_inference(text):
    """Reject self-hosted model serving/inference engine/GPU cluster optimizations, while allowing Harness-RSI & SOL-ExecBench."""
    t = text or ''
    if RSI_OR_SOL_HARNESS.search(t):
        return False
    return bool(SELF_HOSTED_INFERENCE.search(t))


TRUSTED_WORKFLOW_OWNERS = {
    'mattpocock', 'obra', 'garrytan', 'stablyai', 'pingdotgg', 'paperclipai',
    'multica-ai', 'affaan-m', 'anthropics', 'openai', 'google', 'vercel', 'langchain-ai',
}


def is_noise_repo(name, desc, topics=(), stars=0, extra_owners=()):
    text = ' '.join([name, desc, *topics])
    if is_self_hosted_inference(text) or HARD_NOISE_REPO.search(text):
        return True
    parts = name.split('/')
    owner = parts[0].lower() if len(parts) >= 2 else ''
    repo_part = parts[-1]
    trusted_owners = TRUSTED_WORKFLOW_OWNERS | {o.lower() for o in extra_owners}
    trusted = owner in trusted_owners or (isinstance(stars, int) and stars >= 10000)
    if NOISE_REPO.search(text) and not STRONG_INFRA.search(text) and not trusted:
        return True
    if re.match(r'^awesome[-_.]', repo_part, re.I):
        return True
    if re.fullmatch(r'(?:[\w-]*[-_])?skills?$', repo_part, re.I) and not STRONG_INFRA.search(desc) and not trusted:
        return True
    return False


def news_start(now):
    # Publication dates use the Shanghai calendar, including the issue date.
    return now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=NEWS_DAYS - 1)


def _url_is_stale(url, start):
    match = re.search(r'/(20\d{2})/(0[1-9]|1[0-2])(?:/(0[1-9]|[12]\d|3[01]))?/', url)
    if not match:
        return False
    year, month, day_s = int(match.group(1)), int(match.group(2)), match.group(3)
    try:
        url_dt = datetime(year, month, int(day_s) if day_s else 28, tzinfo=start.tzinfo)
    except ValueError:
        return False
    return url_dt < start - timedelta(days=14)


def parse(raw, name, now):
    release = bool(re.fullmatch(r'[\w.-]+/[\w.-]+', name))
    start = now - timedelta(hours=48) if release else news_start(now)
    if b'<!ENTITY' in raw.upper():
        raise ValueError("entity")
    cleaned = re.sub(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]', b'', raw)
    tree = ET.fromstring(cleaned)
    entries = tree.findall('.//{*}item') + tree.findall('.//{*}entry')
    if not entries:
        raise ValueError("empty feed")
    rows = []
    noisy = name in NOISY_FEEDS
    for entry in entries:
        def read(tag):
            return (entry.findtext('{*}' + tag) or '').strip()
        try:
            pub = read('published')
            pub_date = read('pubDate')
            if pub:
                dt = datetime.fromisoformat(pub)
            elif pub_date:
                dt = parsedate_to_datetime(pub_date)
            else:
                stamp = read('updated') or read('date')
                if not stamp and name == '美团技术团队':
                    match = re.match(r'https://tech\.meituan\.com/(\d{4}/\d{2}/\d{2})/', read('link'))
                    if match:
                        stamp = match[1].replace('/', '-') + 'T00:00:00+08:00'
                if not stamp:
                    continue
                dt = datetime.fromisoformat(stamp)
            if not dt.tzinfo or not start <= dt <= now:
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        link = entry.find('{*}link')
        url = link.get('href') or link.text if link is not None else ''
        title = ' '.join(read('title').split())[:135]
        if not url or not url.startswith('https://') or len(url) > 300:
            continue
        if not release and _url_is_stale(url, start):
            continue
        if release:
            if re.search(r'alpha|nightly|canary', title, re.I):
                continue
        else:
            snippet = title + ' ' + read('description')[:260] + ' ' + read('summary')[:260]
            if is_self_hosted_inference(snippet):
                continue
            if noisy:
                if FORUM_SPAM.search(snippet) or not CORE_INFRA.search(snippet):
                    continue
            elif not CORE_INFRA.search(snippet) and not CODING.search(title) and not MATCH.search(snippet):
                continue
        rows.append([dt.astimezone(now.tzinfo).isoformat(timespec='minutes'), name, title, url])
    limit = 2 if ('/' in name or noisy) else 4
    return sorted(rows, reverse=True)[:limit]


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
        anchor = re.search(r'href="/[^"]+/stargazers"[^>]*>(.*?)</a>', block, re.S)
        count = re.sub(r'<[^>]+>', '', anchor[1]).strip().replace(',', '') if anchor else ''
        total_stars = int(count) if count.isdigit() else 0
        if is_noise_repo(project[1], summary, stars=total_stars):
            continue
        if CORE_INFRA.search(combined) or CODING.search(combined) or MATCH.search(combined):
            rows.append([int(growth[1].replace(',', '')), project[1], summary[:140], total_stars])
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
        if (news_start(now) <= dt <= now and not is_self_hosted_inference(title)
                and (CORE_INFRA.search(title) or MATCH.search(title))):
            item_url = 'https://news.ycombinator.com/item?id=' + str(int(hit['objectID']))
            rows.append([dt.astimezone(now.tzinfo).isoformat(timespec='minutes'), 'Show HN', title, item_url])
    return sorted(rows, reverse=True)[:5]


def hn_top(now):
    since = int(news_start(now).timestamp())
    url = f'https://hn.algolia.com/api/v1/search_by_date?tags=story&numericFilters=created_at_i>{since},points>=30&hitsPerPage=50'
    with urllib.request.urlopen(url, timeout=10) as res:
        hits = json.load(res)['hits']
    rows = []
    for hit in hits:
        title = ' '.join((hit.get('title') or '').split())[:135]
        dt = datetime.fromisoformat(hit['created_at'])
        if (news_start(now) <= dt <= now and not is_self_hosted_inference(title)
                and (CORE_INFRA.search(title) or MATCH.search(title))):
            item_url = hit.get('url') or ('https://news.ycombinator.com/item?id=' + str(int(hit['objectID'])))
            if isinstance(item_url, str) and item_url.startswith('https://'):
                rows.append([dt.astimezone(now.tzinfo).isoformat(timespec='minutes'), 'HN AI 热帖', title, item_url[:300]])
    return sorted(rows, reverse=True)[:6]


def hf_papers(now):
    url = 'https://huggingface.co/api/daily_papers?limit=100'
    req = urllib.request.Request(url, headers={'User-Agent': 'AgentDaily/1.0'})
    with urllib.request.urlopen(req, timeout=12) as res:
        entries = json.load(res)
    if not isinstance(entries, list):
        return []
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=PAPER_POOL_DAYS - 1)
    scored = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        paper = entry.get('paper') or {}
        stamp = entry.get('publishedAt') or paper.get('publishedAt') or ''
        try:
            dt = datetime.fromisoformat(stamp)
            if not dt.tzinfo or not start <= dt <= now:
                continue
        except (ValueError, TypeError):
            continue
        title = ' '.join((entry.get('title') or paper.get('title') or '').split())[:135]
        summary = ' '.join((entry.get('summary') or paper.get('summary') or '').split())[:360]
        combined = title + ' ' + summary
        if not title or is_self_hosted_inference(combined) or not CORE_INFRA.search(combined):
            continue
        pid = str(paper.get('id') or '').strip()
        if not re.fullmatch(r'\d{4}\.\d{4,6}', pid):
            continue
        upvotes = paper.get('upvotes') if type(paper.get('upvotes')) is int else 0
        comments = entry.get('numComments') if type(entry.get('numComments')) is int else 0
        github_repo = paper.get('githubRepo') or ''
        github_stars = paper.get('githubStars') if type(paper.get('githubStars')) is int else -1
        is_fresh = dt >= news_start(now)
        is_rsi = bool(RSI_OR_SOL_HARNESS.search(combined))
        scored.append((
            is_rsi,
            is_fresh,
            upvotes + 2 * comments + (10 if github_repo else 0),
            dt.isoformat(),
            dict(
                id=pid,
                date=dt.astimezone(now.tzinfo).date().isoformat(),
                title=title,
                url=f'https://huggingface.co/papers/{pid}',
                arxiv_url=f'https://arxiv.org/abs/{pid}',
                upvotes=upvotes,
                comments=comments,
                github_repo=github_repo,
                github_stars=github_stars,
                rsi_match=is_rsi,
                summary=summary[:240],
            ),
        ))
    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3]), reverse=True)
    return [row for _, _, _, _, row in scored[:20]]


def arxiv_rsi_papers(now):
    """Fetch recent arXiv papers targeting Harness-RSI, recursive self-improvement, and kernel agents."""
    query = (
        'all:"agent harness" OR all:"recursive self-improvement" OR all:"SOL-ExecBench"'
        ' OR all:"self-evolving agent" OR all:"kernel agent"'
    )
    params = urllib.parse.urlencode(dict(
        search_query=query,
        sortBy='submittedDate',
        sortOrder='descending',
        max_results=20,
    ))
    req = urllib.request.Request(
        'https://export.arxiv.org/api/query?' + params,
        headers={'User-Agent': 'AgentDaily/1.0'},
    )
    with urllib.request.urlopen(req, timeout=12) as res:
        raw = res.read(2500000)
    if b'<!ENTITY' in raw.upper():
        raise ValueError('entity')
    tree = ET.fromstring(re.sub(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]', b'', raw))
    start = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=PAPER_POOL_DAYS - 1)
    rows = []
    for entry in tree.findall('{*}entry'):
        raw_id = (entry.findtext('{*}id') or '').strip()
        match = re.search(r'(\d{4}\.\d{4,6})', raw_id)
        if not match:
            continue
        pid = match.group(1)
        stamp = (entry.findtext('{*}published') or '').strip()
        try:
            dt = datetime.fromisoformat(stamp)
            if not dt.tzinfo or not start <= dt <= now:
                continue
        except (ValueError, TypeError):
            continue
        title = ' '.join((entry.findtext('{*}title') or '').split())[:135]
        summary = ' '.join((entry.findtext('{*}summary') or '').split())[:360]
        combined = title + ' ' + summary
        if not title or is_self_hosted_inference(combined) or not (
            RSI_OR_SOL_HARNESS.search(combined) or CORE_INFRA.search(combined)
        ):
            continue
        rows.append(dict(
            id=pid,
            date=dt.astimezone(now.tzinfo).date().isoformat(),
            title=title,
            url=f'https://huggingface.co/papers/{pid}',
            arxiv_url=f'https://arxiv.org/abs/{pid}',
            upvotes=-1,
            comments=-1,
            github_repo='',
            github_stars=-1,
            rsi_match=bool(RSI_OR_SOL_HARNESS.search(combined)),
            summary=summary[:240],
        ))
    return rows[:15]


SOL_EXECBENCH_BASE = 'https://research.nvidia.com/benchmarks/sol-execbench'
SOL_EXECBENCH_STACK = 'v1.1'
SOL_EXECBENCH_GPU = 'B200'
SOL_EXECBENCH_SHORT = {
    'l1': 'L1',
    'l2': 'L2',
    'quant': 'Quant',
    'flashinfer-bench': 'FlashInfer',
}
SOL_EXECBENCH_DEFAULT_COLS = (
    (1, 'l1', 'L1', 94),
    (2, 'l2', 'L2', 82),
    (3, 'quant', 'Quant', 33),
    (4, 'flashinfer-bench', 'FlashInfer', 26),
)


def _fetch_json(url, timeout=12):
    req = urllib.request.Request(url, headers={'User-Agent': 'AgentDaily/1.0'})
    with urllib.request.urlopen(req, timeout=timeout) as res:
        return json.loads(res.read(2500000))


def sol_execbench_snapshot():
    """Fetch live NVIDIA SOL-ExecBench collection leaderboards and compute 235-kernel weighted Top 10."""
    cols = []
    try:
        col_resp = _fetch_json(f'{SOL_EXECBENCH_BASE}/api/collections', timeout=10)
        for c in (col_resp.get('data') or {}).get('collections') or []:
            cid = c.get('id')
            cname = str(c.get('name') or '')
            kcount = c.get('kernel_count')
            if type(cid) is int and type(kcount) is int and kcount > 0:
                label = SOL_EXECBENCH_SHORT.get(cname.lower(), str(c.get('title') or cname))
                cols.append((cid, cname, label, kcount))
    except Exception:
        pass
    if not cols:
        cols = list(SOL_EXECBENCH_DEFAULT_COLS)
    total_kernels = sum(k for _, _, _, k in cols)
    users = {}
    track_leaders = []
    loaded_cols = 0

    for cid, cname, label, kcount in cols:
        url = (
            f'{SOL_EXECBENCH_BASE}/api/leaderboard/collection/{cid}/{SOL_EXECBENCH_GPU}'
            f'?evaluation_stack_version={SOL_EXECBENCH_STACK}'
        )
        try:
            payload = _fetch_json(url, timeout=12)
        except Exception:
            continue
        rankings = (payload.get('data') or {}).get('rankings')
        if not isinstance(rankings, list):
            continue
        loaded_cols += 1
        leader_added = False
        for row in rankings:
            if not isinstance(row, dict) or row.get('is_reference'):
                continue
            uname = ' '.join(str(row.get('username') or '').split())
            score = row.get('sol_score')
            rk = row.get('rank')
            if not uname or not isinstance(score, (int, float)) or type(rk) is not int:
                continue
            solved = row.get('solved_count') if type(row.get('solved_count')) is int else 0
            speedup = row.get('avg_speedup') if isinstance(row.get('avg_speedup'), (int, float)) else 0.0
            submitted = str(row.get('submitted_at') or '')[:10]
            if not leader_added:
                track_leaders.append(dict(
                    track=label,
                    team=uname,
                    sol_score=round(float(score), 4),
                    avg_speedup=round(float(speedup), 2),
                    solved=solved,
                    total=kcount,
                    date=submitted,
                ))
                leader_added = True
            uid = row.get('user_id') if row.get('user_id') is not None else uname.casefold()
            entry = users.setdefault(uid, dict(user_id=row.get('user_id'), team=uname, tracks={}))
            entry['tracks'][label] = dict(
                rank=rk,
                sol_score=round(float(score), 4),
                avg_speedup=round(float(speedup), 2),
                solved=solved,
                total=kcount,
                date=submitted,
            )

    if loaded_cols == 0 or not users:
        raise ValueError('sol-execbench leaderboard unavailable')

    col_weights = {label: kcount for _, _, label, kcount in cols}
    col_order = [label for _, _, label, _ in cols]
    ranked = []
    for entry in users.values():
        tracks = entry['tracks']
        weighted = sum(tracks[lbl]['sol_score'] * col_weights[lbl] for lbl in tracks) / total_kernels
        solved_sum = sum(tracks[lbl]['solved'] for lbl in tracks)
        dates = [tracks[lbl]['date'] for lbl in tracks if tracks[lbl]['date']]
        latest = max(dates) if dates else ''
        parts = [
            f"{lbl} #{tracks[lbl]['rank']}({tracks[lbl]['sol_score']:.4f})"
            for lbl in col_order if lbl in tracks
        ]
        ranked.append(dict(
            team=entry['team'],
            sol_score=round(weighted, 4),
            solved=solved_sum,
            total=total_kernels,
            tracks_covered=len(tracks),
            track_summary=' · '.join(parts),
            latest_date=latest,
            tracks=tracks,
        ))
    ranked.sort(key=lambda x: (-x['sol_score'], -x['solved'], -x['tracks_covered'], x['team'].casefold()))
    top_teams = []
    for idx, row in enumerate(ranked[:10], 1):
        row['rank'] = idx
        top_teams.append(row)

    blog_posts = []
    try:
        blog_resp = _fetch_json(f'{SOL_EXECBENCH_BASE}/api/blog', timeout=8)
        for post in ((blog_resp.get('data') or {}).get('posts') or [])[:5]:
            if isinstance(post, dict) and post.get('title'):
                blog_posts.append(dict(
                    title=str(post['title'])[:120],
                    date=str(post.get('date') or '')[:10],
                    url=str(post.get('external_url') or f"{SOL_EXECBENCH_BASE}/blog/{post.get('slug', '')}"),
                    summary=str(post.get('summary') or '')[:200],
                ))
    except Exception:
        pass

    return dict(
        url=f'{SOL_EXECBENCH_BASE}/leaderboard',
        gpu=SOL_EXECBENCH_GPU,
        stack_version=SOL_EXECBENCH_STACK,
        total_kernels=total_kernels,
        collections=[dict(id=cid, label=label, kernels=kcount) for cid, _, label, kcount in cols],
        top_teams=top_teams,
        track_leaders=track_leaders,
        blog_posts=blog_posts,
    )


def projects(raw, *, rookie=False, extra_owners=()):
    rows = []
    trusted_owners = TRUSTED_WORKFLOW_OWNERS | {o.lower() for o in extra_owners}
    for repo in json.loads(raw)['items']:
        name = repo['full_name']
        desc = ' '.join((repo.get('description') or '').split())
        topics = repo.get('topics') or []
        stars = repo.get('stargazers_count', 0)
        if is_noise_repo(name, desc, topics, stars=stars, extra_owners=trusted_owners):
            continue
        spdx = (repo.get('license') or {}).get('spdx_id')
        if rookie and spdx not in VALID_LICENSES:
            continue
        text = ' '.join([name, desc, *topics])
        owner = name.split('/')[0].lower() if '/' in name else ''
        if not CORE_INFRA.search(text) and not CODING.search(text) and owner not in trusted_owners:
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
    # Prioritize primary engineering/research feeds before noisy forums, taking one per source first.
    counts, ranked, urls = {}, [], set()
    for row in sorted(rows, reverse=True):
        name, url = row[1], row[-1]
        if url in urls:
            continue
        urls.add(url)
        noisy = 1 if name in NOISY_FEEDS else 0
        ranked.append((counts.get(name, 0), noisy, row))
        counts[name] = counts.get(name, 0) + 1
    return [row for _, _, row in sorted(ranked, key=lambda item: (item[0], item[1]))[:limit]]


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


def extract_emerging_sources(candidates, growth, cfg):
    """Surface rising repos, GitHub owners, and independent sites outside the current watchlist."""
    known_repos = {r.lower() for r in cfg.get('releases', [])}
    known_owners = {g.lower() for g in cfg.get('web', {}).get('GitHub 作者与组织', [])}
    known_sites = {
        v.split('/')[0].lower().removeprefix('www.')
        for urls in cfg.get('web', {}).values() for v in urls if '.' in v
    }
    known_sites.update(
        (urllib.parse.urlsplit(u).hostname or '').lower().removeprefix('www.')
        for u in cfg.get('feeds', {}).values()
    )
    rising_repos, emerging_owners, emerging_sites = [], [], []
    seen_r, seen_o, seen_s = set(), set(), set()

    for period in ('daily', 'weekly'):
        for row in growth.get(period, []):
            if len(row) == 4:
                slug = row[1]
                low = slug.lower()
                owner = low.split('/', 1)[0]
                if low not in known_repos and low not in seen_r:
                    seen_r.add(low)
                    rising_repos.append(f'https://github.com/{slug}')
                if owner not in known_owners and owner not in seen_o and (row[0] >= 300 or row[3] >= 5000):
                    seen_o.add(owner)
                    emerging_owners.append(f'https://github.com/{slug.split("/", 1)[0]}')

    for key, hits in growth.items():
        if key in ('daily', 'weekly') or not isinstance(hits, list):
            continue
        for hit in hits[:8]:
            slug = hit.get('repo', '')
            if not slug:
                continue
            low = slug.lower()
            owner = low.split('/', 1)[0]
            if low not in known_repos and low not in seen_r and hit.get('total_stars', 0) >= 300:
                seen_r.add(low)
                rising_repos.append(f'https://github.com/{slug}')
            if owner not in known_owners and owner not in seen_o and hit.get('total_stars', 0) >= 1500:
                seen_o.add(owner)
                emerging_owners.append(f'https://github.com/{slug.split("/", 1)[0]}')

    for row in candidates:
        ident = source_pool.identify(row[-1])
        if ident and ident.startswith('site:'):
            domain = ident.split(':', 1)[1]
            if domain not in known_sites and domain not in seen_s:
                seen_s.add(domain)
                emerging_sites.append(f'https://{domain}')

    return dict(
        rising_repos=rising_repos[:10],
        emerging_owners=emerging_owners[:10],
        emerging_sites=emerging_sites[:8],
    )


WEEKLY_TRENDING_FEEDS = {
    'weekly': 'https://github.com/trending?since=weekly',
    'weekly_python': 'https://github.com/trending/python?since=weekly',
    'weekly_typescript': 'https://github.com/trending/typescript?since=weekly',
    'weekly_rust': 'https://github.com/trending/rust?since=weekly',
    'weekly_go': 'https://github.com/trending/go?since=weekly',
}


def merge_weekly_trending(results):
    """Merge multi-language GitHub weekly trending snapshots strictly by weekly star gain."""
    merged = {}
    for key, src_url in WEEKLY_TRENDING_FEEDS.items():
        rows = results.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if len(row) != 4 or row[0] <= 0:
                continue
            slug = row[1]
            norm = slug.casefold()
            entry = dict(repo=slug, gain=row[0], total_stars=row[3], summary=row[2], source_url=src_url)
            if norm not in merged or entry['gain'] > merged[norm]['gain']:
                merged[norm] = entry
    return sorted(merged.values(), key=lambda x: (-x['gain'], -x['total_stars'], x['repo']))[:25]


def collect(cfg, now, history=(), extra_owners=()):
    feeds = {**cfg['feeds'], **{repo: f'https://github.com/{repo}/releases.atom'
                              for repo in cfg['releases']}}
    feeds['daily'] = 'https://github.com/trending?since=daily'
    feeds.update(WEEKLY_TRENDING_FEEDS)
    feeds['HF Daily Papers'] = 'https://huggingface.co/api/daily_papers?limit=100'
    feeds['arXiv RSI Papers'] = 'https://export.arxiv.org/api/query'
    feeds['SOL-ExecBench'] = f'{SOL_EXECBENCH_BASE}/api/collections'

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
    has_gh_token = bool(github_token())

    def get(name):
        try:
            if name == 'HF Daily Papers':
                return name, hf_papers(now)
            if name == 'arXiv RSI Papers':
                return name, arxiv_rsi_papers(now)
            if name == 'SOL-ExecBench':
                return name, sol_execbench_snapshot()
            headers = github_headers() if name in searches else {'User-Agent': 'AgentDaily/1.0 RSS reader'}
            req = urllib.request.Request(feeds[name], headers=headers)
            if name in searches and not has_gh_token and len(searches) > 1:
                with search_lock:
                    time.sleep(2.2)
                    with urllib.request.urlopen(req, timeout=10) as res:
                        raw = res.read(2500000)
            else:
                with urllib.request.urlopen(req, timeout=10) as res:
                    raw = res.read(4000000 if '/' in name else 2500000)
            if name == 'daily' or name in WEEKLY_TRENDING_FEEDS:
                return name, trending(raw, 'daily' if name == 'daily' else 'weekly')
            if name in searches:
                return name, projects(raw, rookie=name.startswith(('新锐', '新秀')), extra_owners=extra_owners)
            return name, parse(raw, name, now)
        except Exception as exc:
            if name == 'Show HN':
                try:
                    return name, show_hn(now)
                except Exception:
                    pass
            if name in ('HN AI 热帖', 'Hacker News'):
                try:
                    return name, hn_top(now)
                except Exception:
                    pass
            return name, type(exc).__name__

    with cf.ThreadPoolExecutor(6) as pool:
        results = dict(pool.map(get, feeds))
    failures = {k: v for k, v in results.items() if isinstance(v, str)}
    weekly_pool = merge_weekly_trending(results)
    growth = {'daily': results.pop('daily')}
    raw_weekly = results.pop('weekly')
    for k in WEEKLY_TRENDING_FEEDS:
        if k != 'weekly':
            results.pop(k, None)
    if weekly_pool:
        growth['weekly'] = [[e['gain'], e['repo'], e['summary'], e['total_stars']] for e in weekly_pool[:15]]
    else:
        growth['weekly'] = raw_weekly
    growth['weekly_star_pool'] = weekly_pool
    papers_raw = results.pop('HF Daily Papers', [])
    arxiv_raw = results.pop('arXiv RSI Papers', [])
    merged_papers, seen_pids = [], set()
    for src_list in (papers_raw, arxiv_raw):
        if not isinstance(src_list, list):
            continue
        for p in src_list:
            if isinstance(p, dict) and p.get('id') and p['id'] not in seen_pids:
                seen_pids.add(p['id'])
                merged_papers.append(p)
    merged_papers.sort(
        key=lambda p: (bool(p.get('rsi_match')), p.get('date', ''), p.get('upvotes', -1)),
        reverse=True,
    )
    growth['paper_candidates'] = merged_papers[:25]
    sol_raw = results.pop('SOL-ExecBench', {})
    growth['sol_execbench_snapshot'] = sol_raw if isinstance(sol_raw, dict) else {}
    for name in searches:
        hits = results.pop(name)
        is_new = name.startswith(('新锐', '新秀'))
        if isinstance(hits, list):
            fresh = [h for h in hits if h['repo'].casefold() not in seen_repos]
            growth[name] = fresh[:60 if is_new else 15]
        else:
            growth[name] = []
    rows = [r for v in results.values() if isinstance(v, list) for r in v]
    article_sources = set(cfg['feeds'])
    # Reserve the candidate budget for articles; version feeds are discovery hints.
    articles = [row for row in rows if row[1] in article_sources]
    releases = [row for row in rows if row[1] not in article_sources]
    candidates = diverse(articles, 50) + diverse(releases, 10)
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
    if host == 'huggingface.co':
        return 'HF'
    return '论坛'


def _extract_arxiv_id(*urls):
    for url in urls:
        if not isinstance(url, str):
            continue
        match = re.search(r'(?:arxiv\.org/(?:abs|pdf)/|huggingface\.co/papers/)(\d{4}\.\d{4,6})', url, re.I)
        if match:
            return match.group(1)
    return ''


def enrich_popularity(items, repo_cache=None, paper_cache=None):
    """Verify public counters from GitHub, HN Algolia, Reddit JSON, and Hugging Face Papers."""
    cache = repo_cache or {}
    pcache = paper_cache or {}
    gh_limited = threading.Event()
    errors = []
    err_lock = threading.Lock()

    def record_err(msg):
        with err_lock:
            if msg not in errors:
                errors.append(msg)

    def fetch(url, headers=None, is_github=False):
        if is_github and gh_limited.is_set():
            return None
        req = urllib.request.Request(url, headers=headers or {'User-Agent': 'AgentDaily/1.0'})
        try:
            with urllib.request.urlopen(req, timeout=6) as res:
                return json.loads(res.read(1500000))
        except urllib.error.HTTPError as exc:
            if is_github and exc.code in (403, 429):
                gh_limited.set()
                record_err(f'github_api_http_{exc.code}')
            return None
        except (OSError, ValueError, http.client.HTTPException):
            return None

    def enrich_project(item):
        if item.get('section') == '飙升热项':
            return
        match = re.fullmatch(r'https://github\.com/([a-zA-Z0-9-]{1,39})/([a-zA-Z0-9._-]{1,100})/?', item.get('url', ''))
        if not match:
            return
        slug = f'{match.group(1)}/{match.group(2)}'.casefold()
        cached = cache.get(slug)
        if cached:
            if type(cached.get('total_stars')) is int and cached['total_stars'] >= 0:
                item['stars'] = cached['total_stars']
            if not item.get('created') and isinstance(cached.get('created'), str):
                try:
                    item['created'] = datetime.fromisoformat(cached['created']).date().isoformat()
                except ValueError:
                    pass
            return
        repo = fetch(f'https://api.github.com/repos/{match.group(1)}/{match.group(2)}', github_headers(), is_github=True)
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
            profile = fetch('https://api.github.com/users/' + login, github_headers(), is_github=True)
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

        # 3b. Hugging Face Papers upvote/comment verification for papers (arXiv / HF Papers URLs).
        arxiv_id = _extract_arxiv_id(item.get('url', ''), item.get('reference', ''), heat.get('discussion_url', ''))
        if arxiv_id:
            hf_info = pcache.get(arxiv_id)
            if hf_info is None:
                hf_raw = fetch(f'https://huggingface.co/api/papers/{arxiv_id}')
                if isinstance(hf_raw, dict):
                    hf_info = dict(
                        upvotes=hf_raw.get('upvotes') if type(hf_raw.get('upvotes')) is int else -1,
                        comments=-1,
                    )
            if isinstance(hf_info, dict):
                up = hf_info.get('upvotes', -1)
                cm = hf_info.get('comments', -1)
                if (type(up) is int and up >= 0) or (type(cm) is int and cm >= 0):
                    if _engagement(up, cm) > _engagement(heat['score'], heat['comments']) or (
                            heat['comments'] < 0 and heat['score'] < 0):
                        heat.update(
                            platform='HF',
                            score=up if type(up) is int and up >= 0 else -1,
                            comments=cm if type(cm) is int and cm >= 0 else -1,
                            discussion_url=f'https://huggingface.co/papers/{arxiv_id}',
                        )

        # 4. Discover HN discussion matching the article URL (including root domains & arXiv mirror).
        search_urls = []
        raw_url = (item.get('url') or '').rstrip('/')
        if re.fullmatch(r'https://[a-zA-Z0-9.-]+(?:/[^\s?#]{0,330})?', raw_url):
            search_urls.append(raw_url)
        if arxiv_id:
            for candidate_u in (f'https://arxiv.org/abs/{arxiv_id}', f'https://huggingface.co/papers/{arxiv_id}'):
                if candidate_u not in search_urls:
                    search_urls.append(candidate_u)
        for url in search_urls:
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
        if item.get('section') in ('RSI机制', 'RSI评测', '打榜实战', '编排', '调度', '底座'):
            enrich_news(item)
        elif item.get('section') in ('成熟底座', '飙升热项', '新锐工具'):
            enrich_project(item)

    with cf.ThreadPoolExecutor(4) as pool:
        list(pool.map(enrich, items))
    return errors


def research(now, history, state=None, retry_exclude=()):
    cfg = json.loads((ROOT / 'sources.json').read_text())
    pool = source_pool.plan(cfg, now.date(), state or ROOT / 'state')
    rows, failures, growth = collect(cfg, now, history, extra_owners=pool.get('dynamic_owners', ()))
    weekly_star_pool = growth.pop('weekly_star_pool', [])
    paper_candidates = growth.pop('paper_candidates', [])
    sol_snapshot = growth.pop('sol_execbench_snapshot', {})
    emerging = extract_emerging_sources(rows, growth, cfg)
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
        paper_candidates=paper_candidates,
        github_weekly_star_candidates=weekly_star_pool,
        sol_execbench_snapshot=sol_snapshot,
        emerging_sources=emerging,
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
    repo_cache = {}
    for hits in new_projects.values():
        if isinstance(hits, list):
            for hit in hits:
                if isinstance(hit, dict) and hit.get('repo'):
                    repo_cache[hit['repo'].casefold()] = hit
    paper_cache = {
        p['id']: dict(upvotes=p.get('upvotes', -1), comments=p.get('comments', -1))
        for p in paper_candidates if isinstance(p, dict) and p.get('id')
    }
    enrich_errors = enrich_popularity(report.get('items', []), repo_cache=repo_cache, paper_cache=paper_cache) or []
    report['observed_at'] = now.isoformat()
    report['source_pool'] = pool
    report['discoveries'] = source_pool.nominations(report.get('discoveries', []))
    report['feed_errors'] = failures
    if enrich_errors:
        report['enrich_errors'] = enrich_errors
    report['feed_total'] = len(cfg['feeds']) + len(cfg['releases']) + 4 + len(WEEKLY_TRENDING_FEEDS) + len(cfg.get('github_search', {}))
    report['new_projects'] = new_projects
    report['trending'] = growth
    report['weekly_star_pool'] = weekly_star_pool
    report['sol_execbench_snapshot'] = sol_snapshot
    report['candidate_count'] = len(rows)
    return report
