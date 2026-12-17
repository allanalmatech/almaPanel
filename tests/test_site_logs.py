# Copyright (c) 2026 Alma Tech Labs Inc. SPDX-License-Identifier: LicenseRef-AlmaTech-Pending
"""Site log views, downloads and resource history on real temporary files."""
import base64
import gzip
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent import metrics, resource_history, site_logs, sites


def line(day, path='/', status=200, size=100, client='203.0.113.5', agent='Mozilla/5.0 Firefox/120.0',
         referer='-', user='-'):
    return json.dumps({'time': f'2026-12-{day:02d}T10:00:00+00:00', 'method': 'GET', 'path': path,
                       'status': str(status), 'bytes': str(size), 'client': client, 'referer': referer,
                       'agent': agent, 'user': user}) + '\n'


class LogFiles(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.dir = Path(self.folder.name)
        self.patches = [patch.object(metrics, 'LOG_DIR', self.dir),
                        patch.object(site_logs, 'trusted_owner', lambda uid: uid == os.getuid())]
        for item in self.patches:
            item.start()
        self.stem = self.dir / 'shop--shop.example.com'

    def tearDown(self):
        for item in self.patches:
            item.stop()
        self.folder.cleanup()

    def write_logs(self):
        Path(f'{self.stem}.log').write_text(line(16, '/') + line(16, '/style.css', size=900) +
                                            line(16, '/about', referer='https://search.example.net/?q=x') +
                                            line(16, '/', agent='Googlebot/2.1') + 'not json\n')
        Path(f'{self.stem}.log.1').write_text(line(15, '/', client='198.51.100.7', size=400))
        with gzip.open(f'{self.stem}.log.2.gz', 'wt') as stream:
            stream.write(line(14, '/missing', status=404, size=50))
        Path(f'{self.stem}.error.log').write_text(
            '2026/12/16 10:00:00 [error] 12#12: *5 open() "/srv/x/missing" failed (2: No such file or directory), '
            'client: 203.0.113.5, server: shop.example.com, request: "GET /missing HTTP/1.1", host: "shop.example.com"\n'
            'garbage line\n')

    def test_inventory_orders_generations_and_ignores_other_accounts(self):
        self.write_logs()
        (self.dir / 'other--shop.example.com.log').write_text(line(16))
        (self.dir / 'shop--shop.example.com.log.bak').write_text(line(16))
        files = site_logs.inventory('shop', 'shop.example.com', 'access')
        self.assertEqual([item['file'] for item in files],
                         ['shop--shop.example.com.log', 'shop--shop.example.com.log.1', 'shop--shop.example.com.log.2.gz'])

    def test_symlinks_and_hardlinks_are_skipped(self):
        target = self.dir / 'elsewhere'
        target.write_text(line(16))
        os.symlink(target, f'{self.stem}.log')
        os.link(target, f'{self.stem}.log.1')
        self.assertEqual(site_logs.inventory('shop', 'shop.example.com', 'access'), [])

    def test_visitors_newest_first_and_filter(self):
        self.write_logs()
        result = site_logs.visitors('shop', 'shop.example.com')
        self.assertEqual(result['visitors'][0]['agent'], 'Googlebot/2.1')
        self.assertEqual(result['visitors'][-1]['client'], '198.51.100.7')
        filtered = site_logs.visitors('shop', 'shop.example.com', 'about')
        self.assertEqual([item['path'] for item in filtered['visitors']], ['/about'])
        with self.assertRaises(ValueError):
            site_logs.visitors('shop', 'shop.example.com', 'x' * 121)

    def test_errors(self):
        self.write_logs()
        entry = site_logs.errors('shop', 'shop.example.com')['errors'][0]
        self.assertEqual(entry['level'], 'error')
        self.assertEqual(entry['client'], '203.0.113.5')
        self.assertEqual(entry['request'], 'GET /missing HTTP/1.1')

    def test_statistics_and_bandwidth(self):
        self.write_logs()
        stats = site_logs.statistics('shop', 'shop.example.com')
        days = {day['day']: day for day in stats['days']}
        self.assertEqual(days['2026-12-16']['hits'], 4)
        self.assertEqual(days['2026-12-16']['pages'], 3)     # stylesheet excluded
        self.assertEqual(days['2026-12-16']['visitors'], 1)  # crawler excluded
        self.assertEqual(days['2026-12-14']['pages'], 0)     # 404 excluded
        self.assertEqual(stats['top_referrers'], [('search.example.net', 1)])
        self.assertEqual(stats['statuses'], {'2xx': 5, '4xx': 1})
        usage = site_logs.bandwidth('shop', ['shop.example.com'])
        self.assertEqual(usage['sites'][0]['total'], 1650)

    def test_download_pins_size_while_log_grows(self):
        self.write_logs()
        name = 'shop--shop.example.com.log'
        with patch.object(site_logs, 'CHUNK', 64):
            first = site_logs.download('shop', 'shop.example.com', {'file': name, 'offset': 0})
            with open(self.dir / name, 'a') as stream:
                stream.write(line(17))
            chunks = [base64.b64decode(first['content'])]
            result = first
            while not result['done']:
                result = site_logs.download('shop', 'shop.example.com',
                                            {'file': name, 'offset': sum(map(len, chunks)), 'revision': result['revision']})
                chunks.append(base64.b64decode(result['content']))
        self.assertEqual(len(b''.join(chunks)), first['size'])
        self.assertNotIn(b'2026-12-17', b''.join(chunks))

    def test_download_rejects_rotation_and_unknown_files(self):
        self.write_logs()
        name = 'shop--shop.example.com.log'
        first = site_logs.download('shop', 'shop.example.com', {'file': name})
        os.rename(self.dir / name, self.dir / (name + '.9'))
        Path(self.dir / name).write_text(line(17) * 50)
        with self.assertRaises(ValueError):
            site_logs.download('shop', 'shop.example.com', {'file': name, 'offset': 10, 'revision': first['revision']})
        for bad in ('../etc/passwd', 'other--shop.example.com.log', None):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                site_logs.download('shop', 'shop.example.com', {'file': bad})

    def test_rendered_site_writes_extended_log_and_error_log(self):
        config = sites.render(Path('/srv/almapanel/accounts'), '/run/php', 'shop', 'shop.example.com',
                              {'domains': ['shop.example.com'], 'sites': {}})
        self.assertIn('"referer":"$http_referer"', config)
        self.assertIn('"user":"$remote_user"', config)
        self.assertIn(f' error_log {self.dir}/shop--shop.example.com.error.log warn;', config)


class ResourceHistory(unittest.TestCase):
    def test_cpu_delta_counts_survivors_and_new_processes(self):
        previous = {'10': [100, 50, 1], '11': [120, 10, 1]}
        current = {'10': (100, 150, 1), '11': (999, 30, 1), '12': (5000, 40, 1)}
        # pid 11 was reused: start tick changed, so it counts as new. pid 12 started after the last sample.
        self.assertEqual(resource_history.cpu_percent(previous, current, 10, 100, 900), 17.0)
        self.assertIsNone(resource_history.cpu_percent({}, current, 10, 100, 0))

    def test_history_window_and_limits(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(resource_history, 'HISTORY', Path(folder)):
            import time
            now = int(time.time())
            Path(folder, 'shop.json').write_text(json.dumps({'samples': [{'t': now - 30 * 3600, 'cpu': 1},
                                                                         {'t': now - 60, 'cpu': 2}], 'sampled': now}))
            result = resource_history.history('shop', {'php': {'memory_mib': 128}}, 24)
            self.assertEqual([item['cpu'] for item in result['samples']], [2])
            self.assertIn({'name': 'PHP memory per request', 'value': '128 MiB', 'enforced': True}, result['limits'])
            with self.assertRaises(ValueError):
                resource_history.history('shop', {}, 5)


if __name__ == '__main__':
    unittest.main()
