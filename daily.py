#!/usr/bin/env python3
import argparse
from collections import Counter
from itertools import combinations
import base64
from datetime import date, datetime, timedelta
import fcntl
import hmac
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo
from collect import ROOT, research
import source_pool

TZ = ZoneInfo("Asia/Shanghai")
STATE = ROOT/'state'
HOOK = r'https://open\.feishu\.cn/open-apis/bot/v2/hook/[a-zA-Z0-9_-]{16,100}'


def config():
    data = {}
    path = ROOT/'.env'
    if path.exists():
        if path.stat().st_mode & 0o077:
            raise RuntimeError("请执行 chmod 600 .env")
        for line in path.read_text().splitlines():
            k, _, v = line.partition('=')
            if k in ('FEISHU_WEBHOOK', 'FEISHU_SECRET'):
                data[k] = v.strip()
    data.update({k:v for k,v in os.environ.items() if k in ('FEISHU_WEBHOOK','FEISHU_SECRET')})
    if not re.fullmatch(HOOK, data.get('FEISHU_WEBHOOK','')):
        raise RuntimeError("请检查 .env 中的 FEISHU_WEBHOOK")
    return data


def clean(text, limit):
    if not isinstance(text, str) or re.search(r'https?://|<at|@all|open\.feishu|[\u202a-\u202e]', text, re.I):
        return ''
    return ' '.join(text.split())[:limit]


def link(value):
    if not isinstance(value,str) or not re.fullmatch(r'https://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/[^\s<>]{0,330}',value):
        return ''
    u = urllib.parse.urlsplit(value)
    if u.hostname in ('open.feishu.cn', 'localhost') or '/bot/v2/hook/' in value:
        return ''
    query = [(k,v) for k,v in urllib.parse.parse_qsl(u.query) if not k.lower().startswith(('utm_', 'fbclid','gclid'))]
    return urllib.parse.urlunsplit(('https',u.hostname,u.path.rstrip('/') or '/',urllib.parse.urlencode(query),''))


def eligible_topic(item):
    # Release notes and tickets can help discovery, but cannot stand in for a design.
    url = urllib.parse.urlsplit(item['url'])
    if url.hostname in ('github.com', 'www.github.com') and re.match(
            r'^/[^/]+/[^/]+/(issues|pull|releases|commit|compare)(/|$)', url.path, re.I):
        return False
    if re.search(r'修复了|修复.{0,28}(问题|异常|错误|崩溃|丢失|故障|漏洞|缺陷)|故障报告|异常排查|兼容性补丁|版本更新|\b(?:bugfix|hotfix|fixes|patch notes|release notes)\b',
                 item['title'], re.I):
        return False
    return not re.search(r'本次修复|修复了|修正了|解决了.{0,18}(崩溃|报错|异常)|\b(?:fixed a bug|hotfix)\b',
                         item['change'], re.I)


PROJECTS = 3
NEWS = 4
SIZE = PROJECTS + NEWS
HOT = {'高星', '高增长', '新秀'}
INFRA = {'编排', '底座'}


def rank(item):
    return (-item['importance'], -date.fromisoformat(item['date']).toordinal(), item['event'])


def keys(item):
    result = {item[k].casefold() for k in ('event','url','title')}
    for url in (item['url'],item.get('reference','')):
        ident = source_pool.identify(url)
        if ident and ident.startswith('repo:'):
            result.add(ident)
    return result


def use_snapshot(i, report, day):
    # A changing repository counter is not a valid base for a different snapshot.
    if i['section']!='高增长' or i['period'] not in ('daily','weekly'):
        return
    rows=report.get('trending',{}).get(i['period'])
    if not isinstance(rows,list):
        return
    for row in rows:
        if len(row)==4 and i['url'].casefold()=='https://github.com/'+row[1].casefold() and row[3]>0:
            i.update(stars=row[3],gain=row[0],date=day.isoformat(),backfill=False,
                     reference='https://github.com/trending?since='+i['period'])
            return


def project_valid(i, day):
    if i['level']!='项目' or i['kind']!='工具' or i['stars']<2:
        return False
    if not re.fullmatch(r'https://github\.com/[\w-]+/[\w.-]+', i['url'], re.ASCII):
        return False
    if not (source_pool.identify(i['url']) or '').startswith('repo:'):
        return False
    if i['section']=='高增长':
        if i['period'] not in ('daily','weekly') or not i['reference'] or i['reference']==i['url']:
            return False
        if not 0 < i['gain'] < i['stars']:
            return False
        return growth_rate(i) >= (1 if i['period']=='daily' else 5)
    if i['section']=='高星':
        return i['stars']>=1000
    try:
        return 0 <= (day-date.fromisoformat(i['created'])).days < 30
    except ValueError:
        return False


def growth_rate(i):
    return 100*i['gain']/(i['stars']-i['gain'])


