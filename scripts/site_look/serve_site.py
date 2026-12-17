"""The site on this computer, as it is in the repo: python scripts/site_look/serve_site.py [port] [folder]  ->  http://localhost:8472/
gallery.json is made by the deploy job; here the live one is passed through, so the tour pages show real tours."""
import sys, urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SITE = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else Path(__file__).resolve().parents[2] / 'site'
LIVE = 'https://anasrazy-namma.static.hf.space/gallery.json'


class Page(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, '.js': 'text/javascript', '.webp': 'image/webp', '.woff2': 'font/woff2'}

    def end_headers(self): self.send_header('Cache-Control', 'no-store'); super().end_headers()

    def log_message(self, *a): pass

    def do_GET(self):
        if self.path.split('?')[0] != '/gallery.json' or (SITE / 'gallery.json').is_file(): return super().do_GET()
        try: body, code = urllib.request.urlopen(LIVE, timeout=15).read(), 200
        except OSError: body, code = b'', 502
        self.send_response(code); self.send_header('Content-Type', 'application/json'); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)


class Server(ThreadingHTTPServer): request_queue_size = 64      # the pictures of the walk are asked for six at a time


if __name__ == '__main__': Server(('127.0.0.1', int(sys.argv[1]) if len(sys.argv) > 1 else 8472), partial(Page, directory=str(SITE))).serve_forever()
