import io
import json
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import collect
import daily

NOW = datetime(2026, 12, 28, 9, tzinfo=daily.TZ)
DAY = NOW.date()


class TestDaily(unittest.TestCase):
    def setUp(self):
        self.first = dict(
            event='router-cascade-a',
            title='轻量路由模型实现多模型分层调度',
            source='Vercel',
            source_tier='官方一手',
            url='https://example.org/a',
            date=DAY.isoformat(),
            summary='按任务复杂度在轻量与旗舰模型间动态分流，降低简单子任务调用开销。',
            section='调度',
            domain='任务模型调度',
            stars=0,
            gain=0,
            period='',
            created='',
            opened_at='',
            kind='实践',
            level='架构',
            axis='省Token',
            evidence='官方实测',
            popularity=dict(
                platform='',
                score=-1,
                comments=-1,
                discussion_url='',
                official=False,
                followers=-1,
                author_url='',
            ),
            reference='',
            change='基于分类器路由请求到低成本模型并支持失败回退旗舰模型',
            impact='官方基准测得成本下降42%且通过率持平，长链路多轮稳定性待独立复现。',
            test='同任务集对比全旗舰调用与路由调度，比较总Token、端到端耗时与成功率。',
            technical_score=80,
            backfill=False,
        )
        self.items = [
            self.first,
            dict(
                self.first,
                event='compaction-b',
                title='高保真会话压缩保留早期约束',
                source='B',
                source_tier='知名作者',
                url='https://example.org/b',
                section='底座',
                domain='上下文与Token',
                level='思路',
                evidence='作者自测',
                technical_score=70,
            ),
        ]
        self.report = dict(coverage=['测试'], items=self.items, observed_at=NOW.isoformat())

    def add_items(self, scores):
        for n, score in enumerate(scores):
            self.items.append(dict(
                self.first,
                event=f'entry-{n}',
                source=f'origin-{n}',
                title=f'动态标题-{n}',
                section=('编排', '调度', '底座')[n % 3],
                technical_score=score,
                url=f'https://example.org/news/{n}',
            ))

    def add_projects(self):
        specs = [
            ('成熟底座', 15000, 0, '', '', ''),
            ('飙升热项', 4000, 400, 'weekly', '', 'https://github.com/trending?since=weekly'),
            ('新锐工具', 260, 260, '', NOW.isoformat(), 'https://github.com/team/tool2/blob/main/LICENSE'),
        ]
        for n, (section, stars, gain, period, opened_at, ref) in enumerate(specs):
            self.items.append(dict(
                self.first,
                kind='工具',
                level='项目',
                section=section,
                domain='多Agent编排',
                technical_score=90 - n,
                event=f'proj-{n}',
                title=f'Agent 底座工具-{n}',
                source=f'team/tool{n}',
                url=f'https://github.com/team/tool{n}',
                stars=stars,
                created=DAY.isoformat(),
                opened_at=opened_at,
                gain=gain,
                period=period,
                reference=ref,
            ))

    def heat(self, comments, followers, official=False, score=-1, platform='HN'):
        return dict(
            platform=platform,
            score=score,
            comments=comments,
            discussion_url='https://news.ycombinator.com/item?id=999' if comments >= 0 or score >= 0 else '',
            followers=followers,
            official=official,
            author_url='https://github.com/exampleorg' if followers >= 0 or official else '',
        )

    def pick(self, history=()):
        return daily.select(self.report, DAY, history)

    def test_feed(self):
        raw = b'<rss><channel><item><title>Multi-agent model routing</title><pubDate>Mon, 28 Dec 2026 00:01:00 GMT</pubDate><link>https://example.com/new</link></item></channel></rss>'
        self.assertEqual(len(collect.parse(raw, 'HN', NOW)), 1)
        self.assertEqual(len(collect.parse(raw, 'HN', NOW + timedelta(days=6))), 1)
        self.assertEqual(collect.parse(raw, 'HN', NOW + timedelta(days=7)), [])
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>v2</title><published>2026-12-28T00:01:00Z</published><link href="https://example.org/v2"/></entry></feed>'
        self.assertEqual(collect.parse(atom, 'a/b', NOW)[0][-1], 'https://example.org/v2')
        self.assertEqual(collect.parse(atom, 'a/b', NOW + timedelta(days=3)), [])

    def test_dedupe(self):
        self.items.append(dict(self.first, event='other', title='another', url=self.first['url'] + '?utm_source=X'))
        self.assertEqual(len(self.pick()), 2)
        self.assertEqual(len(self.pick([[self.first['url']]])), 1)

    def test_stale(self):
        self.first['date'] = '2026-11-28'
        self.items[1]['date'] = '2026-12-29'
        self.assertEqual(self.pick(), [])

    def test_bad_link(self):
        self.first['url'] = 'https://open.feishu.cn/open-apis/bot/v2/hook/fake'
        self.items[1]['url'] = 'javascript:void(0)'
        self.assertEqual(self.pick(), [])

    def test_paper(self):
        self.first.update(kind='论文', source_tier='论文复现', reference='https://example.org/test', evidence='独立实测')
        self.assertEqual(len(self.pick()), 2)
        for n in range(2):
            self.items.append(dict(
                self.items[1],
                event='test' + str(n),
                title='动态' + str(n),
                source='src-' + str(n),
                url='https://example.com/' + str(n),
            ))
        self.add_projects()
        picked = self.pick()
        self.assertEqual(len(picked), 7)
        self.assertEqual(picked[3]['kind'], '论文')
        self.first['reference'] = ''
        self.assertEqual(len(self.pick()), 6)

    def test_no_search(self):
        self.report['coverage'] = []
        with self.assertRaises(RuntimeError):
            self.pick()

    def test_signature(self):
        body = json.loads(daily.payload('abc', 'example', 1700000000))
        self.assertEqual(body['sign'], 'IDYtqgwsyU5irwQ/8nvd4ncBjc/KPCpVGkxbLfWDsyg=')

    @patch('daily.config', return_value={'FEISHU_WEBHOOK': 'https://example.com/fake'})
    @patch('daily.urllib.request.build_opener')
    def test_response(self, opener, cfg):
        opener.return_value.open.side_effect = [io.BytesIO(b'{"code":19024}'), io.BytesIO(b'{"code":0}')]
        with self.assertRaises(RuntimeError):
            daily.post('test')
        daily.post('test')

    def test_publish(self):
        self.add_items([90, 60])
        self.add_projects()
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily, 'STATE', Path(tmp)), patch('daily.post') as post, redirect_stdout(io.StringIO()):
            daily.archive(self.report, DAY, [])
            post.side_effect = RuntimeError('failed')
            with self.assertRaises(RuntimeError):
                daily.run('send', NOW)
            self.assertEqual(daily.history(DAY + timedelta(days=1)), [])
            post.side_effect = None
            daily.run('send', NOW)
            daily.run('send', NOW)
            self.assertEqual(post.call_count, 2)
            self.assertEqual(len(daily.history(DAY + timedelta(days=1))), 7)
            with self.assertRaises(RuntimeError):
                daily.run('send', NOW + timedelta(days=1))

    def test_trending_filters_noise_and_prioritizes_infra(self):
        page = (
            b'<article class="Box-row"><h2><a href="/org/awesome-agent">org/awesome-agent</a></h2>'
            b'<p>Curated list of prompts</p><a href="/org/awesome-agent/stargazers">50,000</a><span>900 stars today</span></article>'
            b'<article class="Box-row"><h2><a href="/gwevans/skills">gwevans/skills</a></h2>'
            b'<p>Skills for coding agents deslop UI</p><a href="/gwevans/skills/stargazers">900</a><span>400 stars today</span></article>'
            b'<article class="Box-row"><h2><a href="/org/router">org/router</a></h2>'
            b'<p>Fast LLM router and multi-agent orchestration gateway</p><a href="/org/router/stargazers">4,000</a><span>350 stars today</span></article>'
        )
        rows = collect.trending(page, 'daily')
        self.assertEqual([r[1] for r in rows], ['org/router'])
        self.assertEqual(rows[0][0], 350)
        with self.assertRaises(ValueError):
            collect.trending(page, 'weekly')

    @patch('collect.enrich_popularity', return_value=None)
    @patch('collect.collect', return_value=([], {'test': 'timeout'}, {'daily': [], 'weekly': []}))
    def test_pipeline(self, feeds, enrich):
        from types import SimpleNamespace

        def execute(cmd, **kw):
            self.assertNotIn('FEISHU_WEBHOOK', kw['env'])
            self.assertNotIn('GITHUB_TOKEN', kw['env'])
            self.assertNotIn('secret-example', kw['input'])
            self.assertIn('live', cmd)
            payload_data = json.loads(kw['input'].splitlines()[-1])
            self.assertEqual(payload_data['start'], '2026-12-22T00:00:00+08:00')
            self.assertIn('新锐', payload_data['new_projects'])
            Path(cmd[cmd.index('-o') + 1]).write_text(json.dumps(self.report))
            return SimpleNamespace(returncode=0)

        with patch.dict('os.environ', {'FEISHU_WEBHOOK': 'secret-example', 'GITHUB_TOKEN': 'ghp_secret'}), patch('collect.subprocess.run', execute):
            with tempfile.TemporaryDirectory() as tmp:
                report = collect.research(NOW, [], Path(tmp))
            self.assertGreater(report['feed_total'], 0)
            self.assertEqual(report['feed_errors'], {'test': 'timeout'})
            self.assertNotIn('采集通道', daily.render(report, DAY))

    def test_editorial_scope_and_noise_project_rejection(self):
        patch_note = dict(
            self.first,
            event='project-patch',
            title='OpenClaw 修复切换模型后上下文丢失的问题',
            url='https://example.org/update',
            level='架构',
        )
        issue_item = dict(
            self.first,
            event='issue-case',
            title='压缩耗时异常排查',
            url='https://github.com/openai/codex/issues/71371',
            level='思路',
        )
        noise_proj = dict(
            self.first,
            kind='工具',
            level='项目',
            section='成熟底座',
            event='awesome-pack',
            title='awesome-prompts 技能集合',
            source='org/awesome-prompts',
            url='https://github.com/org/awesome-prompts',
            stars=5000,
        )
        self.items[:0] = [patch_note, issue_item, noise_proj]
        self.assertEqual([i['event'] for i in self.pick()], ['router-cascade-a', 'compaction-b'])

    def test_project_search_filters_noassertion_and_noise(self):
        good = dict(
            full_name='team/router',
            description='Multi-agent LLM router for token optimization',
            created_at='2026-12-20T00:00:00Z',
            stargazers_count=85,
            topics=['llm-routing'],
            license={'spdx_id': 'MIT'},
        )
        orca = dict(
            full_name='stablyai/orca',
            description='Orca lets you run a fleet of bots with your own subscription (e.g. Claude Code, Grok, Codex). Available on desktop, mobile and remote runtime.',
            created_at='2026-03-17T00:00:00Z',
            stargazers_count=210000,
            topics=['ai-agents', 'orchestration', 'swarm', 'worktrees'],
            license={'spdx_id': 'MIT'},
        )
        spam = dict(good, full_name='bot/fake-agent', license={'spdx_id': 'NOASSERTION'})
        skill = dict(good, full_name='dev/skills', description='Skills for coding agents', topics=[])
        raw = json.dumps(dict(items=[good, spam, skill]))
        self.assertEqual([r['repo'] for r in collect.projects(raw, rookie=True)], ['team/router'])
        raw_mature = json.dumps(dict(items=[orca, skill]))
        self.assertEqual([r['repo'] for r in collect.projects(raw_mature, rookie=False)], ['stablyai/orca'])

    def test_trending_keeps_high_star_viral_surge_above_small_percentage_blip(self):
        page = (
            b'<article class="Box-row"><h2><a href="/small/agent-tool">small/agent-tool</a></h2>'
            b'<p>Multi-agent orchestration CLI</p><a href="/small/agent-tool/stargazers">200</a><span>40 stars today</span></article>'
            b'<article class="Box-row"><h2><a href="/stablyai/orca">stablyai/orca</a></h2>'
            b'<p>Run a fleet of bots (Claude Code, Codex) on desktop and remote runtime</p>'
            b'<a href="/stablyai/orca/stargazers">210,000</a><span>1,500 stars today</span></article>'
        )
        rows = collect.trending(page, 'daily')
        self.assertEqual([r[1] for r in rows], ['stablyai/orca', 'small/agent-tool'])

    def test_collect_skips_recently_sent_repos_before_slicing(self):
        cfg = {
            'feeds': {},
            'releases': [],
            'github_search': {'高星Agent热仓': 'topic:ai-agents stars:>=5000'},
        }
        items = [
            dict(
                full_name=f'org/repo{n}',
                description='Multi-agent orchestration runtime',
                created_at='2026-01-01T00:00:00Z',
                stargazers_count=50000 - n * 100,
                topics=['ai-agents', 'orchestration'],
                license={'spdx_id': 'MIT'},
            )
            for n in range(20)
        ]

        def fake_open(req, timeout=10):
            url = req.full_url if hasattr(req, 'full_url') else req
            if 'trending' in url:
                return io.BytesIO(b'stars today stars this week')
            return io.BytesIO(json.dumps(dict(items=items)).encode())

        history = [['ev0', 't0', 'https://github.com/org/repo0'], ['ev1', 't1', 'https://github.com/org/repo1']]
        with patch('collect.urllib.request.urlopen', side_effect=fake_open):
            _, _, growth = collect.collect(cfg, NOW, history)
        repos = [r['repo'] for r in growth['高星Agent热仓']]
        self.assertEqual(len(repos), 15)
        self.assertNotIn('org/repo0', repos)
        self.assertNotIn('org/repo1', repos)
        self.assertEqual(repos[0], 'org/repo2')

    def test_public_counters_hn_reddit_and_github(self):
        self.first['popularity'] = dict(
            platform='',
            score=-1,
            comments=-1,
            discussion_url='',
            official=True,
            followers=-1,
            author_url='https://github.com/org',
        )
        reddit_item = dict(
            self.items[1],
            popularity=dict(
                platform='',
                score=-1,
                comments=-1,
                discussion_url='https://www.reddit.com/r/LocalLLaMA/comments/abc123/router_bench',
                official=False,
                followers=-1,
                author_url='',
            ),
        )
        profile = dict(login='org', followers=24070)
        hn_results = dict(hits=[
            dict(url='https://www.example.org/a/', objectID='22', points=180, num_comments=64),
        ])
        reddit_json = [{'data': {'children': [{'data': {'score': 142, 'num_comments': 39}}]}}]
        hn_empty = dict(hits=[])

        def fake_open(req, timeout=6):
            url = req.full_url if hasattr(req, 'full_url') else req
            if 'api.github.com/users/org' in url:
                return io.BytesIO(json.dumps(profile).encode())
            if 'hn.algolia.com' in url and 'example.org%2Fa' in url:
                return io.BytesIO(json.dumps(hn_results).encode())
            if 'reddit.com' in url:
                return io.BytesIO(json.dumps(reddit_json).encode())
            return io.BytesIO(json.dumps(hn_empty).encode())

        with patch('collect.urllib.request.urlopen', side_effect=fake_open):
            collect.enrich_popularity([self.first, reddit_item])

        h1 = self.first['popularity']
        self.assertEqual((h1['followers'], h1['platform'], h1['score'], h1['comments']), (24070, 'HN', 180, 64))
        self.assertEqual(h1['discussion_url'], 'https://news.ycombinator.com/item?id=22')

        h2 = reddit_item['popularity']
        self.assertEqual((h2['platform'], h2['score'], h2['comments']), ('Reddit', 142, 39))

    def test_percentiles_and_official_bonus(self):
        self.first.update(technical_score=80, popularity=self.heat(40, 20000, official=True, score=120))
        self.items[1].update(technical_score=80, popularity=self.heat(10, 500, official=False, score=20))
        picked = self.pick()
        self.assertEqual(picked[0]['event'], 'router-cascade-a')
        # 0.80*80 + 12*(1.0) + 5*(1.0) + 3 = 84.0
        self.assertEqual(picked[0]['importance'], 84.0)
        # 0.80*80 + 12*(0.0) + 5*(0.0) + 0 = 64.0
        self.assertEqual(picked[1]['importance'], 64.0)

    def test_project_slot_allocation_prefers_one_mature_two_rising(self):
        self.add_items([90, 88])
        self.add_projects()
        # With 4 high-score projects (>=75), flexible quota 3-6 keeps all 4 (2 mature + 2 rising).
        self.items.append(dict(
            self.items[-3],
            event='proj-mature-2',
            title='第二成熟底座',
            source='team/mature2',
            url='https://github.com/team/mature2',
            technical_score=99,
        ))
        picked = self.pick()
        daily.require_complete(picked)
        hot = [i for i in picked if i['section'] in daily.HOT]
        self.assertEqual(len(hot), 4)
        self.assertEqual(sum(1 for i in hot if i['section'] == '成熟底座'), 2)
        self.assertEqual(sum(1 for i in hot if i['section'] in daily.RISING), 2)
        self.assertEqual(hot[0]['event'], 'proj-mature-2')

    def test_flexible_range_3_to_6_projects_and_4_to_8_news_with_three_axes(self):
        # Build 7 projects (6 high-score + 1 low-score) and 10 news items where only the last two cover 降耗时/提质量.
        self.items.clear()
        proj_specs = [
            ('成熟底座', '省Token', 95, 20000, 0, '', '', ''),
            ('成熟底座', '省Token', 92, 18000, 0, '', '', ''),
            ('飙升热项', '降耗时', 91, 5000, 500, 'weekly', '', 'https://github.com/trending?since=weekly'),
            ('飙升热项', '省Token', 88, 4000, 420, 'weekly', '', 'https://github.com/trending?since=weekly'),
            ('新锐工具', '提质量', 85, 300, 300, '', NOW.isoformat(), 'https://github.com/t/p4/blob/main/LICENSE'),
            ('成熟底座', '省Token', 82, 12000, 0, '', '', ''),
            ('成熟底座', '省Token', 60, 10000, 0, '', '', ''),
        ]
        for n, (sec, ax, score, stars, gain, period, opened_at, ref) in enumerate(proj_specs):
            self.items.append(dict(
                self.first,
                kind='工具', level='项目', section=sec, axis=ax, technical_score=score,
                event=f'p-{n}', title=f'底座项目-{n}', source=f'org/p{n}', url=f'https://github.com/org/p{n}',
                stars=stars, gain=gain, period=period, created=DAY.isoformat(), opened_at=opened_at, reference=ref,
            ))
        for n in range(8):
            self.items.append(dict(
                self.first,
                event=f'tok-news-{n}', source=f'src-{n}', title=f'省Token动态-{n}',
                url=f'https://example.org/tok/{n}', axis='省Token', technical_score=95 - n,
            ))
        self.items.append(dict(
            self.first,
            event='lat-news', source='src-lat', title='降耗时推理调度动态',
            url='https://example.org/lat', axis='降耗时', technical_score=80,
        ))
        self.items.append(dict(
            self.first,
            event='qual-news', source='src-qual', title='提质量验证闭环动态',
            url='https://example.org/qual', axis='提质量', technical_score=79,
        ))
        picked = self.pick()
        daily.require_complete(picked)
        hot = [i for i in picked if i['section'] in daily.HOT]
        news = [i for i in picked if i['section'] in daily.INFRA]
        self.assertEqual(len(hot), 6)
        self.assertEqual(len(news), 8)
        self.assertEqual({i['axis'] for i in hot} & set(daily.CORE_AXES), set(daily.CORE_AXES))
        self.assertEqual({i['axis'] for i in news} & set(daily.CORE_AXES), set(daily.CORE_AXES))
        self.assertIn('lat-news', [i['event'] for i in news])
        self.assertIn('qual-news', [i['event'] for i in news])
        self.assertNotIn('p-6', [i['event'] for i in hot])

    def test_extra_slots_do_not_pad_with_low_score_or_unneeded_backfill(self):
        self.add_items([90, 88])
        self.add_projects()
        # Add a low-score fresh news (<75) and an unneeded backfill news.
        self.items.append(dict(self.first, event='low-fresh', source='low', title='低分动态',
                               url='https://example.org/low', technical_score=60))
        self.items.append(dict(self.first, event='old-bf', source='old', title='旧补选',
                               url='https://example.org/old', date='2026-12-10', technical_score=95))
        picked = self.pick()
        daily.require_complete(picked)
        news = [i for i in picked if i['section'] in daily.INFRA]
        self.assertEqual(len(news), 4)
        self.assertNotIn('low-fresh', [i['event'] for i in news])
        self.assertNotIn('old-bf', [i['event'] for i in news])

    def test_rookie_uses_30_day_window_and_min_stars(self):
        self.add_projects()
        rookie = self.items[-1]
        rookie.update(created='2026-12-02', opened_at=(NOW - timedelta(days=25)).isoformat(), stars=45, gain=45)
        self.assertTrue(daily.rookie_valid(rookie, self.report, DAY))
        rookie['stars'] = 10
        self.assertFalse(daily.rookie_valid(rookie, self.report, DAY))
        rookie.update(stars=45, opened_at=(NOW - timedelta(days=31)).isoformat())
        self.assertFalse(daily.rookie_valid(rookie, self.report, DAY))

    def test_rookie_quality_beats_raw_star_gain(self):
        self.add_items([90, 88])
        self.add_projects()
        # Add a second rising project with higher technical score than the rookie, and push rookie below floor (70).
        self.items.append(dict(
            self.items[-2],
            event='proj-rising-top',
            title='高分飙升底座',
            source='team/risingtop',
            url='https://github.com/team/risingtop',
            technical_score=96,
            stars=3000,
            gain=320,
        ))
        # Give rookie huge stars but below extra floor (70) and same axis (省Token).
        self.items[-2].update(stars=950, gain=950, technical_score=70)
        picked = self.pick()
        daily.require_complete(picked)
        hot = [i for i in picked if i['section'] in daily.HOT]
        self.assertEqual(len(hot), 3)
        self.assertIn('proj-rising-top', [i['event'] for i in hot])
        self.assertNotIn('proj-2', [i['event'] for i in hot])

    def test_markdown_card_shows_source_heat_credibility_and_impact(self):
        self.first['popularity'] = self.heat(64, 33033, official=True, score=182, platform='HN')
        self.add_items([92, 87])
        self.add_projects()
        self.report['items'] = self.pick()
        text = daily.render(self.report, DAY)
        body = json.loads(daily.payload(text))
        self.assertEqual(body['msg_type'], 'interactive')
        self.assertEqual(body['card']['schema'], '2.0')
        self.assertIn('Agent 底座与编排技术日报', body['card']['header']['title']['content'])
        self.assertIn('关注点命中', text)
        self.assertIn('开源底座与热门项目 · 3', text)
        self.assertIn('编排、调度与底座动态 · 4', text)
        self.assertIn('【省Token · 调度】', text)
        self.assertIn('依据：官方基准测得成本下降42%', text)
        self.assertIn('官方一手', text)
        self.assertIn('★★☆ 官方实测', text)
        self.assertIn('[HN 182赞/64评](https://news.ycombinator.com/item?id=999)', text)
        self.assertIn('[GitHub 33.0k关注](https://github.com/exampleorg)', text)
        self.assertIn('暂无公开讨论热度', text)
        self.assertNotIn(self.first['test'], text)

    def test_markdown_safety_and_summary_limit(self):
        self.first.update(title='<at id=all></at> [fake](x)', url='https://example.org/a(b)')
        text = daily.render(self.report, DAY)
        self.assertNotIn('<at', text)
        self.assertNotIn('[fake]', text)
        self.assertIn('a%28b%29', text)
        self.first['summary'] = '字' * 86
        self.assertEqual(len(self.pick()), 1)
        with self.assertRaises(RuntimeError):
            daily.render(self.report, DAY)

    def test_rookie_pool_30_days(self):
        hits = [
            dict(repo='org/a', total_stars=30, created=NOW.isoformat()),
            dict(repo='Org/A', total_stars=45, created=NOW.isoformat()),
            dict(repo='org/b', total_stars=500, created=(NOW - timedelta(days=20)).isoformat()),
            dict(repo='org/c', total_stars=900, created=(NOW - timedelta(days=35)).isoformat()),
        ]
        self.assertEqual([x['total_stars'] for x in collect.rookie_pool(hits, NOW)], [500, 45])

    def test_show_hn_fallback(self):
        hits = [
            {'title': 'Show HN: Multi-agent router gateway', 'objectID': '123', 'created_at': '2026-12-28T00:00:00Z'},
            {'title': 'Agent sandbox', 'objectID': '124', 'created_at': '2026-12-21T00:00:00Z'},
        ]
        with patch('collect.urllib.request.urlopen', return_value=io.BytesIO(json.dumps(dict(hits=hits)).encode())):
            rows = collect.show_hn(NOW)
        self.assertEqual([r[-1] for r in rows], ['https://news.ycombinator.com/item?id=123'])

    def test_meituan_date(self):
        raw = b'<rss><channel><item><title>Agent routing</title><link>https://tech.meituan.com/2026/12/27/test.html</link></item></channel></rss>'
        self.assertEqual(collect.parse(raw, '美团技术团队', NOW)[0][0], '2026-12-27T00:00+08:00')
        self.assertEqual(collect.parse(raw, '美团技术团队', NOW + timedelta(days=6)), [])
        self.assertEqual(collect.parse(raw, 'other', NOW), [])

    def test_backfill_and_retry_recomputes_full_pool(self):
        self.add_items([91, 85, 1, 2])
        for i, n in zip(self.items, [30, 20, 40, 50, 10, 60]):
            i['popularity'] = self.heat(n, -1)
        self.add_projects()
        reports = [
            dict(coverage=['a'], items=self.items[:5]),
            dict(coverage=['b'], items=self.items[5:], observed_at=NOW.isoformat()),
        ]
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily, 'STATE', Path(tmp)), redirect_stdout(io.StringIO()):
            with patch('daily.research', side_effect=reports) as search:
                with self.assertRaises(RuntimeError):
                    daily.run('prepare', NOW)
                daily.run('prepare', NOW)
                self.assertEqual(len(search.call_args.kwargs['retry_exclude']), 5)
                final = json.loads((Path(tmp) / f'{DAY}.json').read_text())
                self.assertEqual(final['popularity_pool']['comments'], [10, 20, 30, 40, 50, 60])
                item = next(i for i in final['items'] if i['event'] == 'router-cascade-a')
                self.assertEqual(item['popularity']['discussion_points'], 4.8)
                self.assertEqual(item['importance'], 68.8)
