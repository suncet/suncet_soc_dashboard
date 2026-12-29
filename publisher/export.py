"""Build a public SOC snapshot from a local SunCET data tree. No network writes."""
import argparse
import configparser
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time

from telemetry import read_sources, track_inputs

VERSION = re.compile(r'[0-9]+(?:\.[0-9]+){0,3}(?:dev[0-9]*)?')
FOLDER = r'(?:test/)?20\d\d/(?:0[1-9]|1[0-2])/v\d+\.\d+\.\d+/'
PRODUCT = re.compile(r'suncet_telescope_level([123])_(\d{8}_\d{6})Z_v(\d+\.\d+\.\d+)\.(fits|jp2|json)')
LEVELS = ['0.5', '1', '2', '3', '4']
FIELDS = {'version_pipeline':'schema', 'version_bus':'bus', 'version_csie':'csie',
          'version_dsps':'dsps', 'version_data':'data', 'version_calibration':'calibration',
          'version_psf':'psf', 'version_software':'software'}
KINDS = {'make_level0_5':'Level 0.5', **{'make_level'+v:'Level '+v for v in LEVELS[1:]},
         'benchmark_level3_passthrough':'Level 3', 'synthetic_dropbox_completion_test':'Transfer test',
         'suncet_processor':'Pipeline'}


def load(path):
    if path.is_symlink() or path.stat().st_size > 64*1024**2:
        raise ValueError('Unexpected input')
    return json.loads(path.read_bytes())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False)+'\n')
    tmp.replace(path)


def timestamp(value):
    if not value:
        return None
    date = datetime.fromisoformat(value.replace('Z','+00:00'))
    if not date.tzinfo:
        raise ValueError('UTC offset required')
    return int(date.timestamp())


def versions(config, software=None, release=None):
    values = {target:str(config[key]) for key,target in FIELDS.items() if config.get(key)}
    if software:
        values['software'] = software
    if release:
        values['data'] = release.get('data_product_version','')
    name = str(config.get('base_metadata_filename','') or (release or {}).get('metadata_definition',''))
    match = re.search(r'definition_v([\d.]+(?:dev\d*)?)-',name)
    if match:
        values['metadata'] = match[1]
    return {k:v for k,v in values.items() if isinstance(v,str) and VERSION.fullmatch(v)}


def configured(path):
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(path)
    base = path.parents[2]
    source = base / 'version'
    packages = list(base.glob('suncet-*.dist-info/METADATA'))
    software = None
    if source.is_file():
        software = source.read_text().strip()
    elif len(packages) == 1:
        software = next((s[9:] for s in packages[0].read_text().splitlines() if s.startswith('Version: ')),None)
    release = path.with_name('data_release.json')
    return versions(dict(cfg['structure']), software, load(release) if release.exists() else None)


def plan(path):
    """Only explicitly public X-band identifiers, times and imaging windows leave the SOC."""
    if not path or not path.exists():
        return None, {}
    doc = load(path)
    result, links = {}, {}
    for item in doc['passes']:
        key = item['id']
        if not re.fullmatch(r'XB-[0-9]{1,16}',key) or key in result:
            raise ValueError('Nonunique public pass ID')
        p = {'id':key,'start':timestamp(item['start']),'end':timestamp(item['end']),
             'received':timestamp(item.get('received')), 'process':timestamp(item.get('process')),
             'levels':[v for v in LEVELS if v in item.get('levels',[])]}
        if not 0 < p['end']-p['start'] <= 86400:
            raise ValueError('Invalid window')
        if item.get('cancelled') is True:
            p['cancelled'] = True
        expected = item.get('expected_images')
        if expected is None and item.get('nominal_windows'):
            # Only include confirmed, non-overlapping acquisition windows. A pass
            # is not an observing window. Omit safe mode and non-nominal periods.
            expected, previous = 0, 0
            for a,b in item['nominal_windows']:
                start,end = timestamp(a), timestamp(b)
                if previous > start or end <= start or (end-start)%60:
                    raise ValueError('Expected whole minutes of nominal imaging')
                previous = end
                expected += (end-start)//60
        if type(expected) is int and 0 <= expected < 10000000:
            p['expected'] = expected
        for rid in item.get('runs',[]):
            if rid in links:
                raise ValueError('Ambiguous pass match')
            links[rid] = p
        result[key] = p
    return list(result.values()), links


def publications(data, warnings):
    products = {}
    for path in sorted((data/'transfer_logs/lasp_publication').glob('publish-*.json')):
        try:
            d = load(path)
            if (d.get('mode'),d.get('status')) != ('execute','succeeded'):
                continue
            finished = timestamp(d['finished_utc'])
            for item in d['items']:
                if item['status'] not in ('published','unchanged','adopted'):
                    continue
                remote = item['remote_path'].removeprefix('/suncet_data/').lstrip('/')
                name = remote.split('/')[-1]
                folder = remote[:-len(name)] if name else ''
                if finished and re.fullmatch(FOLDER,folder) and PRODUCT.fullmatch(name):
                    products.setdefault((name,item['sha256']), (folder,finished))
        except (KeyError,ValueError,OSError,TypeError,AttributeError):
            warnings.add('publication')
    return products


