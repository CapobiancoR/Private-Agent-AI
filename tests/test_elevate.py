import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
os.environ["PA_ELEVATE_DIR"] = tempfile.mkdtemp()
import elevate_service as svc


def call(port, path, body):
    try:
        with urlopen(Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(), {"Content-Type": "application/json"})) as r:
            return r.status, json.loads(r.read())
    except Exception as e:
        return e.code, json.loads(e.read())


class Elevate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.secret = svc.pair()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), svc.Handler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def test_flow(self):
        _, t = call(self.port, "/request", {"command": "Write-Output hi"})
        _, pending = call(self.port, "/pending", {"secret": self.secret})
        self.assertEqual(pending["items"][0]["command"], "Write-Output hi")
        # a command different from the one shown: it is not executed
        self.assertEqual(
            call(self.port, "/decide", {"secret": self.secret, "id": t["id"], "allow": True, "command": "Remove-Item x"})[1]["status"],
            "rejected",
        )
        _, t = call(self.port, "/request", {"command": "Write-Output hi"})
        self.assertEqual(
            call(self.port, "/decide", {"secret": self.secret, "id": t["id"], "allow": True, "command": "Write-Output hi"})[1]["status"],
            "running",
        )
        for _ in range(40):
            _, r = call(self.port, "/result", t)
            if r["status"] == "done":
                break
            time.sleep(0.5)
        self.assertEqual(r["status"], "done")
        self.assertIn("hi", r["output"])
        self.assertEqual(
            call(self.port, "/decide", {"secret": self.secret, "id": t["id"], "allow": True, "command": "Write-Output hi"})[0], 409
        )  # only once

    def test_wrong_secret_locks(self):
        for _ in range(5):
            self.assertEqual(call(self.port, "/pending", {"secret": "sbagliato"})[0], 403)
        self.assertEqual(call(self.port, "/pending", {"secret": self.secret})[0], 403)  # blocked even with the right secret
        svc.failures.clear()


if __name__ == "__main__":
    unittest.main()
