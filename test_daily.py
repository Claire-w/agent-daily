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
            axes=['省Token'],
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
                kind='实践',
                event=f'entry-{n}',
                source=f'origin-{n}',
                title=f'动态标题-{n}',
                section=('编排', '调度', '底座')[n % 3],
                technical_score=score,
                url=f'https://example.org/news/{n}',
            ))

    def add_papers(self, count=4, base_score=86):
        for n in range(count):
            self.items.append(dict(
                self.first,
                kind='论文',
                source_tier='官方一手',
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
                event=f'paper-{n}',
                source=f'lab-{n}',
                title=f'多Agent编排论文-{n}',
                summary=f'提出跨代理交接压缩机制以提升协作体验；近期在 HF Papers 获 {50 + n * 10} 赞并引发围绕泛化边界的讨论。',
                section=('编排', '调度', '底座')[n % 3],
                axis='综合',
                axes=['省Token', '优体验'],
                technical_score=base_score - n,
                url=f'https://huggingface.co/papers/2612.4100{n}',
                reference=f'https://github.com/lab-{n}/code',
            ))

    def add_projects(self):
        specs = [
            ('成熟底座', 15000, 0, '', '', 'https://github.com/team/tool0/releases/tag/v2.0'),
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
        self.add_items([85, 84, 83])
        self.add_papers(3, base_score=88)
        self.add_projects()
        picked = self.pick()
        daily.require_complete(picked)
        papers = [i for i in picked if i['kind'] == '论文']
        eng = [i for i in picked if i['section'] in daily.INFRA and i['kind'] != '论文']
        self.assertEqual(len(papers), 4)
        self.assertEqual(len(eng), 4)
        self.assertEqual(len(picked), 11)
        # Non-empirical paper (功能发布) is rejected.
        self.first['evidence'] = '功能发布'
        self.assertEqual(len([i for i in self.pick() if i['kind'] == '论文']), 3)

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
        self.add_papers(4)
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
            self.assertEqual(len(daily.history(DAY + timedelta(days=1))), 11)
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
        self.first.update(technical_score=80, evidence='官方实测', popularity=self.heat(40, 20000, official=True, score=120))
        self.items[1].update(technical_score=80, evidence='作者自测', popularity=self.heat(10, 500, official=False, score=20))
        picked = self.pick()
        self.assertEqual(picked[0]['event'], 'router-cascade-a')
        self.assertGreater(picked[0]['importance'], picked[1]['importance'])
        # High-score official empirical Chinese/unlisted post beats lower-score HN post.
        self.first.update(
            technical_score=87,
            evidence='官方实测',
            popularity=self.heat(-1, 935, official=True, score=-1),
        )
        self.items[1].update(
            technical_score=84,
            evidence='作者自测',
            popularity=self.heat(118, -1, official=False, score=116),
        )
        picked = self.pick()
        self.assertEqual(picked[0]['event'], 'router-cascade-a')
        self.assertGreater(picked[0]['popularity']['author_points'], 1.0)
        self.assertGreater(picked[0]['importance'], picked[1]['importance'])

    def test_project_slot_allocation_prefers_one_mature_two_rising(self):
        self.add_items([90, 88])
        self.add_papers(4)
        self.add_projects()
        # With 4 high-score projects (>=80), flexible quota 3-4 keeps all 4 (2 mature + 2 rising).
        self.items.append(dict(
            self.items[-3],
            event='proj-mature-2',
            title='第二成熟底座',
            source='team/mature2',
            url='https://github.com/team/mature2',
            reference='https://github.com/team/mature2/releases/tag/v1.5',
            technical_score=99,
        ))
        picked = self.pick()
        daily.require_complete(picked)
        hot = [i for i in picked if i['section'] in daily.HOT]
        self.assertEqual(len(hot), 4)
        self.assertEqual(sum(1 for i in hot if i['section'] == '成熟底座'), 2)
        self.assertEqual(sum(1 for i in hot if i['section'] in daily.RISING), 2)
        self.assertEqual(hot[0]['event'], 'proj-mature-2')

    def test_flexible_range_3_to_4_projects_and_4_news_plus_4_papers_with_axes(self):
        # Build 5 projects (4 high-score + 1 low-score), 6 eng news, and 5 papers.
        self.items.clear()
        proj_specs = [
            ('成熟底座', '省Token', 95, 20000, 0, '', '', 'https://github.com/org/p0/releases/tag/v2.0'),
            ('成熟底座', '省Token', 92, 18000, 0, '', '', 'https://github.com/org/p1/releases/tag/v2.0'),
            ('飙升热项', '降耗时', 91, 5000, 500, 'weekly', '', 'https://github.com/trending?since=weekly'),
            ('新锐工具', '提质量', 85, 300, 300, '', NOW.isoformat(), 'https://github.com/t/p3/blob/main/LICENSE'),
            ('成熟底座', '省Token', 60, 10000, 0, '', '', 'https://github.com/org/p4/releases/tag/v1.0'),
        ]
        for n, (sec, ax, score, stars, gain, period, opened_at, ref) in enumerate(proj_specs):
            self.items.append(dict(
                self.first,
                kind='工具', level='项目', section=sec, axis=ax, axes=[ax], technical_score=score,
                event=f'p-{n}', title=f'底座项目-{n}', source=f'org/p{n}', url=f'https://github.com/org/p{n}',
                stars=stars, gain=gain, period=period, created=DAY.isoformat(), opened_at=opened_at, reference=ref,
            ))
        for n in range(4):
            self.items.append(dict(
                self.first,
                event=f'tok-news-{n}', source=f'src-{n}', title=f'省Token动态-{n}',
                url=f'https://example.org/tok/{n}', axis='省Token', axes=['省Token'], technical_score=95 - n,
            ))
        self.items.append(dict(
            self.first,
            event='lat-news', source='src-lat', title='降耗时并发调度动态',
            url='https://example.org/lat', axis='降耗时', axes=['降耗时'], technical_score=80,
        ))
        self.items.append(dict(
            self.first,
            event='qual-news', source='src-qual', title='提质量验证闭环动态',
            url='https://example.org/qual', axis='提质量', axes=['提质量'], technical_score=79,
        ))
        self.add_papers(5, base_score=90)
        picked = self.pick()
        daily.require_complete(picked)
        hot = [i for i in picked if i['section'] in daily.HOT]
        eng = [i for i in picked if i['section'] in daily.INFRA and i['kind'] != '论文']
        papers = [i for i in picked if i['section'] in daily.INFRA and i['kind'] == '论文']
        self.assertEqual(len(hot), 4)
        self.assertEqual(len(eng), 4)
        self.assertEqual(len(papers), 4)
        self.assertTrue({'省Token', '降耗时', '提质量'} <= {a for i in hot for a in daily.item_axes(i)})
        self.assertTrue({'省Token', '降耗时', '提质量'} <= {a for i in eng for a in daily.item_axes(i)})
        self.assertIn('lat-news', [i['event'] for i in eng])
        self.assertIn('qual-news', [i['event'] for i in eng])
        self.assertNotIn('p-4', [i['event'] for i in hot])

    def test_axis_seed_respects_floor_and_mature_requires_reference(self):
        self.add_items([90, 88])
        self.add_projects()
        # A low-score (72 < AXIS_SEED_FLOOR=76) item cannot sneak in just to fill a missing axis.
        self.items.append(dict(
            self.first,
            event='low-axis-sneak', source='vgpu', title='边缘图形库',
            url='https://example.org/vgpu', axis='提质量', technical_score=72, evidence='功能发布',
        ))
        # A mature project without recent progress reference is rejected.
        self.items.append(dict(
            self.items[-3],
            event='stale-mature', source='org/stale', url='https://github.com/org/stale',
            reference='', technical_score=95,
        ))
        picked = self.pick()
        events = [i['event'] for i in picked]
        self.assertNotIn('low-axis-sneak', events)
        self.assertNotIn('stale-mature', events)

    def test_coding_agent_cap_preserves_general_infra_majority(self):
        self.items.clear()
        for n in range(5):
            self.items.append(dict(
                self.first,
                kind='工具', level='项目', section='飙升热项' if n < 3 else '成熟底座',
                domain='Coding Agent' if n < 3 else '任务模型调度',
                technical_score=95 - n, event=f'cp-{n}', title=f'项目-{n}',
                source=f'org/cp{n}', url=f'https://github.com/org/cp{n}',
                stars=5000, gain=400 if n < 3 else 0, period='weekly' if n < 3 else '',
                created=DAY.isoformat(), opened_at='',
                reference='https://github.com/trending?since=weekly' if n < 3 else f'https://github.com/org/cp{n}/releases/tag/v1',
            ))
        for n in range(6):
            self.items.append(dict(
                self.first,
                event=f'cn-{n}', source=f's-{n}', title=f'动态-{n}',
                url=f'https://example.org/cn/{n}',
                domain='Coding Agent' if n < 3 else '多Agent编排',
                technical_score=92 - n,
            ))
        picked = self.pick()
        self.assertLessEqual(sum(1 for i in picked if i['domain'] == 'Coding Agent'), daily.CODING_TOTAL_MAX)

    def test_extra_slots_do_not_pad_with_low_score_or_unneeded_backfill(self):
        self.add_items([90, 88])
        self.add_papers(4)
        self.add_projects()
        # Add a low-score fresh news (<75) and an unneeded backfill news.
        self.items.append(dict(self.first, event='low-fresh', source='low', title='低分动态',
                               url='https://example.org/low', technical_score=60))
        self.items.append(dict(self.first, event='old-bf', source='old', title='旧补选',
                               url='https://example.org/old', date='2026-12-10', technical_score=95))
        picked = self.pick()
        daily.require_complete(picked)
        eng = [i for i in picked if i['section'] in daily.INFRA and i['kind'] != '论文']
        self.assertEqual(len(eng), 4)
        self.assertNotIn('low-fresh', [i['event'] for i in eng])
        self.assertNotIn('old-bf', [i['event'] for i in eng])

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
        self.add_papers(4)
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
        self.add_papers(4)
        self.add_projects()
        self.report['items'] = self.pick()
        text = daily.render(self.report, DAY)
        body = json.loads(daily.payload(text))
        self.assertEqual(body['msg_type'], 'interactive')
        self.assertEqual(body['card']['schema'], '2.0')
        self.assertIn('Agent 底座与编排技术日报', body['card']['header']['title']['content'])
        self.assertIn('关注点命中', text)
        self.assertIn('开源底座与热门项目 · 3', text)
        self.assertIn('编排、调度与底座动态 · 工程动态 · 4', text)
        self.assertIn('编排、调度与底座动态 · 相关论文 · 4', text)
        self.assertIn('【省Token · 调度】', text)
        self.assertIn('> 简介：按任务复杂度在轻量与旗舰模型间动态分流', text)
        self.assertIn('> 依据：官方基准测得成本下降42%', text)
        self.assertIn('官方一手', text)
        self.assertIn('★★☆ 官方实测', text)
        self.assertIn('[HN 182赞/64评](https://news.ycombinator.com/item?id=999)', text)
        self.assertIn('[GitHub 33.0k关注](https://github.com/exampleorg)', text)
        self.assertIn('实测依据', text)
        self.assertIn('要点：同任务集对比全旗舰调用与路由调度', text)
        self.assertIn('近期进展', text)
        self.assertIn('暂无公开讨论热度', text)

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
        self.add_papers(4)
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
                self.assertAlmostEqual(item['popularity']['discussion_points'], 3.7284, places=3)
                self.assertAlmostEqual(item['importance'], 71.7284, places=3)

    def test_noisy_feed_spam_filter_and_hf_papers(self):
        spam_rss = (
            b'<rss><channel>'
            b'<item><title>I used 5.1B tokens on Codex yesterday! Is that a record?</title>'
            b'<pubDate>Mon, 28 Dec 2026 00:01:00 GMT</pubDate><link>https://community.openai.com/t/spam/1</link></item>'
            b'<item><title>Multi-agent model routing with prompt cache reuse</title>'
            b'<pubDate>Mon, 28 Dec 2026 00:01:00 GMT</pubDate><link>https://community.openai.com/t/good/2</link></item>'
            b'</channel></rss>'
        )
        rows = collect.parse(spam_rss, 'OpenAI Forum', NOW)
        self.assertEqual(len(rows), 1)
        self.assertIn('good/2', rows[0][-1])

        papers_json = json.dumps([
            {
                'publishedAt': '2026-12-27T08:00:00Z',
                'title': 'Step-Level Model Routing for Multi-Agent Orchestration',
                'summary': 'Reduces token cost by 50% with prompt cache aware routing.',
                'numComments': 7,
                'paper': {'id': '2612.12345', 'upvotes': 42, 'githubRepo': 'https://github.com/org/router'},
            },
            {
                'publishedAt': '2026-12-27T08:00:00Z',
                'title': 'Unrelated Image Captioning Paper',
                'summary': 'Generates captions for cats.',
                'paper': {'id': '2612.99999', 'upvotes': 100},
            },
        ]).encode()
        with patch('collect.urllib.request.urlopen', return_value=io.BytesIO(papers_json)):
            papers = collect.hf_papers(NOW)
        self.assertEqual(len(papers), 1)
        self.assertEqual(papers[0]['url'], 'https://huggingface.co/papers/2612.12345')
        self.assertEqual(papers[0]['upvotes'], 42)
        self.assertEqual(papers[0]['comments'], 7)

        # Verify HF Papers auto-enrichment populates HF upvotes/comments on paper items.
        paper_item = dict(
            self.first,
            kind='论文',
            url='https://huggingface.co/papers/2612.12345',
            popularity=dict(platform='', score=-1, comments=-1, discussion_url='', official=False, followers=-1, author_url=''),
        )
        with patch('collect.urllib.request.urlopen', return_value=io.BytesIO(b'{"hits":[]}')):
            collect.enrich_popularity([paper_item], paper_cache={'2612.12345': {'upvotes': 42, 'comments': 7}})
        self.assertEqual(paper_item['popularity']['platform'], 'HF')
        self.assertEqual((paper_item['popularity']['score'], paper_item['popularity']['comments']), (42, 7))

    def test_round2_link_hard_noise_section_diversity_and_mature_slot(self):
        # Root domain without trailing slash is valid.
        self.assertEqual(daily.link('https://surgehq.ai'), 'https://surgehq.ai/')
        # Free-model aggregator is hard-rejected even if description contains router/gateway.
        self.assertTrue(collect.is_noise_repo('Ebony-Vinyl/dsh-our-free-model', 'AI router gateway free-model'))
        self.assertTrue(collect.is_noise_repo('cheaper-inference/OmniRoute', '11.8B free tokens a month AI gateway'))

        # 4 projects with 3 >= 80 plus 1 sole 79-point 成熟底座 should all be kept.
        self.items.clear()
        proj_specs = [
            ('成熟底座', '综合', 79, 60000, 0, '', '', 'https://github.com/org/litellm/releases/tag/v1'),
            ('飙升热项', '提质量', 87, 14000, 7000, 'weekly', '', 'https://github.com/trending?since=weekly'),
            ('新锐工具', '提质量', 84, 7000, 7000, '', NOW.isoformat(), 'https://github.com/org/omega/releases/tag/v1'),
            ('新锐工具', '省Token', 83, 2000, 2000, '', NOW.isoformat(), 'https://github.com/org/mira/releases/tag/v1'),
        ]
        for n, (sec, ax, score, stars, gain, period, opened_at, ref) in enumerate(proj_specs):
            self.items.append(dict(
                self.first,
                kind='工具', level='项目', section=sec, axis=ax, axes=[ax] if ax != '综合' else ['省Token', '降耗时'],
                technical_score=score,
                event=f'r2p-{n}', title=f'项目-{n}', source=f'org/r2p{n}', url=f'https://github.com/org/r2p{n}',
                stars=stars, gain=gain, period=period, created=DAY.isoformat(), opened_at=opened_at, reference=ref,
            ))
        # News: same-score 调度 (Vercel) should beat duplicate-source 底座 (vLLM Blog #2).
        news_specs = [
            ('n-base1', '底座', '省Token', 'ytimesy', 84, '作者自测', DAY.isoformat()),
            ('n-base2', '底座', '提质量', 'vLLM Blog', 82, '官方实测', DAY.isoformat()),
            ('n-base3', '底座', '综合', 'FastAPI', 78, '功能发布', DAY.isoformat()),
            ('n-base4-dup', '底座', '提质量', 'vLLM Blog', 79, '功能发布', DAY.isoformat()),
            ('n-sched', '调度', '省Token', 'Vercel', 79, '功能发布', (DAY - timedelta(days=1)).isoformat()),
            ('n-bf-hi', '调度', '降耗时', 'Google', 91, '官方实测', '2026-12-20'),
            ('n-bf-lo', '调度', '降耗时', 'LMSYS', 90, '官方实测', '2026-12-21'),
        ]
        for ev, sec, ax, src, sc, evid, dt in news_specs:
            self.items.append(dict(
                self.first,
                event=ev, section=sec, axis=ax, axes=[ax] if ax != '综合' else ['优体验'],
                source=src, title=f'动态-{ev}',
                url=f'https://example.org/{ev}', technical_score=sc, evidence=evid, date=dt,
            ))
        picked = self.pick()
        hot = [i for i in picked if i['section'] in daily.HOT]
        news = [i for i in picked if i['section'] in daily.INFRA]
        self.assertEqual(len(hot), 4)
        news_events = [i['event'] for i in news]
        self.assertIn('n-sched', news_events)
        self.assertNotIn('n-base4-dup', news_events)
        self.assertIn('n-bf-hi', news_events)
        self.assertNotIn('n-bf-lo', news_events)

    def test_recent_s_tier_backfill_fills_missing_news_axis_and_independent_eval(self):
        self.add_projects()
        # 3 fresh news covering only 省Token / 提质量 (leaving 1 slot in 4-eng quota for recent S-tier backfill).
        self.items[0].update(axis='省Token', axes=['省Token'], evidence='官方实测', technical_score=90)
        self.items[1].update(axis='提质量', axes=['提质量'], evidence='官方实测', technical_score=86)
        self.items.append(dict(
            self.first, event='fresh-3', source='src-3', title='新鲜动态-3',
            url='https://example.org/f3', axis='省Token', axes=['省Token'], evidence='作者自测', technical_score=84,
        ))
        # Recent (<=14d) S-tier empirical backfills: 1 降耗时 官方实测 + 1 独立实测.
        self.items.append(dict(
            self.first, event='bf-latency', source='llmd-api', title='多Agent并发调度',
            url='https://example.org/llmd-api', date='2026-12-20', section='调度',
            axis='降耗时', axes=['降耗时'], evidence='官方实测', technical_score=91,
        ))
        self.items.append(dict(
            self.first, event='bf-indep', source='metr', title='独立红队审计',
            url='https://example.org/metr', date='2026-12-20', section='底座',
            axis='提质量', axes=['提质量'], evidence='独立实测', technical_score=88,
        ))
        # Older (>14d) backfill should NOT be pulled in ahead of recent S-tier.
        self.items.append(dict(
            self.first, event='bf-too-old', source='oldsrc', title='三周前旧文',
            url='https://example.org/old20', date='2026-12-08', section='编排',
            axis='降耗时', axes=['降耗时'], evidence='独立实测', technical_score=95,
        ))
        self.add_papers(4)
        picked = self.pick()
        news_events = [i['event'] for i in picked if i['section'] in daily.INFRA and i['kind'] != '论文']
        self.assertIn('bf-latency', news_events)
        self.assertNotIn('bf-too-old', news_events)

    def test_holistic_multi_axis_synergy_and_ux_badge_rendering(self):
        # Multi-axis holistic item should outrank identical-score single-axis item and render 综合·... badge.
        self.first.update(
            event='holistic-orch', title='系统级多Agent编排与断点恢复底座',
            axis='综合', axes=['降耗时', '提质量', '优体验'], technical_score=84,
            domain='人机协同与工作流体验', section='编排',
        )
        self.items[1].update(
            event='single-tweak', title='单点Token微调技巧',
            axis='省Token', axes=['省Token'], technical_score=84,
            evidence='官方实测',
        )
        picked = self.pick()
        self.assertEqual(picked[0]['event'], 'holistic-orch')
        self.assertEqual(picked[0]['popularity']['synergy_points'], 3.5)
        self.assertGreater(picked[0]['importance'], picked[1]['importance'])
        self.report['items'] = picked
        md = daily.render(self.report, DAY)
        self.assertIn('综合命中 1/2', md)
        self.assertIn('【综合·降耗时/提质量/优体验 · 编排】', md)

    def test_github_token_loads_from_dotenv_with_600_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / '.env'
            env_file.write_text('FEISHU_WEBHOOK=x\nGITHUB_TOKEN=github_pat_demo123\n')
            env_file.chmod(0o644)
            with patch.object(collect, 'ROOT', Path(tmp)), patch.dict('os.environ', {}, clear=True):
                self.assertEqual(collect.github_token(), '')
                env_file.chmod(0o600)
                self.assertEqual(collect.github_token(), 'github_pat_demo123')
                self.assertEqual(collect.github_headers()['Authorization'], 'Bearer github_pat_demo123')

    def test_ade_and_trusted_founder_skills_pass_filter_and_get_paradigm_bonus(self):
        # Trusted founder / high-star workflow skills repos pass, while random low-star skill spam is still rejected.
        self.assertFalse(collect.is_noise_repo('mattpocock/skills', 'Skills for Real Engineers', stars=360000))
        self.assertFalse(collect.is_noise_repo('obra/superpowers', 'An agentic skills framework & methodology', stars=345000))
        self.assertFalse(collect.is_noise_repo('stablyai/orca', 'Run a fleet of bots with your own subscription', stars=222000))
        self.assertFalse(collect.is_noise_repo('pingdotgg/t3code', 'T3 Code agentic workspace', stars=117000))
        self.assertTrue(collect.is_noise_repo('randomdev/my-skills', 'Skills collection for coding agents', stars=40))

        # Benchmark-free ADE / founder workflow paradigm in 人机协同与工作流体验 gets fair paradigm bonus (+2.0).
        ade_proj = dict(
            self.first,
            kind='工具', level='项目', section='成熟底座', domain='人机协同与工作流体验',
            axis='综合', axes=['降耗时', '优体验'], evidence='功能发布', source_tier='官方一手',
            event='orca-fleet', title='Orca 多 Agent 并发工作台',
            source='stablyai/orca', url='https://github.com/stablyai/orca',
            stars=222000, gain=0, period='', created='2026-03-17', opened_at='',
            reference='https://github.com/stablyai/orca/releases/tag/v1.0',
            technical_score=84,
        )
        self.assertEqual(daily.workflow_paradigm_bonus(ade_proj, is_project=True), 2.0)
        daily.score_projects([ade_proj])
        # 84 + 0 (功能发布) + 2.0 (2 axes synergy) + 2.0 (paradigm) = 88.0
        self.assertEqual(ade_proj['importance'], 88.0)

    def test_history_deduplicates_only_last_7_days(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(daily, 'STATE', Path(tmp)):
            (Path(tmp) / f'{DAY - timedelta(days=7)}.sent').write_text(json.dumps([['ev-7d', 't7', 'https://example.org/7']]))
            (Path(tmp) / f'{DAY - timedelta(days=8)}.sent').write_text(json.dumps([['ev-8d', 't8', 'https://example.org/8']]))
            rows = daily.history(DAY)
            events = [r[0] for r in rows]
            self.assertIn('ev-7d', events)
            self.assertNotIn('ev-8d', events)

    def test_weekly_star_leaderboard_snapshot_verification_and_rendering(self):
        self.report['weekly_star_pool'] = [
            dict(repo='stablyai/orca', gain=18464, total_stars=222907, summary='Orca fleet', source_url='https://github.com/trending/typescript?since=weekly'),
            dict(repo='kalil0321/reverse-api-engineer', gain=7825, total_stars=15387, summary='Reverse API', source_url='https://github.com/trending?since=weekly'),
            dict(repo='NVIDIA/NOCA', gain=7304, total_stars=14500, summary='NOCA', source_url='https://github.com/trending?since=weekly'),
            dict(repo='sgl-project/sglang', gain=9000, total_stars=40000, summary='SGLang serving', source_url='https://github.com/trending/python?since=weekly'),
        ]
        self.report['weekly_stars'] = [
            dict(repo='NVIDIA/NOCA', url='https://github.com/NVIDIA/NOCA', stars=999, gain=111, tag='工具与沙箱', pitch='隔离沙箱与凭据外置让跨桌面多 Agent 操作更稳更安全。'),
            dict(repo='stablyai/orca', url='https://github.com/stablyai/orca', stars=1, gain=1, tag='ADE工作台', pitch='复用现有订阅在桌面与远程统一编排多 Agent 并发工作流。'),
            dict(repo='kalil0321/reverse-api-engineer', url='https://github.com/kalil0321/reverse-api-engineer', stars=15387, gain=7825, tag='工具与沙箱', pitch='逆向网页接口生成强类型 MCP 工具，省去反复读 DOM 提升体验。'),
            dict(repo='sgl-project/sglang', url='https://github.com/sgl-project/sglang', stars=40000, gain=9000, tag='工具与沙箱', pitch='自部署 SGLang 推理引擎'),
            dict(repo='fake/hallucinated', url='https://github.com/fake/hallucinated', stars=5000, gain=4000, tag='ADE工作台', pitch='不在真实快照里的编造仓库'),
        ]
        selected = daily.select_weekly_stars(self.report)
        # Strictly sorted by real snapshot gain, overwrites fake numbers, blocks SGLang and non-snapshot repos.
        self.assertEqual([w['repo'] for w in selected], ['stablyai/orca', 'kalil0321/reverse-api-engineer', 'NVIDIA/NOCA'])
        self.assertEqual([w['gain'] for w in selected], [18464, 7825, 7304])
        self.assertEqual(selected[0]['stars'], 222907)
        self.report['weekly_stars'] = selected
        md = daily.render(self.report, DAY)
        self.assertIn('GitHub Agent 周涨星榜 · Top 3', md)
        self.assertIn('[stablyai/orca](https://github.com/stablyai/orca)', md)
        self.assertIn('周增 +18,464 ★', md)
        self.assertIn('ADE工作台', md)

    def test_self_hosted_inference_firewall_blocks_serving_engines_and_keeps_api_side(self):
        # Collect-layer checks: self-hosted GPU serving engines/articles are rejected.
        self.assertTrue(collect.is_noise_repo('sgl-project/sglang', 'SGLang fast LLM serving with NVFP4 and H200'))
        self.assertTrue(collect.is_noise_repo('vllm-project/vllm', 'High-throughput PagedAttention inference engine'))
        self.assertTrue(collect.is_noise_repo('LMCache/LMCache', 'KV cache offloading engine for vLLM'))
        self.assertFalse(collect.is_noise_repo('opensandbox-group/OpenSandbox', 'Firecracker MicroVM sandbox with 62ms cold start'))
        self.assertFalse(collect.is_noise_repo('BerriAI/litellm', 'Multi-model AI gateway and router with prompt caching'))

        rss = (
            b'<rss><channel>'
            b'<item><title>SGLang 1P1D cuts DeepSeek latency on 8xH200</title>'
            b'<pubDate>Mon, 28 Dec 2026 00:01:00 GMT</pubDate><link>https://example.org/sglang</link></item>'
            b'<item><title>Vercel AI Gateway adds prompt-cache aware auto routing</title>'
            b'<pubDate>Mon, 28 Dec 2026 00:01:00 GMT</pubDate><link>https://example.org/vercel-auto</link></item>'
            b'</channel></rss>'
        )
        rows = collect.parse(rss, 'Vercel', NOW)
        self.assertEqual(len(rows), 1)
        self.assertIn('vercel-auto', rows[0][-1])

        # Daily-layer checks: self-hosted projects & articles are deterministically filtered out.
        sglang_proj = dict(
            self.first,
            kind='工具', level='项目', section='成熟底座', domain='并发与延迟优化',
            event='sglang-v1', title='SGLang v1.0.1 多轮 Agent 吞吐翻倍',
            source='sgl-project/sglang', url='https://github.com/sgl-project/sglang',
            summary='支持 BF16 模型在线转 NVFP4 解码及 8×H200 多轮加速',
            stars=40000, gain=0, period='', created='2024-01-01', opened_at='',
            reference='https://github.com/sgl-project/sglang/releases/tag/v1.0.1',
            technical_score=95,
        )
        llmd_news = dict(
            self.first,
            event='llmd-pod-disruption', title='llm-d 四层防护化解前缀缓存雪崩',
            source='llm-d', url='https://llm-d.ai/blog/prefix-cache',
            impact='16×H200 集群半数节点宕机时完成率升至 91.5%',
            technical_score=94,
        )
        self.items.extend([sglang_proj, llmd_news])
        picked_events = [i['event'] for i in self.pick()]
        self.assertNotIn('sglang-v1', picked_events)
        self.assertNotIn('llmd-pod-disruption', picked_events)
        self.assertIn('router-cascade-a', picked_events)
