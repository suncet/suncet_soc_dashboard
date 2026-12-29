import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import collector
import dashboard


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(LoadState='loaded', ActiveState='inactive', Result='success',
                        ExecMainExitTimestamp='Mon 2026-11-09 00:00:00 UTC')
        self.name = 'suncet-dropbox-products'
        self.units = {self.name+'.service': self.job, self.name+'.timer': dict(ActiveState='active'),
                      collector.WATCH: dict(ActiveState='active')}
        self.now = 1794182400

    def status(self):
        return collector.service_status(self.units, {self.name+'.timer': self.now+900},
                                       'dropbox-products', self.now)

    def test_idle_oneshot_and_missing_watcher(self):
        self.assertEqual(self.status()['status'], 'Succeeded')
        self.assertEqual(self.status()['issues'], [])
        del self.units[collector.WATCH]
        self.assertTrue(self.status()['issues'])

    def test_running_failure_and_overdue(self):
        self.job['ActiveState'] = 'activating'
        self.assertEqual(self.status()['status'], 'Running')
        self.job['ActiveState'] = 'failed'
        self.assertEqual(self.status()['status'], 'Failed')
        self.job['ActiveState'] = 'inactive'
        self.now += 3600
        self.assertEqual(self.status()['status'], 'Overdue')

    def test_never_run_is_unknown(self):
        self.job.pop('ExecMainExitTimestamp')
        self.assertEqual(self.status()['status'], 'Unknown')


class DataTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.warnings = set()

    def test_count_raw_files_only(self):
        level = self.root / 'level0'
        for file in ('leaf/a.tm', 'x/a.uhf', 'x/list.sqlite3', '_tests/a.bin',
                     'processing_manifests/log.json', 'x/.hidden.tm', 'b.partial.tm'):
            p = level / file
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'123')
        (level / 'link.tm').symlink_to(level / 'leaf/a.tm')
        stats = collector.inventory(level,self.warnings)
        self.assertEqual(stats['count'], 2)
        self.assertEqual(stats['size'], 6)
        self.assertIsNone(collector.inventory(self.root / 'level1',self.warnings))
        self.assertTrue(self.warnings)

    def test_source_labels_and_private_fields(self):
        for area, label in [('processing_runs','Named'),('test_data','Test'),
                            ('level0','Pipeline'),('benchmarks','Benchmark')]:
            directory = self.root / area / 'sample/processing_manifests'
            directory.mkdir(parents=True)
            manifest = dict(run_kind='make_level0_5', status='running',
                            run_id='id', started_utc='2020-01-01T01:00:00Z',
                            invocation='private',error={'message':'private'})
            path = directory / 'processing_run_id.json'
            path.write_text(json.dumps(manifest))
            (directory / 'processing_run_broken.json').write_text('{')
            (directory / 'xband_incremental_state.json').write_text('{}')
            self.assertEqual(collector.run_entry(path, self.root, 1800000000)['scope'], label)
        runs = collector.runs(self.root, self.warnings)
        self.assertTrue(self.warnings)
        self.assertEqual(len(runs),4)
        self.assertNotIn('private',json.dumps(runs))
        self.assertTrue(all(r['status']=='Unconfirmed' for r in runs))

    def test_collector_counts_are_read_only(self):
        db = self.root / 'level0/satnogs/telemetry.sqlite3'
        db.parent.mkdir(parents=True)
        with patch.object(collector, 'DATA', self.root):
            with self.assertRaises(sqlite3.OperationalError):
                collector.counters('satnogs')
            self.assertFalse(db.exists())
            conn = sqlite3.connect(db)
            conn.executescript("CREATE TABLE receipts(decoded_json, rejection);"
                               "INSERT INTO receipts VALUES ('{}', NULL), (NULL,'invalid');")
            conn.close()
            self.assertEqual(collector.counters('satnogs'),dict(receipts=2,accepted=1,rejected=1))


class MonitorTests(unittest.TestCase):
    @patch('dashboard.collect')
    def test_cache_failure_and_recovery(self, probe):
        monitor = dashboard.Monitor(None)
        probe.side_effect = [{'sampled':1},subprocess.TimeoutExpired('ssh',22),{'sampled':2}]
        self.assertEqual(monitor.get()['data'],monitor.get()['data'])
        self.assertEqual(probe.call_count,1)
        monitor.expires = 0
        state = monitor.get()
        self.assertTrue(state['error'])
        self.assertEqual(state['data']['sampled'],1)
        monitor.expires = 0
        self.assertEqual(monitor.get(),dict(error=None,data={'sampled':2}))

    @patch('dashboard.collect', side_effect=subprocess.CalledProcessError(255,'ssh',stderr=b'private'))
    def test_offline_start(self, probe):
        state = dashboard.Monitor(None).get()
        self.assertIsNone(state['data'])
        self.assertIn('VPN',state['error'])
        self.assertNotIn('private',state['error'])


if __name__ == '__main__':
    unittest.main()