def select(report, day, history):
    if not report.get('coverage'):
        raise RuntimeError("未完成实时检索，停止生成")
    spec = json.loads((ROOT/'schema.json').read_text())['properties']['items']['items']['properties']
    seen = {v.casefold() for row in history for v in row}
    projects, news = [], []
    for item in report['items']:
        if not isinstance(item,dict) or not all(isinstance(item.get(k),str) for k,s in spec.items() if s["type"]=="string"):
            continue
        if any('enum' in s and item[k] not in s['enum'] for k,s in spec.items()):
            continue
        if any(type(item.get(k)) is not int or item[k]<0 for k in ('stars','gain','importance')):
            continue
        try:
            age = (day-date.fromisoformat(item['date'])).days
        except ValueError:
            continue
        if not 1 <= item['importance'] <= 100 or type(item.get('backfill')) is not bool:
            continue
        if not 0 <= age < 30 or not re.fullmatch('[a-zA-Z0-9._-]{3,120}',item['event']):
            continue
        i = {k:clean(item[k],n) for k,n in [('source',145),('title',60),('impact',130),('test',90),('change',110),('summary',53)]}
        i['url'] = link(item['url'])
        if not all(i.values()) or len(i['summary'])>52 or not eligible_topic(i):
            continue
        i.update({k:item[k] for k in ('date','axis','kind','evidence','event','level','section','coding_task',
                                      'stars','gain','period','created','importance')})
        i['reference'] = link(item['reference'])
        i['backfill'] = item['backfill'] or age>2
        if seen & keys(i):
            continue
        if i['section'] in HOT:
            use_snapshot(i,report,day)
            if project_valid(i,day):
                i['source']=i['url'].removeprefix('https://github.com/')
                projects.append(i)
        elif i['level'] in ('架构','思路'):
            if i['kind']=='论文' and (i['backfill'] or not i['reference'] or
                    i['reference']==i['url'] or i['evidence']!='独立实测'):
                continue
            news.append(i)

    def priority(i):
        age = (day-date.fromisoformat(i['date'])).days
        return (0 if not i['backfill'] else 1 if age<7 else 2, *rank(i))

    # Try alternative project sets when an overlapping repository would block the news quota.
    projects.sort(key=priority)
    news.sort(key=priority)
    best, quality = [], ()
    for count in range(min(PROJECTS,len(projects)), -1, -1):
        if count+NEWS<len(best):
            break
        for group in combinations(projects,count):
            used=set()
            for i in group:
                if used & keys(i):
                    break
                used.update(keys(i))
            else:
                articles=[]
                sources=Counter()
                for i in news:
                    name=i['source'].casefold()
                    if sources[name]>=2 or used & keys(i):
                        continue
                    if i['kind']=='论文' and any(j['kind']=='论文' for j in articles):
                        continue
                    articles.append(i)
                    sources[name]+=1
                    used.update(keys(i))
                    if len(articles)==NEWS:
                        break
                choice=sorted(group,key=rank)+sorted(articles,key=rank)
                score=(len(choice),count,len({i['section'] for i in group}),
                       -sum(priority(i)[0] for i in choice),sum(i['importance'] for i in choice))
                if score>quality:
                    best,quality=choice,score
    return best


def require_complete(items):
    hot = [i for i in items if i.get('section') in HOT]
    news = [i for i in items if i.get('section') in INFRA]
    if len(hot)!=PROJECTS or len(news)!=NEWS:
        raise RuntimeError(f"热点项目 {len(hot)}/3，编排与底座 {len(news)}/4，停止发布")
    if items!=sorted(hot,key=rank)+sorted(news,key=rank):
        raise RuntimeError("日报未按栏目和重要性排序，停止发布")
    used=set()
    for item in items:
        if used & keys(item):
            raise RuntimeError('重复项目或事件，停止发布')
        used.update(keys(item))


def signal(i):
    if i['section']=='高增长':
        period='日' if i['period']=='daily' else '周'
        return f"高增长 · {period}增 {i['gain']:,} ★，约 +{growth_rate(i):.1f}%"
    if i['section']=='新秀':
        return f"新秀 · {i['stars']:,} ★ · {i['created'][5:]} 创建"
    return f"高星 · {i['stars']:,} ★"


def plain(value):
    # Keep formatting, links and mentions under the renderer's control.
    return ' '.join(value.split()).translate(str.maketrans({
        '<':'＜', '>':'＞', '[':'［', ']':'］', '*':'＊', '`':'｀',
        '\\':'＼', '|':'｜', '~':'～', '@':'＠', '#':'＃'
    }))


def markdown_link(label, url):
    safe = link(url)
    if not safe:
        return plain(label)
    safe = urllib.parse.quote(safe, safe=':/?&=+%,-._~')
    return f'[{plain(label)}]({safe})'


