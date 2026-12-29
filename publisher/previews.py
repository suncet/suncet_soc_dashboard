"""Index public LASP Level 3 products and generate browser-sized previews."""
from datetime import datetime, timezone
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
import argparse
import re
from urllib.parse import urljoin
from urllib.request import urlopen
from PIL import Image
from export import PRODUCT, write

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
    links.feed(download(path,32*1024*1024).decode())
    for href in links.links:
        url=urljoin(BASE+path,href)
        if url.startswith(BASE+path):
            tail=url[len(BASE+path):]
            if re.fullmatch(pattern,tail):
                yield tail


def folders():
    for year in listing('','20[0-9]{2}/'):
        for month in listing(year,'(?:0[1-9]|1[012])/'):
            for version in listing(year+month,r'v\d+\.\d+\.\d+/'):
                yield year+month+version
    yield 'test/2026/10/v0.1.0/'


def preview(source, target):
    with Image.open(BytesIO(download(source,24*1024**2)),formats=['JPEG2000']) as image:
        if image.width*image.height>16000000:
            raise ValueError('Unexpected image dimensions')
        image.thumbnail((640,640))
        temp=target.with_suffix('.tmp')
        image.convert('RGB').save(temp,'JPEG',quality=86,optimize=True)
        temp.replace(target)


def sync(out):
    out.mkdir(parents=True, exist_ok=True)
    (out/'frames').mkdir(exist_ok=True)
    frames=[]
    psf=None
    for folder in folders():
        for name in listing(folder,r'[A-Za-z0-9_.-]+'):
            cal=re.fullmatch('level2_psf_calibration_([a-f0-9]{12})[.]json',name)
            if cal and folder.startswith('test/'):
                psf=cal[1]
            product=PRODUCT.fullmatch(name)
            if not product or product[1]!='3' or product[4]!='jp2':
                continue
            when=datetime.strptime(product[2],'%Y%m%d_%H%M%S').replace(tzinfo=timezone.utc)
            frame=('test-' if folder.startswith('test/') else '')+product[2]+'-'+product[3]+'.jpg'
            target=out/'frames'/frame
            if not target.exists():
                preview(folder+name,target)
            frames.append(dict(time=int(when.timestamp()),path=folder+name,image=frame,
                               version=product[3],test=folder.startswith('test/')))
    frames.sort(key=lambda f:(f['time'],tuple(map(int,f['version'].split('.')))))
    if not frames:
        raise ValueError('Empty archive. Retaining previous index.')
    write(out/'media.json',dict(frames=frames,testPsf=psf))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('output',type=Path)
    sync(parser.parse_args().output)
