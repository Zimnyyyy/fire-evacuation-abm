"""Local web server for step-by-step viewing of the simulation.

Run in PyCharm: right-click the file -> Run 'server', then open http://localhost:8000
(the browser opens automatically). Stop with the red square in PyCharm or Ctrl+C.

Only the Python standard library is used. Locally the model runs here, in CPython (faster than in
the browser). The same page also works without this server: published as static files (see
build_static.py) it runs the model in the visitor's browser with Pyodide. To test that mode
locally open http://localhost:8000/?mode=browser.

API (JSON) – implemented in simulation/webapi.py:
    GET  /api/config            group profiles, scenario presets, editable parameters
    POST /api/reset             {"scenario": str, "params": {...}, "seed": int (optional)} -> layout + state
                                without a seed every run gets a new random seed (printed in the console
                                so that an interesting run can be reproduced in run_simulation.py)
    POST /api/step              {"steps": int} -> state after advancing the model
    GET  /py_bundle.json        model source files for browser mode
"""
import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from simulation.webapi import Simulation, bundle_sources, clean

HOST, PORT = "127.0.0.1", 8000
WEB_DIR = Path(__file__).resolve().parent / "web"

SIM = None


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    def log_message(self, fmt, *args):      # keep the console quiet (one line per request is noise)
        pass

    def _json(self, data, status=HTTPStatus.OK):
        payload = json.dumps(clean(data)).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length) or b"{}") if length else {}

    def end_headers(self):
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def _answer(self, path, body):
        try:
            return self._json(SIM.handle(path, body))
        except KeyError:
            return self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
        except (ValueError, TypeError) as exc:
            return self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/py_bundle.json":
            return self._json(bundle_sources())
        if path.startswith("/api/"):
            return self._answer(path, {})
        return super().do_GET()

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            body = self._body()
        except ValueError as exc:
            return self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        return self._answer(path, body)


def main(open_browser=True):
    global SIM
    SIM = Simulation()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Simulation server running at {url}  (stop: Ctrl+C or the red square in PyCharm)")
    if open_browser:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
