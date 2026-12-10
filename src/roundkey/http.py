from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import urlsplit

from .gateway.service import Gateway


BUSINESS = {
    "/preview": "preview", "/stage": "stage", "/ingest": "ingest", "/status": "status",
    "/activate": "activate", "/floor": "set_floor", "/reserve": "reserve",
    "/search": "search", "/resume": "resume", "/close": "close_cursor",
    "/round": "register_round", "/rounds/verify": "verify_rounds", "/coverage": "coverage",
    "/audit": "audit", "/sessions": "sessions", "/inventory": "inventory",
}
SWEEPS = {
    "/sweep/setup": "sweep_setup", "/sweep/program": "sweep_program",
    "/sweep/capture": "sweep_capture", "/sweep/preview": "sweep_preview",
    "/sweep/recommend": "sweep_recommend",
    "/sweep/status": "sweep_status", "/sweep/finish": "sweep_finish",
    "/sweep/deliver": "sweep_deliver", "/sweep/export": "sweep_export",
}
BUSINESS.update(SWEEPS)
MAX_REQUEST = 2 * 1024 * 1024


def dispatch(method: str, path: str, payload: dict, location: str) -> tuple[int, dict]:
    try:
        if method == "GET" and path == "/healthz":
            with Gateway(location):
                return 200, {"ok": True}
        if method == "GET" and path == "/routes":
            return 200, {"GET": ["/healthz", "/routes"], "POST": sorted(BUSINESS)}
        if method == "POST" and path in BUSINESS:
            if not isinstance(payload, dict):
                raise ValueError("request must be an object")
            with Gateway(location) as gateway:
                return 200, getattr(gateway, BUSINESS[path])(**payload)
        return 404, {"error": "route not found"}
    except (ValueError, TypeError) as exc:
        return 400, {"error": str(exc)}
    except LookupError as exc:
        return 404, {"error": str(exc)}


def serve(location: str, host: str, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            self.send_json(*dispatch("GET", urlsplit(self.path).path, {}, location))

        def do_POST(self) -> None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_REQUEST:
                    raise ValueError("expected a non-empty JSON body within 2 MiB")
                payload = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeError) as exc:
                self.send_json(400, {"error": str(exc)})
                return
            self.send_json(*dispatch("POST", urlsplit(self.path).path, payload, location))

    with ThreadingHTTPServer((host, port), Handler) as server:
        server.serve_forever()
