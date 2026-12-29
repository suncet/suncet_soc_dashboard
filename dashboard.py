"""Local, read-only SunCET monitor. Browser requests cannot select SSH targets."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import threading
import time
import webbrowser

BASE = Path(__file__).resolve().parent
FILES = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
         '/style.css': ('style.css', 'text/css'), '/sun.svg': ('sun.svg', 'image/svg+xml')}


def collect(args):
    if args.local:
        from collector import snapshot
        return snapshot()
    cmd = ['ssh', '-T', '-oBatchMode=yes', '-oConnectTimeout=7', '-oStrictHostKeyChecking=yes',
           '-oClearAllForwardings=yes', '-oForwardAgent=no']
    if args.identity:
        cmd.extend(['-oIdentitiesOnly=yes', '-i', str(args.identity.expanduser())])
    cmd.extend(['--', args.host, 'python3', '-B', '-'])
    result = subprocess.run(cmd, input=(BASE / 'collector.py').read_bytes(),
                            capture_output=True, timeout=22, check=True)
    data = json.loads(result.stdout)
    if not isinstance(data, dict) or not all(k in data for k in ('host', 'sampled', 'services', 'levels', 'runs')):
        raise ValueError('Invalid probe response')
    return data


class Monitor:
    def __init__(self, args):
        self.args = args
        self.lock = threading.Lock()
        self.last = None
        self.error = None
        self.expires = 0

    def get(self):
        with self.lock:
            if time.monotonic() >= self.expires:
                try:
                    self.last = collect(self.args)
                    self.error = None
                except subprocess.CalledProcessError as exc:
                    if b'Permission denied' in exc.stderr:
                        self.error = 'SSH authentication failed. Check your identity file or SSH agent.'
                    elif b'Host key verification failed' in exc.stderr:
                        self.error = 'SSH could not verify the Jetson host key.'
                    elif exc.returncode == 255:
                        self.error = 'Cannot reach the Jetson over SSH. Check the SOC network or VPN.'
                    else:
                        self.error = 'The Jetson collector failed. Check Python and the data mount.'
                except subprocess.TimeoutExpired:
                    self.error = 'The Jetson did not respond within 22 seconds.'
                except (OSError, ValueError, KeyError, TypeError):
                    self.error = 'Unable to read a valid Jetson snapshot. Check the monitor configuration.'
                self.expires = time.monotonic() + 5
            return {'data': self.last, 'error': self.error}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        port = self.server.server_port
        if self.headers.get('Host') not in {f'127.0.0.1:{port}', f'localhost:{port}'}:
            return self.send_error(403)
        if self.headers.get('Sec-Fetch-Site') == 'cross-site' and self.path != '/':
            return self.send_error(403)
        if self.path == '/api/status':
            body = json.dumps(self.server.monitor.get(), allow_nan=False).encode()
            mime = 'application/json'
        elif self.path in FILES:
            name, mime = FILES[self.path]
            body = (BASE / 'web' / name).read_bytes()
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    settings = BASE / 'operator.local.json'
    opts = json.loads(settings.read_text()) if settings.exists() else {}
    parser.add_argument('--host', default=opts.get('host'))
    parser.add_argument('-i', '--identity', type=Path, default=opts.get('identity'))
    parser.add_argument('--local', action='store_true', help='Read directly on the Jetson')
    parser.add_argument('--port', type=int, default=8060)
    parser.add_argument('--open', action='store_true', help='Open the dashboard in a browser')
    args = parser.parse_args()
    if not args.local and (not args.host or args.host.startswith('-')):
        parser.error('Provide --host or configure operator.local.json')
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        server.monitor = Monitor(args)
        url = f'http://127.0.0.1:{server.server_port}/'
        print('SunCET SOC dashboard at', url, flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
