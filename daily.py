#!/usr/bin/env python3
import argparse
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
    return urllib.parse.urlunsplit(('https',u.hostname,u.path.rstrip('/'),urllib.parse.urlencode(query),''))


def select(report, day, history):
    if not report.get('coverage'):
        raise RuntimeError("未完成实时检索，停止生成")
    spec = json.loads((ROOT/'schema.json').read_text())['properties']['items']['items']['properties']
    seen = {v.casefold() for row in history for v in row}
    picked, papers = [], []
    groups = {}
    for item in report['items']:
        if not isinstance(item,dict) or not all(isinstance(item.get(k),str) for k in spec):
            continue
        if any('enum' in s and item[k] not in s['enum'] for k,s in spec.items()):
            continue
        try:
            age = (day-date.fromisoformat(item['date'])).days
        except ValueError:
            continue
        if not 0 <= age <= 2 or not re.fullmatch('[a-zA-Z0-9._-]{3,120}',item['event']):
            continue
        i = {k:clean(item[k],n) for k,n in [('source',40),('title',60),('impact',130),('test',90),('change',110)]}
        i.update({k:item[k] for k in ('date','axis','kind','evidence','event')})
        i['url'] = link(item['url'])
        if not all(i.values()):
            continue
        i['reference'] = link(item['reference'])
        keys = {i[k].casefold() for k in ('event','url','title')}
        if seen & keys or groups.get(i['source'],0) >= 2:
            continue
        if i['kind']=='论文':
            if not i['reference'] or i['reference']==i['url'] or i['evidence']!='独立实测':
                continue
            papers.append(i)
        else:
            picked.append(i)
        seen.update(keys)
        groups[i['source']] = groups.get(i['source'],0)+1
    if len(picked)>=4 and papers:
        return picked[:5]+papers[:1]
    return picked[:6]


def render(report, day):
    items = report['items']
    lines = [f"Agent 技术日报 · {day}  |  {len(items)} 条"]
    if not items:
        lines.append("今日已检索的来源中，暂无值得优先验证的新进展。")
    for idx, i in enumerate(items,1):
        lines.extend(['',f"{idx}. 【{i['axis']}】{i['title']}",
                      f"{i['date']} · {i['source']} · {i['evidence']}",
                      i['change'], i['impact'], '试验建议  '+i['test'],i['url']])
        if i['reference']:
            lines.append(i['reference'])
    if report.get('feed_total'):
        n = report['feed_total']
        lines.extend(['',f"采集通道可读 {n-len(report['feed_errors'])}/{n} · 另含公开网页检索"])
    if report.get('gaps'):
        lines.append("覆盖限制  "+clean('；'.join(report['gaps']),160))
    return '\n'.join(lines)


def payload(message, secret='', timestamp=None):
    body = {'msg_type':'text','content':{'text':message}}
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
    if sent.exists():
        print("今日已推送，跳过")
        return
    if mode=='prepare':
        prev=history(day)
        report=research(now,prev[:36])
        archive(report,day,prev)
        print(render(report,day))
        return
    if not target.exists():
        raise RuntimeError("今日采集未完成，拒绝发送旧稿")
    report=json.loads(target.read_text())
    message=render(report,day)
    if mode=='preview':
        print(message)
        return
    post(message)
    save(sent,json.dumps([[i['event'],i['title'],i['url']] for i in report['items']],ensure_ascii=False))
    print("飞书已确认接收")


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['prepare','preview','send','check'])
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
