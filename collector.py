"""Read-only Jetson probe. Sent on stdin to python3 over SSH. Standard library only."""
import configparser
import json
import math
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import time
from datetime import datetime, timezone

DATA = Path('/srv/suncet/data')
STATE = Path.home() / '.local/state/suncet'
SERVICES = ('uhf-s3', 'satnogs', 'dropbox-metadata', 'dropbox-products')
LEVELS = ('level0', 'level0_5', 'level1', 'level2', 'level3', 'level4')
RAW = {'.tm', '.uhf', '.bin', '.sctlm', '.ccsds', '.dat', '.raw', '.xband'}
WATCH = 'suncet-dropbox-products.path'


def systemctl(*args):
    return subprocess.run(['systemctl', '--user', '--no-pager', *args],
                          capture_output=True, text=True, check=True, timeout=5,
                          env=dict(os.environ, TZ='UTC', LC_ALL='C')).stdout


def service_status(units, timers, name, now):
    prefix = 'suncet-' + name
    service = units.get(prefix + '.service', {})
    timer = units.get(prefix + '.timer', {})
    upload = name == 'dropbox-products'
    watch = units.get(WATCH, {}).get('ActiveState') if upload else None
    result = service.get('Result')
    active = service.get('ActiveState')
    stamp = service.get('ExecMainExitTimestamp')
    end = None
    if stamp:
        try:
            end = datetime.strptime(stamp, '%a %Y-%m-%d %H:%M:%S UTC').replace(
                tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    upcoming = timers.get(prefix + '.timer')
    issues = []
    if timer.get('ActiveState') != 'active':
        issues.append('Timer inactive or missing')
    if upload and watch != 'active':
        issues.append('Product watcher inactive or missing')
    if service.get('LoadState') != 'loaded':
        status = 'Unknown'
    elif active == 'failed' or result not in ('success', None):
        status = 'Failed'
    elif active in ('active', 'activating', 'deactivating'):
        status = 'Running'
    elif not end or not result:
        status = 'Unknown'
    elif now - end > (2100 if upload else 26 * 3600):
        status = 'Overdue'
    else:
        status = 'Succeeded'
    if not upcoming and status != 'Running':
        issues.append('No next trigger reported')
    return dict(name=name, status=status, timer=timer.get('ActiveState'), watch=watch,
                state=active, result=result, code=service.get('ExecMainStatus'),
                last=end, next=upcoming, issues=issues)


def services():
    names = ['suncet-' + name + ext for name in SERVICES for ext in ('.timer', '.service')]
    fields = 'Id,LoadState,ActiveState,Result,ExecMainStatus,ExecMainExitTimestamp'
    blocks = systemctl('show', '--property=' + fields, *names, WATCH).strip().split('\n\n')
    units = {}
    for block in blocks:
        info = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        if 'Id' in info:
            units[info['Id']] = info
    rows = json.loads(systemctl('list-timers', '--all', '--output=json', 'suncet-*'))
    timers = {r['unit']: r['next'] / 1e6 for r in rows
              if r.get('next') and r['next'] < 10**16}
    return [service_status(units, timers, name, time.time()) for name in SERVICES]


def counters(name):
    if name == 'dropbox-products':
        root = STATE / 'rclone/automation'
        return {key: sum(f.name.endswith('.json') for f in (root / key).iterdir())
                for key in ('pending', 'completed')}
    if name == 'dropbox-metadata':
        base = DATA / 'metadata'
        return dict(files=sum(f.is_file() and not f.name.startswith('.') for f in base.iterdir()))
    uhf = name == 'uhf-s3'
    db = STATE / 'aws_uhf_sync/index.sqlite3' if uhf else DATA / 'level0/satnogs/telemetry.sqlite3'
    conn = sqlite3.connect(db.as_uri() + '?mode=ro', uri=True, timeout=1)
    try:
        if uhf:
            row = conn.execute("SELECT value FROM state WHERE key='last_success'").fetchone()
            values = json.loads(row[0]) if row else {}
            return {k: values.get(k) for k in ('versions_seen', 'downloaded', 'already_present')}
        totals = conn.execute('SELECT count(*), count(decoded_json), count(rejection) FROM receipts')
        return dict(zip(('receipts', 'accepted', 'rejected'), totals.fetchone()))
    finally:
        conn.close()


def storage(path, policy):
    stats = os.statvfs(path)
    total = stats.f_blocks * stats.f_frsize
    free = stats.f_bavail * stats.f_frsize
    severity = 'Unknown'
    if policy:
        severity = 'Normal'
        for level in ('warning', 'critical'):
            limit = level + '_free_'
            if (free < max(policy.getfloat(limit + 'gib') * 2**30,
                           total * policy.getfloat(limit + 'percent') / 100)
                    or stats.f_favail < max(policy.getint(limit + 'inodes'),
                                            stats.f_files * policy.getfloat(limit + 'inode_percent') / 100)):
                severity = level.title()
    return dict(total=total, free=free, status=severity)


def cpu_sample():
    with open('/proc/stat') as source:
        values = list(map(int, source.readline().split()[1:9]))
    return sum(values), sum(values[3:5])


def host_info():
    mem = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        k, value, *_ = line.split()
        mem[k.rstrip(':')] = int(value) * 1024
    temperatures = {}
    for zone in Path('/sys/class/thermal').glob('thermal_zone*'):
        try:
            temperatures[(zone / 'type').read_text().strip()] = float((zone / 'temp').read_text()) / 1000
        except (OSError, ValueError):
            continue
    try:
        gpu = float(Path('/sys/devices/platform/gpu.0/load').read_text()) / 10
    except (OSError, ValueError):
        gpu = None
    return dict(host=socket.gethostname(), uptime=float(Path('/proc/uptime').read_text().split()[0]),
                temp=temperatures.get('tj-thermal', temperatures.get('cpu-thermal')),
                memory=dict(total=mem['MemTotal'], free=mem['MemAvailable']), gpu=gpu)


def walk(base, warnings):
    def failed(_):
        warnings.add('Some data folders could not be read.')
    for folder, dirs, files in os.walk(base, onerror=failed):
        dirs[:] = [d for d in dirs if not d.startswith('.') and d not in
                   ('_tests', 'processing_manifests', 'pycache', '__pycache__', 'matplotlib')]
        yield Path(folder), files


def inventory(root, warnings):
    if not root.is_dir() or root.is_symlink():
        warnings.add(root.name + ' is unavailable.')
        return None
    groups = {}
    for folder, files in walk(root, warnings):
        parts = folder.relative_to(root).parts
        key = parts[0] if parts else root.name
        for name in files:
            if name.startswith('.') or name.endswith(('.tmp', '.lock', '.partial')) or '.partial.' in name:
                continue
            f = folder / name
            if root.name == 'level0' and f.suffix.lower() not in RAW:
                continue
            try:
                if f.is_symlink() or not f.is_file():
                    continue
                st = f.stat()
            except OSError:
                warnings.add('Some file sizes are unavailable.')
                continue
            g = groups.setdefault(key, dict(count=0, size=0, updated=0))
            g['count'] += 1
            g['size'] += st.st_size
            g['updated'] = max(g['updated'], st.st_mtime)
    return dict(count=sum(g['count'] for g in groups.values()),
                size=sum(g['size'] for g in groups.values()),
                groups=dict(sorted(groups.items(), key=lambda x: -x[1]['updated'])[:30]))


def run_entry(path, root, now):
    if path.stat().st_size > 32 * 2**20:
        raise ValueError('Oversized manifest')
    d = json.loads(path.read_bytes())
    relative = path.parent.parent.relative_to(root)
    area = next(iter(relative.parts), '')
    kind = str(d['run_kind'])[:100]
    scope = {'benchmarks': 'Benchmark', 'test_data': 'Test', 'processing_runs': 'Named',
             'synthetic': 'Test'}.get(area, 'Pipeline')
    if 'synthetic' in kind or '_tests' in relative.parts:
        scope = 'Test'
    stamp = datetime.fromisoformat(d['started_utc'].replace('Z', '+00:00')).timestamp()
    status = {'succeeded': 'Succeeded', 'failed': 'Failed', 'running': 'Running',
              'initialized': 'Starting'}.get(d['status'], 'Unknown')
    if status in ('Starting', 'Running') and now - stamp > 86400:
        status = 'Unconfirmed'
    duration = d.get('duration_seconds')
    if duration is not None and not math.isfinite(duration):
        duration = None
    return dict(id=str(d['run_id'])[:100], kind=kind, scope=scope, started=stamp,
                folder=str(relative), status=status, seconds=duration,
                inputs=len(d.get('inputs', [])), outputs=len(d.get('outputs', {}).get('created_or_modified', [])),
                version=str((d.get('resolved_configuration') or {}).get('version_pipeline') or ''),
                error=str((d.get('error') or {}).get('type') or '')[:100])


def runs(root, warnings):
    manifests = [root / 'processing_manifests']
    for name in (*LEVELS, 'processing_runs', 'test_data', 'benchmarks', 'synthetic'):
        base = root / name
        if base.is_dir() and not base.is_symlink():
            for folder, _ in walk(base, warnings):
                if (folder / 'processing_manifests').is_dir():
                    manifests.append(folder / 'processing_manifests')
    entries = []
    now = time.time()
    for directory in manifests:
        if directory.is_symlink():
            continue
        for path in directory.glob('processing_run_*.json'):
            if path.is_symlink():
                continue
            try:
                entries.append(run_entry(path, root, now))
            except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError, RecursionError):
                warnings.add('One or more run manifests were unreadable.')
    return sorted(entries, key=lambda r: -r['started'])


