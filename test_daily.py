import json
from datetime import datetime,timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import io
from contextlib import redirect_stdout
import daily
import collect

NOW=datetime(2026,12,28,9,tzinfo=daily.TZ)
DAY=NOW.date()

class TestDaily(unittest.TestCase):
    def setUp(self):
        self.first=dict(event='project-a',title='按需读取代码',source='A',url='https://example.org/a',
                        date=DAY.isoformat(),summary='只读取相关页面，减少重复输入。',section='底座',coding_task='代码检索',stars=0,gain=0,period='',created='',kind='工具',level='架构',axis='Token',evidence='功能发布',
                        reference='',change='分块索引',impact='减少输入',test='对比全文输入',importance=80,backfill=False)
        self.items=[self.first,dict(self.first,event='method-b',title='压缩会话',source='B',
                                   url='https://example.org/b',level='思路',importance=70)]
        self.report=dict(coverage=['测试'],items=self.items)

    def add_items(self, scores):
        for n, score in enumerate(scores):
            self.items.append(dict(self.first,event=f'entry-{n}',source=f'origin-{n}',title=f'title-{n}',
                                   importance=score,url=f'https://example.org/news/{n}'))

    def add_projects(self):
        for n,section in enumerate(['高星','新秀','高增长']):
            self.items.append(dict(self.first,kind='工具',level='项目',section=section,importance=90-n,
                event=f'proj-{n}',title=f'tool-{n}',source=f'team/tool{n}',url=f'https://github.com/team/tool{n}',
                stars=1500,created=DAY.isoformat(),gain=100 if n==2 else 0,period='weekly' if n==2 else '',
                reference='https://github.com/trending?since=weekly' if n==2 else ''))

    def pick(self,history=()):
        return daily.select(self.report,DAY,history)

    def test_feed(self):
        raw=b'<rss><channel><item><title>Agent routing</title><pubDate>Mon, 28 Dec 2026 00:01:00 GMT</pubDate><link>https://example.com/new</link></item></channel></rss>'
        self.assertEqual(len(collect.parse(raw,'HN',NOW)),1)
        self.assertEqual(collect.parse(raw,'HN',NOW+timedelta(days=3)),[])
        atom=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>v2</title><published>2026-12-28T00:01:00Z</published><link href="https://example.org/v2"/></entry></feed>'
        self.assertEqual(collect.parse(atom,'a/b',NOW)[0][-1],'https://example.org/v2')

    def test_dedupe(self):
        self.items.append(dict(self.first,event='other',title='another',url=self.first['url']+'?utm_source=X'))
        self.assertEqual(len(self.pick()),2)
        self.assertEqual(len(self.pick([[self.first['url']]])),1)

    def test_stale(self):
        self.first['date']='2026-11-28'
        self.items[1]['date']='2026-12-29'
        self.assertEqual(self.pick(),[])

    def test_bad_link(self):
        self.first['url']='https://open.feishu.cn/open-apis/bot/v2/hook/fake'
        self.items[1]['url']='javascript:void(0)'
        self.assertEqual(self.pick(),[])

    def test_paper(self):
        self.first.update(kind='论文',reference='https://example.org/test',evidence='独立实测')
        self.assertEqual(len(self.pick()),2)
        for n in range(2):
            self.items.append(dict(self.items[1],event='test'+str(n),title=str(n),source=str(n),url='https://example.com/'+str(n)))
        self.add_projects()
        self.assertEqual(len(self.pick()),7)
        self.assertEqual(self.pick()[3]['kind'],'论文')
        self.first['reference']=''
        self.assertEqual(len(self.pick()),6)

    def test_no_search(self):
        self.report['coverage']=[]
        with self.assertRaises(RuntimeError):
            self.pick()

    def test_signature(self):
        body=json.loads(daily.payload('abc','example',1700000000))
        self.assertEqual(body['sign'],'IDYtqgwsyU5irwQ/8nvd4ncBjc/KPCpVGkxbLfWDsyg=')

    @patch('daily.config',return_value={'FEISHU_WEBHOOK':'https://example.com/fake'})
    @patch('daily.urllib.request.build_opener')
    def test_response(self,opener,cfg):
        opener.return_value.open.side_effect=[io.BytesIO(b'{"code":19024}'),io.BytesIO(b'{"code":0}')]
        with self.assertRaises(RuntimeError):
            daily.post('test')
        daily.post('test')

    def test_publish(self):
        self.add_items([90,60])
        self.add_projects()
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily,'STATE',Path(tmp)), patch('daily.post') as post, redirect_stdout(io.StringIO()):
            daily.archive(self.report,DAY,[])
            post.side_effect=RuntimeError('failed')
            with self.assertRaises(RuntimeError):
                daily.run('send',NOW)
            self.assertEqual(daily.history(DAY+timedelta(days=1)),[])
            post.side_effect=None
            daily.run('send',NOW)
            daily.run('send',NOW)
            self.assertEqual(post.call_count,2)
            self.assertEqual(len(daily.history(DAY+timedelta(days=1))),7)
            with self.assertRaises(RuntimeError):
                daily.run('send',NOW+timedelta(days=1))

    def test_trending(self):
        page=b'<article class="Box-row"><h2><a href="/org/tool">org/tool</a></h2><p>Agent context</p><a>42,000</a><span>1,076 stars today</span></article>'
        self.assertEqual(collect.trending(page,'daily')[0][:2],[1076,'org/tool'])
        with self.assertRaises(ValueError):
            collect.trending(page,'weekly')

    @patch('collect.collect', return_value=([],{'test':'timeout'},{'daily':[],'weekly':[]}))
    def test_pipeline(self,feeds):
        from types import SimpleNamespace
        def execute(cmd,**kw):
            self.assertNotIn('FEISHU_WEBHOOK',kw['env'])
            self.assertNotIn('secret-example',kw['input'])
            self.assertIn('live',cmd)
            Path(cmd[cmd.index('-o')+1]).write_text(json.dumps(self.report))
            return SimpleNamespace(returncode=0)
        with patch.dict('os.environ',{'FEISHU_WEBHOOK':'secret-example'}), patch('collect.subprocess.run',execute):
            with tempfile.TemporaryDirectory() as tmp:
                report=collect.research(NOW,[],Path(tmp))
            total=report['feed_total']
            self.assertGreater(total,0)
            self.assertEqual(report['feed_errors'],{'test':'timeout'})
            self.assertNotIn('采集通道',daily.render(report,DAY))

    def test_editorial_scope(self):
        patch_note=dict(self.first,event='project-patch',title='OpenClaw 修复切换模型后上下文丢失的问题',
                        url='https://example.org/update',level='架构')
        latency=dict(self.first,event='audio-latency',title='压缩只用约 0.2 秒，首条回复却等了 85 秒以上',
                     url='https://github.com/openai/codex/issues/71371',level='思路')
        self.items[:0]=[patch_note,latency]
        self.assertEqual([i['level'] for i in self.pick()],['架构','思路'])
        self.first.update(level='架构',title='自动修复代码的生成、验证与回滚架构')
        self.assertEqual(len(self.pick()),2)
        self.first.update(url='https://github.com/org/project/releases/tag/v1')
        self.assertEqual(len(self.pick()),1)

    def test_meituan_date(self):
        raw=b'<rss><channel><item><title>Agent routing</title><link>https://tech.meituan.com/2026/12/27/test.html</link></item></channel></rss>'
        self.assertEqual(collect.parse(raw,'美团技术团队',NOW)[0][0],'2026-12-27T00:00+08:00')
        self.assertEqual(collect.parse(raw,'美团技术团队',NOW+timedelta(days=2)),[])
        self.assertEqual(collect.parse(raw,'other',NOW),[])

    def test_source_balance(self):
        rows=[['4','A','one','u1'],['3','B','duplicate','u1'],
              ['2','A','two','u2'],['1','C','three','u3']]
        self.assertEqual(collect.diverse(rows,2),[rows[0],rows[3]])

    def test_project_search(self):
        sample=dict(full_name='team/name',description='agent tool',created_at='2026-12-28',
                    stargazers_count=15,topics=['context-engineering'])
        raw=json.dumps(dict(items=[sample,dict(sample,topics=[])]))
        self.assertEqual(collect.projects(raw),[dict(repo='team/name',total_stars=15,
                                                       created='2026-12-28',summary='agent tool')])

    def test_show_hn_fallback(self):
        hits=[{'title':'Show HN: Agent sandbox','objectID':'123','created_at':'2026-12-28T00:00:00Z'},
              {'title':'Agent sandbox','objectID':'124','created_at':'2026-12-21T00:00:00Z'}]
        with patch('collect.urllib.request.urlopen', return_value=io.BytesIO(json.dumps(dict(hits=hits)).encode())):
            rows=collect.show_hn(NOW)
        self.assertEqual([r[-1] for r in rows],['https://news.ycombinator.com/item?id=123'])

    def test_rank_before_cutoff(self):
        self.add_items([55,93,89,50,96,92,86])
        self.assertEqual([i['importance'] for i in self.pick()],[96,93,92,89])
        self.items.reverse()
        self.assertEqual([i['importance'] for i in self.pick()],[96,93,92,89])

    def test_backfill(self):
        self.add_items([90,86,99])
        self.items[-1]['date']='2026-12-16'
        self.assertNotIn(99,[i['importance'] for i in self.pick()])
        self.items[-2]['backfill']=True
        self.assertEqual(self.pick()[1]['importance'],86)
        self.items.pop(-2)
        self.add_projects()
        picked=self.pick()
        daily.require_complete(picked)
        self.assertTrue(picked[3]['backfill'])
        self.assertIn('近期补选',daily.render(dict(items=picked),DAY))

    def test_retry_and_send_guard(self):
        self.add_items([91,61])
        self.add_projects()
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily,'STATE',Path(tmp)), patch('daily.post') as post, redirect_stdout(io.StringIO()):
            reports=[dict(coverage=['a'],items=self.items[:4]),dict(coverage=['b'],items=self.items[4:])]
            with patch('daily.research',side_effect=reports) as search:
                with self.assertRaises(RuntimeError):
                    daily.run('prepare',NOW)
                target=Path(tmp)/f'{DAY}.json'
                self.assertFalse(target.exists())
                daily.run('prepare',NOW)
                self.assertEqual(len(search.call_args.kwargs['retry_exclude']),4)
                final=json.loads(target.read_text())
                daily.require_complete(final['items'])
                self.assertFalse((Path(tmp)/f'{DAY}.pending').exists())
                final['items'].reverse()
                target.write_text(json.dumps(final))
                with self.assertRaises(RuntimeError):
                    daily.run('send',NOW)
                final['items'].pop()
                target.write_text(json.dumps(final))
                with self.assertRaises(RuntimeError):
                    daily.run('send',NOW)
                post.assert_not_called()

    def test_markdown_card(self):
        self.add_items([92,87])
        self.add_projects()
        self.report['items']=self.pick()
        text=daily.render(self.report,DAY)
        body=json.loads(daily.payload(text))
        self.assertEqual(body['msg_type'],'interactive')
        self.assertEqual(body['card']['schema'],'2.0')
        blocks=body['card']['body']['elements']
        self.assertEqual(len(blocks),9)
        self.assertTrue(all(b['tag']=='markdown' for b in blocks))
        self.assertIn('GitHub 热点项目 · 3',blocks[0]['content'])
        self.assertIn('编排与底座动态 · 4',blocks[4]['content'])
        self.assertIn('**1. title-0**',blocks[5]['content'])
        self.assertIn('周增 100 ★，约 +7.1%',text)
        self.assertIn('[A](https://example.org/a)',text)
        self.assertIn(self.first['summary'],text)
        self.assertNotIn('试验建议',text)
        self.assertNotIn(self.first['test'],text)

    def test_markdown_safety_and_summary_limit(self):
        self.first.update(title='<at id=all></at> [fake](x)',url='https://example.org/a(b)')
        text=daily.render(self.report,DAY)
        self.assertNotIn('<at',text)
        self.assertNotIn('[fake]',text)
        self.assertIn('a%28b%29',text)
        self.first['summary']='字'*53
        self.assertEqual(len(self.pick()),1)
        with self.assertRaises(RuntimeError):
            daily.render(self.report,DAY)

    def test_quota_cannot_be_filled_by_wrong_section(self):
        self.add_items([99,98,97,96,95])
        self.assertEqual(len(self.pick()),4)
        with self.assertRaises(RuntimeError):
            daily.require_complete(self.pick())
        self.add_projects()
        self.items[-1]['stars']=100
        self.assertEqual(len(self.pick()),6)
        with self.assertRaises(RuntimeError):
            daily.require_complete(self.pick())

    def test_project_evidence(self):
        self.add_projects()
        self.items[2]['stars']=999
        self.items[3]['created']='2026-11-01'
        self.items[4]['reference']=''
        self.assertEqual(len(self.pick()),2)

    def test_repo_conflict_and_substitute(self):
        self.add_items([50,55])
        self.add_projects()
        self.first['url']='https://github.com/team/tool0/blob/main/design.md'
        self.items.append(dict(self.items[-3],url='https://github.com/team/alternative',
                               event='extra-hot',title='other project',importance=50))
        result=self.pick()
        daily.require_complete(result)
        self.assertIn('extra-hot',[x['event'] for x in result])
        self.assertNotIn('proj-0',[x['event'] for x in result])

    def test_growth_metric(self):
        raw=b'<article><h2><a href="/org/tool">org/tool</a></h2><p>Coding agent</p><a href="/org/tool/stargazers"><svg></svg>1,100</a><span>100 stars today</span></article>'
        row=collect.trending(raw,'daily')[0]
        self.assertEqual(row,[100,'org/tool','Coding agent',1100])
        self.assertEqual(daily.growth_rate(dict(gain=row[0],stars=row[3])),10)

    def test_same_snapshot(self):
        self.add_projects()
        self.report['trending']={'weekly':[[1054,'team/tool2','coding agent',8694]]}
        item=next(i for i in self.pick() if i['section']=='高增长')
        self.assertEqual(item['stars'],8694)
        self.assertIn('13.8%',daily.signal(item))
        self.assertIn('[佐证](https://vgpu.sh/)',daily.markdown_link('佐证',daily.link('https://vgpu.sh/')))