def normalize(d, scope, links, products, now):
    rid = d['run_id']
    kind = d['run_kind']
    start = timestamp(d['started_utc'])
    if not start:
        raise ValueError('Missing time')
    status = {'succeeded':'Succeeded','failed':'Failed','running':'Processing',
              'initialized':'Queued','partial':'Partial','warning':'Partial'}.get(d['status'],'Unknown')
    if status in ('Processing','Queued') and now-start>86400:
        status='Unconfirmed'
    if kind.startswith('synthetic'):
        scope='Test'
    p = links.get(rid)
    images, published, calibrations = set(), {}, set()
    for f in (d.get('outputs') or {}).get('created_or_modified',[]):
        name = Path(f['path']).name
        psf = re.fullmatch(r'level2_psf_calibration_([a-f0-9]{12})[.]json',name)
        if psf:
            calibrations.add(psf[1])
        product = PRODUCT.fullmatch(name)
        if name.lower().endswith('.fits') and (product or re.match(r'image_\d+',name)
                                              or '_level' in name.lower()):
            images.add(product[2] if product else name)
        receipt = products.get((name,f.get('sha256')))
        if receipt and receipt[1] >= start:
            published[receipt[0]] = max(published.get(receipt[0],0),receipt[1])
    if p and kind not in ('make_level4','synthetic_dropbox_completion_test') and status=='Succeeded' and p.get('expected') is not None and len(images) < p['expected']:
        status='Partial'
    config = d.get('resolved_configuration') or {}
    ver = versions(config,(d.get('packages') or {}).get('suncet'))
    if len(calibrations)==1:
        ver['psf'] = next(iter(calibrations))
    return dict(id=hashlib.sha256(rid.encode()).hexdigest()[:16],scope=scope,
                stage=KINDS.get(kind,'Processing'),start=start,end=timestamp(d.get('finished_utc')),
                status=status,images=len(images),versions=ver,folders=sorted(published),
                published=max(published.values(),default=None),passId=p['id'] if p else None)


def manifests(data,warnings):
    def failed(_):
        warnings.add('manifest')
    for base in ['processing_manifests','level0','level0_5','level1','level2','level3','level4',
                 'test_data','benchmarks','processing_runs','synthetic']:
        root = data/base
        if root.is_symlink() or not root.is_dir():
            continue
        scope={'test_data':'Test','benchmarks':'Benchmark','synthetic':'Test',
               'processing_runs':'Named'}.get(base,'Pipeline')
        for folder,dirs,files in os.walk(root,onerror=failed):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('pycache','__pycache__','_tests')]
            if Path(folder).name=='processing_manifests':
                for name in files:
                    if name.startswith('processing_run_') and name.endswith('.json'):
                        yield Path(folder)/name,scope
                dirs.clear()


def snapshot(data, config, schedule, previous=None):
    previous = previous or {}
    warnings = set()
    now = int(time.time())
    if not (data/'level0').is_dir():
        raise RuntimeError('SunCET data not mounted')
    try:
        planned, links = plan(schedule)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        planned,links=None,{}
        warnings.add('schedule')
    try:
        current = configured(config)
    except (OSError,ValueError,KeyError,configparser.Error):
        current={}
        warnings.add('versions')
    products = publications(data,warnings)
    history = {r['id']:r for r in previous.get('runs',[])}
    known = {p['id']:p for p in previous.get('passes',[]) if p['end']<now}
    known.update({p['id']:p for p in planned or []})
    inputs = {}
    for f,scope in manifests(data,warnings):
        try:
            manifest = load(f)
            row = normalize(manifest,scope,links,products,now)
            track_inputs(manifest,row,inputs)
            old = history.get(row['id'])
            if old and not row['passId']:
                row['passId']=old['passId']
            if old and old['published'] and not row['published']:
                row.update(published=old['published'],folders=old['folders'])
            history[row['id']]=row
        except (ValueError,TypeError,OSError,KeyError,AttributeError,OverflowError):
            warnings.add('manifest')
    for row in history.values():
        if row['status'] in ('Processing','Queued') and now-row['start']>86400:
            row['status']='Unconfirmed'
    telemetry = read_sources(data,inputs,now)
    return dict(schema=1, heartbeat=now, versions=current, schedule=planned is not None,
                telemetry=telemetry,
                passes=sorted(known.values(),key=lambda p:p['start']), warnings=sorted(warnings),
                runs=sorted(history.values(),key=lambda r:(-r['start'],r['id'])))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--data',type=Path,default=Path('/srv/suncet/data'))
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--schedule',type=Path,default=Path('/srv/suncet/data/soc/public_passes.json'))
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    file=args.output
    doc=snapshot(args.data,args.config,args.schedule,load(file) if file and file.exists() else None)
    if file:
        write(file,doc)
    else:
        print(json.dumps(doc))
