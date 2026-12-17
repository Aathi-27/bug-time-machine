"""The demo service: a tiny HTTP endpoint that can be made to crash on demand."""
from __future__ import annotations

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from btm.capture import CapturedError, capture_call  # noqa: E402
from demo.clients import PricingClient  # noqa: E402
from demo.handler import handle_order  # noqa: E402

APP = "demo-orders"
HANDLER_REF = "demo.handler:handle_order"


class Handler(BaseHTTPRequestHandler):
    server_version = "demo-orders/0.1"

    def _json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._json(200, {"ok": True})
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/orders":
            return self._json(404, {"error": "not found"})
        length = int(self.headers.get("content-length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            return self._json(400, {"error": "invalid json"})

        request = {
            "method": "POST",
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": body,
        }
        try:
            result = capture_call(
                handle_order,
                request,
                app=APP,
                handler_ref=HANDLER_REF,
                clients={"pricing": PricingClient()},
                git_commit=os.environ.get("GIT_COMMIT"),
            )
        except CapturedError as captured:
            print("capsule saved: %s (%d field(s) scrubbed)"
                  % (captured.capsule_id, captured.capsule["scrub_report"]["fields"]), flush=True)
            return self._json(500, {
                "error": "%s: %s" % (type(captured.original).__name__, captured.original),
                "capsule_id": captured.capsule_id,
                "replay_with": "btm replay %s" % captured.capsule_id,
            })
        return self._json(200, result)

    def log_message(self, fmt, *args):
        sys.stderr.write("%s\n" % (fmt % args))


def main():
    port = int(os.environ.get("PORT", "8080"))
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print("demo-orders listening on http://127.0.0.1:%d" % port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
