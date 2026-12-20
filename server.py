"""
DroughtWatch - Phase 6 dev server.
Serves index.html and forwards /geoserver/... to GeoServer, so the browser
only talks to one address (no CORS problems).

Run:  python server.py     then open  http://localhost:8000
Standard library only.
"""
import os
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

GEOSERVER = "http://localhost:8080"
PORT = 8000
os.chdir(os.path.dirname(os.path.abspath(__file__)))


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if not self.path.startswith("/geoserver/"):
            return super().do_GET()
        try:
            with urllib.request.urlopen(GEOSERVER + self.path, timeout=120) as r:
                body = r.read()
                self.send_response(r.status)
                self.send_header("Content-Type", r.headers.get("Content-Type", "application/octet-stream"))
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
        except urllib.error.HTTPError as e:
            body = e.read()
            self.send_response(e.code)
            self.send_header("Content-Type", e.headers.get("Content-Type", "text/plain"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as e:
            self.send_error(502, f"GeoServer not reachable: {e}")


print(f"Open http://localhost:{PORT}   (GeoServer must be running on {GEOSERVER})")
ThreadingHTTPServer(("", PORT), Handler).serve_forever()
