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
        self.report=json.loads((daily.ROOT/'sample.json').read_text())
        self.items=self.report['items']
        self.first=self.items[0]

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
        self.first['date']='2026-12-01'
        self.items[1]['date']='2026-12-29'
        self.assertEqual(self.pick(),[])

    def test_bad_link(self):
        self.first['url']='https://open.feishu.cn/open-apis/bot/v2/hook/fake'
        self.items[1]['url']='javascript:void(0)'
        self.assertEqual(self.pick(),[])

    def test_paper(self):
        self.first.update(kind='论文',reference='https://example.org/test',evidence='独立实测')
        self.assertEqual(len(self.pick()),1)
        for n in range(3):
            self.items.append(dict(self.items[1],event='test'+str(n),title=str(n),source=str(n),url='https://example.com/'+str(n)))
        self.assertEqual(len(self.pick()),5)
        self.first['reference']=''
        self.assertEqual(len(self.pick()),4)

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
            self.assertEqual(len(daily.history(DAY+timedelta(days=1))),2)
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
            report=collect.research(NOW,[])
            self.assertIn("30/31",daily.render(report,DAY))
