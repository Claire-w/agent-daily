from datetime import date,timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import collect
import source_pool as pool

DAY=date(2026,12,29)
GH='https://github.com/Example/Runner/releases/tag/v1'
BLOG='https://engineering.example.org/new-feature'
X='https://x.com/Writer/status/123'

class TestPool(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state=Path(directory.name)

    def store(self, age, **report):
        path=self.state/f'{DAY-timedelta(days=age)}.json'
        path.write_text(json.dumps(report))

    def plan(self,exclude=()):
        self.cfg=json.loads((collect.ROOT/'sources.json').read_text())
        self.cfg['exclude_dynamic']=exclude
        return pool.plan(self.cfg, DAY, self.state)

    def test_review(self):
        self.assertTrue(self.plan()['review'])
        self.store(7,source_pool={'review':True})
        self.assertTrue(self.plan()['review'])
        self.store(6,source_pool={'review':True})
        self.assertFalse(self.plan()['review'])

    def test_expiry(self):
        self.store(15,discoveries=[BLOG],items=[{'url':GH}])
        self.store(31,items=[{'url':X}])
        self.store(1,source_pool={'active':['site:engineering.example.org']})
        p=self.plan()
        self.assertEqual(p['active'],['repo:example/runner'])
        self.assertEqual(p['removed'],['site:engineering.example.org'])

    def test_sources(self):
        self.store(1,discoveries=[GH,X,BLOG,'https://github.com/OpenAI/Codex'],
                   items=[{'url':GH},{'url':GH},{'kind':'论文','url':'https://paper.org/p'}])
        p=self.plan()
        self.assertEqual(len(p['active']),4)
        self.assertEqual(p['scores']['repo:example/runner'],4)
        self.assertEqual(p['scores']['gh:example'],2)
        self.assertEqual(p,self.plan())
        self.assertIn('example/runner',self.cfg['releases'])
        self.assertIn('example',self.cfg['web']['GitHub 作者与组织'])
        self.assertIn('writer',self.cfg['web']['X 公开索引'])
        self.assertIn('engineering.example.org',self.cfg['web']['近期活跃站点'])
        self.assertNotIn('repo:example/runner',self.plan(['repo:example/runner'])['active'])

    def test_backoff(self):
        for age in [1,2,3]:
            self.store(age,discoveries=[GH],source_pool={'review':age==3,'checked':['example/runner','OpenAI']},
                       feed_errors={'example/runner':'timeout','OpenAI':'timeout'})
        p=self.plan()
        self.assertTrue(p['review'])
        self.assertEqual(p['paused'],['repo:example/runner'])
        self.assertIn('OpenAI',self.cfg['feeds'])
        p=pool.plan(self.cfg,DAY+timedelta(days=6),self.state)
        self.assertIn('repo:example/runner',p['active'])

    def test_invalid(self):
        self.assertEqual(pool.nominations(['http://fake.org/feed','https://github.com/../bad',
            'https://x.com/explore','https://github.com/topics','https://localhost/feed','https://127.0.0.1/feed',
            'https://fake.org@internal.net/feed','https://open.feishu.cn/foo','https://github.com/a/%2f']),[])

    def test_dynamic_author_profiles_and_references_promote_into_pool(self):
        self.store(
            1,
            discoveries=['https://x.com/newfounder', 'https://github.com/newade-org', 'https://newade.dev/blog'],
            items=[{
                'kind': '实践',
                'url': 'https://newade.dev/blog/orchestration',
                'reference': 'https://github.com/newade-org/workbench',
                'popularity': {'author_url': 'https://x.com/newfounder'},
            }],
        )
        p = self.plan()
        self.assertIn('x:newfounder', p['active'])
        self.assertIn('gh:newade-org', p['active'])
        self.assertIn('repo:newade-org/workbench', p['active'])
        self.assertIn('site:newade.dev', p['active'])
        self.assertIn('newade-org', p['dynamic_owners'])
        self.assertIn('newfounder', self.cfg['web']['X 公开索引'])
        self.assertIn('newade-org', self.cfg['web']['GitHub 作者与组织'])

    def test_limit(self):
        for age in range(1, 15):
            template = ('https://github.com/a/tool{}', 'https://x.com/user{}/status/123',
                        'https://blog{}.example.org/post', 'https://github.com/org{}')[age % 4]
            self.store(age, discoveries=[template.format(age * 8 + n) for n in range(8)])
        active = self.plan()['active']
        for kind, limit in [('repo', 12), ('gh', 12), ('x', 18), ('site', 12)]:
            with self.subTest(kind=kind):
                self.assertEqual(sum(key.startswith(kind + ':') for key in active), limit)

    def test_research(self):
        from datetime import datetime
        self.store(1,discoveries=[GH,BLOG])
        def execute(cmd,**kw):
            data=json.loads(kw['input'].splitlines()[-1])
            self.assertIn('example/runner',data['repositories'])
            self.assertIn('engineering.example.org',data['sources']['近期活跃站点'])
            Path(cmd[cmd.index('-o')+1]).write_text(json.dumps({'discoveries':[X,X,'http://x.org']}))
            return SimpleNamespace(returncode=0)
        with patch('collect.collect',return_value=([],{},{})), patch('collect.subprocess.run',execute):
            report=collect.research(datetime.combine(DAY,datetime.min.time()),[],self.state)
        self.assertEqual(report['discoveries'],[X])
        cfg=json.loads((collect.ROOT/'sources.json').read_text())
        expected=len(cfg['feeds'])+len(cfg['releases'])+len(cfg['github_search'])+4+len(collect.WEEKLY_TRENDING_FEEDS)
        self.assertEqual(report['feed_total'], expected+1)