def snapshot():
    warnings = set()

    def read(label, fn):
        try:
            return fn()
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, configparser.Error,
                subprocess.SubprocessError):
            warnings.add(label + ' unavailable.')
            return None

    first = cpu_sample()
    start = time.monotonic()
    host = host_info()
    jobs = read('Service state', services)
    mounted = os.path.ismount(DATA.parent) and DATA.is_dir()
    if not mounted:
        warnings.add('SunCET data volume is missing or not mounted.')
    for job in jobs or []:
        name = job['name']
        job['counts'] = read(name + ' counts', lambda: counters(name)) if mounted else None
    policy = configparser.ConfigParser(interpolation=None)
    read('Storage policy', lambda: policy.read(Path.home() / '.config/suncet/soc_operations.ini'))
    for key, target in [('system', '/'), ('data', DATA)]:
        section = 'storage:' + key
        if key == 'data' and not mounted:
            host[key] = None
            continue
        host[key] = read(key + ' storage', lambda: storage(target, policy[section] if section in policy else None))
    time.sleep(max(0, 0.4 - (time.monotonic() - start)))
    second = cpu_sample()
    host['cpu'] = 100 * (1 - (second[1] - first[1]) / max(1, second[0] - first[0]))
    levels = [inventory(DATA / name, warnings) for name in LEVELS] if mounted else []
    records = runs(DATA, warnings) if mounted else []
    return dict(host=host, services=jobs, levels=levels, runs=records,
                warnings=sorted(warnings), sampled=time.time())


if __name__ == '__main__':
    print(json.dumps(snapshot(), allow_nan=False))
