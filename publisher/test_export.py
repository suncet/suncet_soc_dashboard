import unittest
import json
import tempfile
from pathlib import Path
from export import snapshot, plan, timestamp, publications, normalize, versions

RUN = {'run_id':'private-run','run_kind':'make_level0_5','started_utc':'2026-10-09T12:05:00Z',
       'finished_utc':'2026-10-09T12:06:00Z','status':'succeeded','data_root':'secret',
       'error':{'message':'secret'}, 'resolved_configuration':{'version_csie':'1.2.3','version_bus':'secret'},
       'outputs':{'created_or_modified':[{'path':'csie_images/image_1.fits'},{'path':'image_1.jp2'}]}}


class Export(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)
        self.config=self.data/'config_default.ini'
        self.config.write_text('[structure]\nversion_pipeline=2.0.7\nversion_dsps=6.09\n')
        self.folder=self.data/'level0/processing_manifests'
        self.folder.mkdir(parents=True)
        self.file=self.folder/'processing_run_first.json'
        self.file.write_text(json.dumps(RUN))
        self.schedule=self.data/'passes.json'
        self.p={'id':'XB-42','start':'2026-10-09T11:52:00Z','end':'2026-10-09T12:00:00Z',
                'runs':['private-run','retry'],'nominal_windows':[
                    ['2026-10-09T11:50:00Z','2026-10-09T11:53:00Z'],
                    ['2026-10-09T11:55:00Z','2026-10-09T12:00:00Z']]}

    def read(self,prior=None):
        return snapshot(self.data,self.config,self.schedule,prior)

    def test_unplanned_never_assumes_nominal(self):
        data=self.read()
        self.assertFalse(data['schedule'])
        self.assertEqual(data['runs'][0]['images'],1)
        self.assertEqual(data['runs'][0]['status'],'Succeeded')
        self.assertEqual(data['versions']['dsps'],'6.09')
        for private in ['secret','private-run','csie_images']:
            self.assertNotIn(private,json.dumps(data))

    def test_nominal_overlaps_contact_and_excludes_gap(self):
        self.schedule.write_text(json.dumps({'passes':[self.p]}))
        data=self.read()
        self.assertEqual(data['passes'][0]['expected'],8)
        self.assertEqual(data['runs'][0]['status'],'Partial')
        self.file.write_text(json.dumps(dict(RUN,run_id='retry',status='failed')))
        new=self.read(data)
        self.assertEqual(len(new['runs']),2)
        self.assertTrue(all(r['passId']=='XB-42' for r in new['runs']))

    def test_bad_schedule(self):
        self.schedule.write_text(json.dumps({'passes':[self.p,self.p]}))
        self.assertIn('schedule',self.read()['warnings'])

    def test_invalid_manifest(self):
        self.file.write_text('{')
        self.assertIn('manifest',self.read()['warnings'])

    def test_only_verified_products_and_unique_observations(self):
        name='suncet_telescope_level3_20261009_001432Z_v0.1.0.fits'
        item={'remote_path':'/suncet_data/2026/10/v0.1.0/'+name,'sha256':'abc','status':'published'}
        log=self.data/'transfer_logs/lasp_publication/publish-1.json'
        log.parent.mkdir(parents=True)
        record=dict(status='succeeded',mode='dry_run',finished_utc='2026-10-09T12:08:00Z',items=[item])
        log.write_text(json.dumps(record))
        self.assertFalse(publications(self.data,set()))
        record['mode']='execute'
        log.write_text(json.dumps(record))
        out=[{'path':name,'sha256':'abc'},{'path':name.replace('level3','level1')}]
        self.file.write_text(json.dumps(dict(RUN,outputs={'created_or_modified':out})))
        r=self.read()['runs'][0]
        self.assertEqual(r['images'],1)
        self.assertEqual(r['folders'],['2026/10/v0.1.0/'])
        self.assertEqual(r['published']-r['end'],120)

if __name__=='__main__':
    unittest.main()
