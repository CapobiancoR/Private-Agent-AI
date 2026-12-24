"""Local port that OpenCode uses as its model: forwards to the one chosen in the app.

The provider's key stays here: OpenCode only knows a token valid on this computer.
"""

import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import providers

TOKEN = Path(__file__).resolve().parent.parent / "coding-state" / "proxy.token"
PORT = 8092


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, message):
        data = json.dumps({"error": {"message": message}}).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        try:
            expected = TOKEN.read_text(encoding="ascii").strip() if TOKEN.exists() else ""
            given = self.headers.get("Authorization", "").removeprefix("Bearer ")
            if not expected or not secrets.compare_digest(given, expected):
                return self.reply(401, "non autorizzato")
            length = int(self.headers.get("Content-Length", "0"))
            if self.path != "/v1/chat/completions" or not 0 < length <= 8_000_000:
                return self.reply(404, "invalid request")
            payload = json.loads(self.rfile.read(length))
            with providers.open_chat(payload, timeout=3600) as response:
                self.send_response(response.status)
                self.send_header("Content-Type", response.headers.get("Content-Type", "application/json"))
                self.end_headers()
                while chunk := response.read1(65536):
                    self.wfile.write(chunk)
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except providers.ProviderError as exc:
            self.reply(502, str(exc))


def serve():
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
