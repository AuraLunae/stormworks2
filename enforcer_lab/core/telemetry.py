"""Receives telemetry from the test add-on over loopback HTTP and appends it to a file: telemetry.py <port> <file>"""
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import unquote

if len(sys.argv) != 3: raise SystemExit("usage: telemetry.py <port> <file>")
out = open(sys.argv[2], "a", buffering=1)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        out.write(unquote(self.path[1:]) + "\n"); self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")

    def log_message(self, *a): pass


HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
