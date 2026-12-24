import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import chat_jobs  # noqa: E402
import push  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        chat_jobs.DIR = push.DIR = Path(tmp.name)
        push.CONFIG, push.DEVICES = Path(tmp.name) / "push.json", Path(tmp.name) / "devices.json"

    def follow(self, turn, after=0):
        got = []
        chat_jobs.follow(turn, after, got.append)
        return got


class ChatJobsTest(Base):
    def test_answer_continues_and_resumes_from_offset(self):
        half, release, finished = threading.Event(), threading.Event(), threading.Event()

        def run(emit):
            emit({"type": "token", "text": "Ciao "})
            half.set()
            release.wait(5)
            emit({"type": "token", "text": "mondo"})
            emit({"type": "done"})

        chat_jobs.start("turno-0001", "c1", run, lambda ok: finished.set())
        self.assertTrue(half.wait(5))

        def drop(_event):
            raise BrokenPipeError()  # the phone goes away

        with self.assertRaises(BrokenPipeError):
            chat_jobs.follow("turno-0001", 0, drop)
        release.set()
        self.assertEqual([e.get("text") for e in self.follow("turno-0001", 1)], ["mondo", None])
        self.assertTrue(finished.wait(5))
        self.assertEqual(len(self.follow("turno-0001")), 3)  # re-read from disk

    def test_same_turn_is_not_generated_twice(self):
        calls, done = [], threading.Event()
        run = lambda emit: (calls.append(1), emit({"type": "done"}))
        chat_jobs.start("turno-0002", "c", run, lambda ok: done.set())
        done.wait(5)
        chat_jobs.start("turno-0002", "c", run)
        self.assertEqual(len(calls), 1)

    def test_cancel_stops_generation_and_skips_notification(self):
        go, notified = threading.Event(), []

        def run(emit):
            go.wait(5)
            emit({"type": "token", "text": "x"})

        chat_jobs.start("turno-0003", "c", run, notified.append)
        self.assertTrue(chat_jobs.cancel("turno-0003"))
        go.set()
        self.assertEqual([e["type"] for e in self.follow("turno-0003")], ["canceled"])
        self.assertEqual(notified, [])

    def test_unfinished_file_after_restart_reports_interruption(self):
        (chat_jobs.DIR / "turno-0004.jsonl").write_text('{"conversation":"c"}\n{"type":"token","text":"a"}\n', encoding="utf-8")
        self.assertEqual([e["type"] for e in self.follow("turno-0004")], ["token", "error"])

    def test_forget_and_bad_ids(self):
        done = threading.Event()
        chat_jobs.start("turno-0005", "da-cancellare", lambda emit: emit({"type": "done"}), lambda ok: done.set())
        done.wait(5)
        chat_jobs.forget("da-cancellare")
        self.assertFalse(chat_jobs.exists("turno-0005"))
        with self.assertRaises(ValueError):
            chat_jobs.path("..\\..\\x")


class PushTest(Base):
    def test_disabled_without_config(self):
        push.register("a" * 64)
        self.assertEqual(push.notify(True, send=lambda *a: self.fail("must not send")), 0)

    def test_sends_no_chat_text_when_configured(self):
        push.register("b" * 64)
        push.CONFIG.write_text("{}", encoding="utf-8")
        sent = []
        self.assertEqual(push.notify(True, "c1", send=lambda c, t, p: sent.append(p)), 1)
        self.assertEqual(sent[0]["aps"]["alert"]["body"], "The answer is ready.")
        with self.assertRaises(ValueError):
            push.register("not-a-token")


class BridgeTest(Base):
    """The bridge's real routes, with the model replaced."""

    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("web_bridge", ROOT / "web-bridge.py")
        bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bridge)

        def fake_agent(messages, emit, voice=False, notes="", **_):
            emit({"type": "token", "text": "ok"})
            emit({"type": "done"})

        bridge.run_agent = fake_agent
        server = ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        server.tailnet = server.public = server.settings = server.desktop = False
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_address[1]}"

    def post(self, path, body):
        request = Request(self.url + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=10) as response:
            text = response.read().decode()
        return [json.loads(line[5:]) for line in text.splitlines() if line.startswith("data:")]

    def test_chat_with_turn_then_resume(self):
        message = {"messages": [{"role": "user", "content": "ciao"}], "turn": "turno-http-1"}
        self.assertEqual([e["type"] for e in self.post("/api/chat", message)], ["token", "done"])
        self.assertEqual([e["type"] for e in self.post("/api/chat/resume", {"turn": "turno-http-1", "after": 1})], ["done"])

    def test_old_clients_without_turn_and_unknown_turn(self):
        events = self.post("/api/chat", {"messages": [{"role": "user", "content": "ciao"}]})
        self.assertEqual(events[-1]["type"], "done")
        with self.assertRaises(HTTPError) as error:
            self.post("/api/chat/resume", {"turn": "turn-never-seen"})
        self.assertEqual(error.exception.code, 404)


if __name__ == "__main__":
    unittest.main()
