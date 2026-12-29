import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from export import load, write
from previews import folders, recent_frames, sync


def product(when, version='1.0.0'):
    return when.strftime('%Y/%m/') + 'v' + version + when.strftime(
        '/suncet_telescope_level3_%Y%m%d_%H%M%SZ_v') + version + '.jp2'


class PreviewTests(unittest.TestCase):
    def test_hourly_and_version_selection(self):
        start = datetime(2026, 12, 31, tzinfo=timezone.utc)
        last = start + timedelta(minutes=1799)
        paths = [product(start + timedelta(minutes=i)) for i in range(1800)]
        paths.extend([product(last,'1.10.0'), product(last,'1.9.0'), 'test/'+product(last)])
        window = recent_frames(paths)
        self.assertEqual(len(window),24)
        self.assertEqual(window[0]['time'],start.timestamp()+419*60)
        self.assertEqual(window[-1]['path'],product(last,'1.10.0'))
        self.assertEqual(recent_frames([],window),window)

    @patch('previews.listing')
    def test_month_rollover(self, listing):
        listing.side_effect = [['2026/','2027/'], ['01/'], ['v1.0.0/'], ['12/'], ['v2.0.0/']]
        self.assertEqual(list(folders(datetime(2027,1,5))),['2027/01/v1.0.0/','2026/12/v2.0.0/'])

    @patch('previews.folders', return_value=[])
    def test_empty_flight_archive(self, _):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            frame = 'test-20261009_001432-0.1.0.jpg'
            (out/'frames').mkdir()
            (out/'frames'/frame).touch()
            write(out/'media.json',dict(frames=[dict(test=True,image=frame)],testPsf='old'))
            sync(out)
            self.assertEqual(load(out/'media.json'),dict(frames=[]))
            self.assertFalse((out/'frames'/frame).exists())
