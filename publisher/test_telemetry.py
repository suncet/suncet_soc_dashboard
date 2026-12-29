import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from contextlib import closing

from telemetry import health, instant, read_sources, track_inputs

POLL = '2026-11-03T00:00:00Z'
RECEIVED = '2026-11-02T22:00:00Z'
SOURCE = '2026-11-02T21:00:00Z'


class CollectorTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.sat=self.root/'level0/satnogs/telemetry.sqlite3'
        self.uhf=self.root/'aws_uhf_sync/index.sqlite3'
        self.units={}
        for name, db in [('satnogs',self.sat),('uhf-s3',self.uhf)]:
            self.units['suncet-'+name+'.timer']={'ActiveState':'active'}
            self.units['suncet-'+name+'.service']={'ActiveState':'inactive','Result':'success'}
            db.parent.mkdir(parents=True)
            with closing(sqlite3.connect(db)) as c:
                c.execute('CREATE TABLE state(key,value)')
                if db==self.sat:
                    c.execute('CREATE TABLE receipts(raw_json,received_at,decoded_json,rejection)')
                    value=POLL
                else:
                    c.execute('CREATE TABLE objects(receipt_json)')
                    value=json.dumps({'finished_utc':POLL,'downloaded':0})
                c.execute("INSERT INTO state VALUES('last_success',?)",(value,))
                c.commit()

    def read(self, matches=None):
        data=read_sources(self.root,matches or {},instant(POLL)+100,self.root,self.units)
        self.assertNotIn('private',json.dumps(data))
        return data

    def test_missing_db_is_not_created_and_other_source_survives(self):
        self.uhf.unlink()
        d=self.read()
        self.assertFalse(self.uhf.exists())
        self.assertEqual(d['uhf']['collector'],'Unavailable')
        self.assertEqual(d['satnogs']['status'],'No data')

    def test_latest_reception_is_separate_from_backfill_and_poll(self):
        with closing(sqlite3.connect(self.sat)) as c:
            for stamp,stored,rejection in [(SOURCE,RECEIVED,None),('2026-11-01T00:00:00Z',POLL,'private')]:
                c.execute('INSERT INTO receipts VALUES (?,?,?,?)',
                          (json.dumps({'timestamp':stamp,'frame':'private'}),stored,
                           None if rejection else 'private',rejection))
            c.commit()
        r=self.read()['satnogs']
        self.assertEqual(r['status'],'Decoded')
        self.assertEqual((r['source'],r['stored'],r['pull']),(instant(SOURCE),instant(POLL),instant(POLL)))
        self.assertEqual((r['total'],r['decoded'],r['rejected']),(2,1,1))

    def test_tied_uhf_deliveries_require_matching_success_after_receipt(self):
        digests=['a'*64,'b'*64]
        with closing(sqlite3.connect(self.uhf)) as c:
            for digest in digests:
                c.execute('INSERT INTO objects VALUES (?)',(json.dumps(dict(
                    sha256=digest,last_modified=SOURCE,finished_utc=RECEIVED,bucket='private')),))
            c.commit()
        matches={}
        manifest={'run_kind':'make_level0_5','inputs':[{'sha256':digests[0]}]}
        run=dict(start=instant(RECEIVED)+10,end=instant(RECEIVED)+20,
                 status='Succeeded',scope='Named',id='public')
        track_inputs(manifest,dict(run,start=instant(SOURCE)),matches)
        self.assertEqual(self.read(matches)['uhf']['status'],'No match')
        track_inputs(manifest,dict(run,scope='Test'),matches)
        self.assertEqual(self.read(matches)['uhf']['testOnly'],1)
        track_inputs(manifest,run,matches)
        self.assertEqual(self.read(matches)['uhf']['status'],'Partial')
        manifest['inputs']=[{'sha256':digests[1]}]
        track_inputs(manifest,run,matches)
        info=self.read(matches)['uhf']
        self.assertEqual((info['processed'],info['status'],info['runs']),(2,'Processed',['public']))
        self.assertNotIn(digests[0],json.dumps(info))
        self.assertEqual(info['pull'],instant(POLL))
        self.assertEqual(info['stored'],instant(RECEIVED))

    def test_collector_health(self):
        self.assertEqual(health('satnogs',self.units,100,200),'On schedule')
        self.assertEqual(health('satnogs',self.units,100,100000),'Overdue')
        self.units['suncet-satnogs.timer']['ActiveState']='inactive'
        self.assertEqual(self.read()['satnogs']['collector'],'Timer off')
        self.units['suncet-satnogs.service']['Result']='exit-code'
        self.assertEqual(self.read()['satnogs']['collector'],'Failed')
        self.assertEqual(self.read()['uhf']['collector'],'On schedule')
