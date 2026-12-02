"""HTTP sensor/scan export — JSON endpoints for benchmark pipelines and
dashboards. Stdlib only. CORS enabled for browser dashboards.

  GET /              index (text)
  GET /healthz       ok (text)
  GET /scan.json     one-shot hardware summary tree
  GET /sensors.json  live sensors grouped: {group: [{name,unit,value,min,avg,max}]}
  GET /sensors.csv   current sensor table
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

INDEX = ("openhwinfo — endpoints:\n"
         "  /scan.json     hardware summary\n"
         "  /sensors.json  live sensors (value/min/avg/max)\n"
         "  /sensors.csv   current sensor table\n"
         "  /healthz       ok\n")


class _Handler(BaseHTTPRequestHandler):
    sampler = None

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, OSError):
            pass

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        s = _Handler.sampler
        if s is None:
            self._send(503, "not sampling yet\n", "text/plain")
            return
        if path == "/healthz":
            self._send(200, "ok\n", "text/plain")
        elif path == "/scan.json":
            self._send(200, json.dumps(s.scan(), indent=1))
        elif path == "/sensors.json":
            out = {"_ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                   "_tick": s.tick, "_host": s.scan().get(
                       "Computer", {}).get("Hostname", "")}
            for group, items in s.groups().items():
                out[group] = [
                    {"name": x.name, "unit": x.unit, "value": x.value,
                     "min": x.vmin, "avg": x.avg, "max": x.vmax}
                    for x in items if x.value is not None]
            self._send(200, json.dumps(out, indent=1))
        elif path == "/sensors.csv":
            rows = ["group,name,unit,value,min,avg,max"]
            for sid in s.order:
                x = s.sensors[sid]
                if x.value is None:
                    continue
                avg = f"{x.avg:.3f}" if x.avg is not None else ""
                rows.append(f"{x.group},{x.name},{x.unit},"
                            f"{x.value},{x.vmin},{avg},{x.vmax}")
            self._send(200, "\n".join(rows) + "\n", "text/csv")
        elif path == "/":
            self._send(200, INDEX, "text/plain")
        else:
            self._send(404, "not found\n", "text/plain")

    def log_message(self, fmt, *args):
        pass


def run_serve(host="0.0.0.0", port=18080, interval=1.0):
    from .sampler import Sampler
    s = Sampler(interval)
    s.scan()
    _Handler.sampler = s

    def loop():
        while True:
            try:
                s.update()
            except Exception:
                pass
            time.sleep(interval)

    threading.Thread(target=loop, daemon=True).start()
    httpd = ThreadingHTTPServer((host, port), _Handler)
    print(f"openhwinfo serve — http://{host}:{port}/sensors.json "
          f"(interval {interval}s, ctrl-c to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()
    return 0
