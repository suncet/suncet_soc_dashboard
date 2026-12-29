"""Public aggregates from the Jetson's two daily collectors. No raw rows leave the host."""
from contextlib import closing
from datetime import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess


def instant(value):
    if value is None:
        return None
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Missing time zone')
    return int(parsed.timestamp())


def collector_states():
    fields = 'Id,LoadState,ActiveState,Result'
    try:
        text = subprocess.run(
            ['systemctl', '--user', '--no-pager', 'show', '--property='+fields,
             'suncet-satnogs.timer', 'suncet-satnogs.service',
             'suncet-uhf-s3.timer', 'suncet-uhf-s3.service'],
            capture_output=True, text=True, timeout=5, check=True,
            env=dict(os.environ, LC_ALL='C')).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    units = {}
    for block in text.strip().split('\n\n'):
        fields = dict(line.split('=',1) for line in block.splitlines() if '=' in line)
        if fields.get('LoadState') == 'loaded':
            units[fields.get('Id')] = fields
    return units


def health(name, units, last, now):
    service = units.get('suncet-'+name+'.service', {})
    timer = units.get('suncet-'+name+'.timer', {})
    active = service.get('ActiveState')
    if active == 'failed' or service.get('Result') not in (None, 'success'):
        return 'Failed'
    if timer.get('ActiveState') not in (None, 'active'):
        return 'Timer off'
    if active in ('activating','active','deactivating'):
        return 'Polling'
    if not last:
        return 'No checkpoint'
    if now-last > 26*3600:
        return 'Overdue'
    if last > now+60 or not timer or not service or service.get('Result')!='success':
        return 'Unconfirmed'
    return 'On schedule'


def satnogs(db, last):
    # SatNOGS timestamp is reception time. received_at is the Jetson's first
    # database insertion for a receipt. A later duplicate pull changes neither.
    rows = db.execute("""
        SELECT json_extract(raw_json,'$.timestamp'), received_at,
               decoded_json IS NOT NULL, rejection IS NOT NULL
        FROM receipts
    """)
    total = decoded = rejected = 0
    latest = saved = None
    outcomes = set()
    for stamp, received, ok, reject in rows:
        total += 1
        decoded += ok
        rejected += reject
        t = instant(stamp)
        inserted = instant(received)
        if t is None or inserted is None:
            raise ValueError('Missing receipt time')
        saved = max(saved or inserted, inserted)
        if latest is None or t > latest:
            outcomes.clear()
            latest = t
        if t == latest:
            outcomes.add('Rejected' if reject else 'Decoded' if ok else 'Pending')
    status = 'No data' if not total else next(iter(outcomes)) if len(outcomes)==1 else 'Partial'
    return dict(source=latest, stored=saved, pull=instant(last), total=total,
                decoded=decoded, rejected=rejected, status=status)


def uhf(db, last, inputs):
    summary = json.loads(last) if last else {}
    latest = saved = None
    total = processed = test_only = 0
    outcomes = set()
    latest_runs = set()
    for row, in db.execute('SELECT receipt_json FROM objects'):
        item = json.loads(row)
        t = instant(item['last_modified'])
        received = instant(item['finished_utc'])
        if t is None or received is None:
            raise ValueError('Missing delivery time')
        saved = max(saved or received, received)
        matches = [r for r in inputs.get(item['sha256'], []) if r['start'] >= received]
        valid = [r for r in matches if r['scope'] in ('Pipeline','Named')]
        success = [r for r in valid if r['status']=='Succeeded' and r['end']]
        tests = any(r['status']=='Succeeded' and r['scope']=='Test' for r in matches)
        total += 1
        processed += bool(success)
        test_only += bool(tests and not success)
        if latest is None or t > latest:
            latest = t
            outcomes.clear()
            latest_runs.clear()
        if t == latest:
            # Multiple versions may have the same source timestamp. Keep the
            # latest attempt visible even when a previous one succeeded.
            if valid:
                r = max(valid, key=lambda r:(r['start'], r['end'] or 0))
                result = r['status']
                if result == 'Succeeded':
                    result = 'Processed' if r['end'] else 'Unconfirmed'
                outcomes.add(result)
                latest_runs.add(r['id'])
            else:
                outcomes.add('Test only' if tests else 'No match')
    status = 'No data' if not total else next(iter(outcomes)) if len(outcomes)==1 else 'Partial'
    return dict(source=latest, stored=saved, pull=instant(summary.get('finished_utc')),
                total=total, processed=processed, testOnly=test_only,
                status=status, runs=sorted(latest_runs))


def track_inputs(manifest, run, inputs):
    if manifest['run_kind'] not in ('make_level0_5','suncet_processor'):
        return
    if run['scope']=='Benchmark':
        return
    for item in manifest.get('inputs') or []:
        digest = item.get('sha256') if isinstance(item,dict) else None
        if isinstance(digest,str) and re.fullmatch('[a-f0-9]{64}',digest):
            inputs.setdefault(digest,[]).append(run)


def read_sources(data, inputs, now, state=None, units=None):
    if units is None:
        units = collector_states()
    state = state or Path.home()/'.local/state/suncet'
    result = {}
    for key,name,path in [('satnogs','satnogs',data/'level0/satnogs/telemetry.sqlite3'),
                          ('uhf','uhf-s3',state/'aws_uhf_sync/index.sqlite3')]:
        try:
            if path.is_symlink():
                raise ValueError('Invalid database path')
            with closing(sqlite3.connect(path.absolute().as_uri()+'?mode=ro',uri=True,timeout=1)) as db:
                db.execute('BEGIN')
                row = db.execute("SELECT value FROM state WHERE key='last_success'").fetchone()
                last = row[0] if row else None
                record = satnogs(db,last) if key=='satnogs' else uhf(db,last,inputs)
            record['collector'] = health(name,units,record['pull'],now)
            result[key] = record
        except (sqlite3.Error, OSError, ValueError, AttributeError, KeyError, TypeError, OverflowError):
            result[key] = dict(collector='Unavailable',status='Unknown')
    return result
