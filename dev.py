#!/usr/bin/env python3
"""
Serveur de test local : fait tourner exactement le même code que sur Vercel.
    python3 dev.py            -> http://localhost:8080
Sans variables Upstash, les données sont enregistrées dans data/db.json.
"""
import importlib.util
import os
from http.server import ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")
spec = importlib.util.spec_from_file_location("api_index", os.path.join(ROOT, "api", "index.py"))
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)

TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".js": "application/javascript; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
         ".svg": "image/svg+xml", ".webp": "image/webp", ".ico": "image/x-icon", ".webmanifest": "application/manifest+json"}


class DevHandler(api.handler):
    def do_GET(self):
        if self.path.startswith("/api/"):
            return super().do_GET()
        rel = self.path.split("?")[0].split("#")[0]
        rel = "index.html" if rel == "/" else rel.lstrip("/")
        path = os.path.realpath(os.path.join(PUBLIC, rel))
        if not path.startswith(PUBLIC + os.sep) or not os.path.isfile(path):
            self.send_error(404)
            return
        with open(path, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(path)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print("Caffe Bella Vista (local) : http://localhost:%d  — gérant : /gerant.html" % port)
    ThreadingHTTPServer(("0.0.0.0", port), DevHandler).serve_forever()