def render(report, day):
    items = report['items']
    edition = plain(report.get('edition',''))
    title = ' · '.join(filter(None, ('Coding Agent 技术日报',edition,str(day))))
    blocks = ['# '+title]
    for sections, heading in ((HOT,'GitHub 热点项目'),(INFRA,'编排与底座动态')):
        group = [i for i in report['items'] if i['section'] in sections]
        if group:
            blocks.append(f'**{heading} · {len(group)}**')
        for idx,i in enumerate(group,1):
            summary = i['summary']
            if not summary.strip() or len(summary)>52:
                raise RuntimeError('摘要应为 1 至 52 字的完整短句')
            source = markdown_link(i['source'],i['url'])
            if i['section'] in HOT:
                label = signal(i)
                if i['section']=='高增长':
                    label = markdown_link(label,i['reference'])
            else:
                label = f"{i['section']} · {plain(i['evidence'])}"
                if i.get('reference'):
                    source += ' · ' + markdown_link('佐证',i['reference'])
            tag = ' · 近期补选' if i.get('backfill') else ''
            blocks.append(f"**{idx}. {plain(i['title'])}**<br>\n"
                          f"{plain(summary)}<br>\n"
                          f"{source} · {label} · {i['date'][5:]}{tag}")
    return '\n\n'.join(blocks)


def payload(message, secret='', timestamp=None):
    title, _, content = message.partition('\n\n')
    elements = [{'tag':'markdown','content':chunk.replace('<br>\n','\n')}
                for chunk in content.split('\n\n') if chunk]
    card = {'schema':'2.0','config':{'update_multi':True},
            'header':{'template':'blue','title':{'tag':'plain_text','content':title.removeprefix('# ')}},
            'body':{'elements':elements}}
    body = {'msg_type':'interactive','card':card}
    if secret:
        stamp = str(timestamp or int(time.time()))
        sig = hmac.digest((stamp+'\n'+secret).encode(),b'','sha256')
        body.update(timestamp=stamp,sign=base64.b64encode(sig).decode())
    raw = json.dumps(body,ensure_ascii=False).encode()
    if len(raw)>19000:
        raise RuntimeError("日报超过消息大小限制")
    return raw


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def post(message):
    cfg = config()
    raw = payload(message,cfg.get('FEISHU_SECRET'))
    req = urllib.request.Request(cfg['FEISHU_WEBHOOK'],data=raw,headers={'Content-Type':'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect).open(req,timeout=20) as res:
            result = json.load(res)
    except Exception as exc:
        raise RuntimeError('飞书请求结果不明，先查群消息再决定是否重试：'+type(exc).__name__) from None
    code = result.get('code',result.get('StatusCode'))
    if str(code)!='0':
        raise RuntimeError('飞书拒绝，错误码 '+(str(code) if str(code).isdigit() else '未知'))


def save(path, data):
    temp = path.with_suffix(path.suffix+'.tmp')
    temp.write_text(data)
    temp.replace(path)


def archive(report, day, history):
    report['items'] = select(report,day,history)
    if len(report['items'])<SIZE:
        save(STATE/f'{day}.pending',json.dumps(report['items'],ensure_ascii=False))
    require_complete(report['items'])
    save(STATE/f'{day}.md', render(report,day)+'\n')
    save(STATE/f'{day}.json', json.dumps(report,ensure_ascii=False,indent=2))


def history(day):
    rows=[]
    for ago in range(1,31):
        d = day-timedelta(days=ago)
        marker=STATE/f'{d}.sent'
        if marker.exists():
            rows.extend(json.loads(marker.read_text()))
    return rows


def run(mode, now):
    day = now.date()
    target = STATE/f'{day}.json'
    sent = STATE/f'{day}.sent'
    if mode=='sources':
        pool=source_pool.plan(json.loads((ROOT/'sources.json').read_text()),day,STATE)
        print(json.dumps(pool,ensure_ascii=False,indent=2))
        return
    if sent.exists():
        print("今日已推送，跳过")
        return
    if mode=='prepare':
        prev=history(day)
        # Keep valid candidates if a scheduled retry is needed.
        pending=STATE/f'{day}.pending'
        retained=json.loads(pending.read_text()) if pending.exists() else []
        exclude=[[i['event'],i['title'],i['url'],i.get('section','')] for i in retained]
        report=research(now,prev[:36],STATE,retry_exclude=exclude)
        report['items'].extend(retained)
        archive(report,day,prev)
        pending.unlink(missing_ok=True)
        print(render(report,day))
        return
    if not target.exists():
        raise RuntimeError("今日采集未完成，拒绝发送旧稿")
    report=json.loads(target.read_text())
    message=render(report,day)
    if mode=='preview':
        print(message)
        return
    require_complete(report['items'])
    post(message)
    save(sent,json.dumps([[i['event'],i['title'],i['url']] for i in report['items']],ensure_ascii=False))
    print("飞书已确认接收")


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['prepare','preview','send','check','sources'])
    mode=parser.parse_args().mode
    if mode=='check':
        config()
        print("飞书配置格式正确，未发送")
        return
    STATE.mkdir(exist_ok=True)
    with (STATE/'lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        run(mode,datetime.now(TZ))


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        msg=str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__
        print(msg,file=sys.stderr)
        sys.exit(1)
