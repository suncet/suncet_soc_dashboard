"""Loopback preview of the Pages site, including a private GitHub feed."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import subprocess
import threading
import time
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
FILES = {'/':'index.html','/app.js':'app.js','/style.css':'style.css','/suncet.png':'suncet.png',
         '/suncet-main.png':'suncet-main.png','/suncet-white.png':'suncet-white.png'}
MIME = {'.html':'text/html','.css':'text/css','.js':'text/javascript',
        '.png':'image/png','.jpg':'image/jpeg','.json':'application/json'}
LOCK = threading.Lock()


def git(*args):
    return subprocess.run(['git',*args],cwd=ROOT,check=True,capture_output=True,timeout=18).stdout


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        port=self.server.server_port
        if self.headers.get('Host') not in {f'127.0.0.1:{port}',f'localhost:{port}'}:
            return self.send_error(403)
        path=self.path.split('?')[0]
        if self.headers.get('Sec-Fetch-Site')=='cross-site' and path!='/':
            return self.send_error(403)
        try:
            if path in FILES:
                name=FILES[path]
                data=(ROOT/'docs'/name).read_bytes()
            elif re.fullmatch(r'/feed/((status|media)\.json|frames/(test-)?\d{8}_\d{6}-\d+\.\d+\.\d+\.jpg)',path):
                name=path[6:]
                if name=='status.json':
                    with LOCK:
                        if time.monotonic()>self.server.next_update:
                            git('fetch','--no-tags','origin','refs/heads/feed:refs/remotes/origin/feed')
                            self.server.next_update=time.monotonic()+45
                data=git('show','refs/remotes/origin/feed:'+name)
            else:
                return self.send_error(404)
        except (subprocess.SubprocessError,OSError):
            return self.send_error(503)
        self.send_response(200)
        self.send_header('Content-Type',MIME[Path(name).suffix])
        self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(data)

    def log_message(self,*args):
        pass


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8061)
    parser.add_argument('--open',action='store_true')
    args=parser.parse_args()
    with ThreadingHTTPServer(('127.0.0.1',args.port),Handler) as server:
        server.next_update=0
        url=f'http://127.0.0.1:{server.server_port}/'
        print(url,flush=True)
        if args.open:
            webbrowser.open(url)
        server.serve_forever()
