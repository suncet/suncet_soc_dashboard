"""Index public LASP Level 3 products and generate browser-sized previews."""
import codecs
from datetime import datetime, timedelta, timezone
import fcntl
import os
from html.parser import HTMLParser
from io import BytesIO
from itertools import chain
from pathlib import Path
import argparse
import re
from urllib.parse import urljoin
from urllib.request import urlopen
from PIL import Image
from export import PRODUCT, load, write

BASE = 'https://lasp.colorado.edu/data/store/suncet/'


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]

    def handle_starttag(self, tag, attrs):
        if tag=='a' and 'href' in dict(attrs):
            self.links.append(dict(attrs)['href'])


def download(relative, limit=8*1024*1024):
    with urlopen(BASE+relative,timeout=15) as res:
        if not res.url.startswith(BASE):
            raise ValueError('Unexpected LASP redirect')
        body=res.read(limit+1)
        if len(body)>limit:
            raise ValueError('Response too large')
        return body


def listing(path, pattern):
    links=Links()
    # Directory listings can cover a full month of one-minute products.
    decoder = codecs.getincrementaldecoder('utf-8')()
    with urlopen(BASE+path, timeout=20) as response:
        if not response.url.startswith(BASE):
            raise ValueError('Unexpected LASP redirect')
        remaining = 256*1024**2
        while True:
            chunk = response.read(65536)
            remaining -= len(chunk)
            if remaining < 0:
                raise ValueError('LASP listing too large')
            links.feed(decoder.decode(chunk, final=not chunk))
            if not chunk:
                links.close()
            for href in links.links:
                url = urljoin(BASE+path, href)
                if url.startswith(BASE+path):
                    tail = url[len(BASE+path):]
                    if re.fullmatch(pattern, tail):
                        yield tail
            links.links.clear()
            if not chunk:
                return


def folders(now):
    # The archive includes empty, pre-created future months.
    previous = now.replace(day=1) - timedelta(days=1)
    years = set(listing('', '20[0-9]{2}/'))
    for date in (now, previous):
        year, month = date.strftime('%Y/'), date.strftime('%m/')
        if year in years and month in listing(year, '(?:0[1-9]|1[012])/'):
            for version in listing(year+month, r'v\d+\.\d+\.\d+/'):
                yield year+month+version


def preview(source, target):
    with Image.open(BytesIO(download(source,24*1024**2)),formats=['JPEG2000']) as image:
        if image.width*image.height>16000000:
            raise ValueError('Unexpected image dimensions')
        image.thumbnail((640,640))
        temp=target.with_suffix('.tmp')
        image.convert('RGB').save(temp,'JPEG',quality=86,optimize=True)
        temp.replace(target)


FRAME = re.compile(r'(?:test-)?\d{8}_\d{6}-\d+\.\d+\.\d+\.jpg')


def recent_frames(paths, prior=()):
    hourly = {}
    previous = (f['path'] for f in prior if not f.get('test'))
    for path in chain(previous, paths):
        folder, name = path.rsplit('/', 1)
        product = PRODUCT.fullmatch(name)
        if not product or product[1]!='3' or product[4]!='jp2':
            continue
        when = datetime.strptime(product[2],'%Y%m%d_%H%M%S').replace(tzinfo=timezone.utc)
        if folder != when.strftime('%Y/%m/')+'v'+product[3]:
            continue
        key = int(when.timestamp()) // 3600
        rank = (when, tuple(map(int, product[3].split('.'))))
        if key not in hourly or rank > hourly[key][0]:
            frame = product[2]+'-'+product[3]+'.jpg'
            hourly[key] = rank, dict(time=int(when.timestamp()),path=path,
                                      image=frame,version=product[3])
    return [hourly[k][1] for k in sorted(hourly)[-24:]]


def sync(out):
    directory = out/'frames'
    directory.mkdir(parents=True, exist_ok=True)
    index = out/'media.json'
    prior = load(index)['frames'] if index.exists() else []
    paths = (folder+name for folder in folders(datetime.now(timezone.utc))
             for name in listing(folder, r'[A-Za-z0-9_.-]+'))
    frames = recent_frames(paths, prior)
    for f in frames:
        target = directory/f['image']
        if not target.exists():
            preview(f['path'],target)
    # Synchronize the small index swap and cache eviction with publish.sh.
    handle = os.open(out, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        write(index, dict(frames=frames))
        keep = {f['image'] for f in frames}
        for target in directory.glob('*.jpg'):
            if FRAME.fullmatch(target.name) and target.name not in keep:
                target.unlink()
    finally:
        os.close(handle)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    sync(parser.parse_args().output)
